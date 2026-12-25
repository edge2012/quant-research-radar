"""Score forecasts across a named market universe and compare price paths."""

import sys
from datetime import date
from math import atanh, comb, erf, sqrt
from time import perf_counter

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from radar import panel
from radar.artifacts import Run, fingerprint
from radar.catalog import Catalog
from radar.config import BatchConfig, ForecastConfig, read_config
from radar.data import OHLC, read_data
from radar.forecast import (
    FORECAST_SEED,
    InsufficientHistory,
    SymbolForecast,
    forecast_symbol,
    forecast_weights_hash,
    path_metrics,
    warn_single_sample,
)
from radar.forecast_chart import render_svg

PATH_COLUMNS = [
    "date", "symbol", "name", "type", "mae", "flat_mae", "delta_mae_pct", "direction_hit_rate",
]
ENDPOINT_COLUMNS = ["endpoint_model_pct", "endpoint_actual_pct", "endpoint_error_pp"]
BASELINE_COLUMNS = ["verdict", "beats_constant", "drift_mae", "delta_mae_vs_drift_pct", "beats_drift"]
CSV_COLUMNS = [*PATH_COLUMNS, *ENDPOINT_COLUMNS, *BASELINE_COLUMNS, "drift_ic_endpoint_pct"]
MEAN_SCORE_COLUMNS = [
    *PATH_COLUMNS, "signal_model_pct", "signal_actual_pct", "signal_error_pp",
    *ENDPOINT_COLUMNS, "drift_ic_endpoint_pct", "drift_signal_pct", *BASELINE_COLUMNS,
]

METRIC_NOTES = [
    "- MAE averages absolute errors in price units over steps with an observed close. "
    "ΔMAE is the model MAE minus flat MAE, divided by flat MAE and expressed as a percent. "
    "It is unavailable when flat MAE is zero.",
    "- ΔMAE vs constant uses the constant-drift MAE in place of the flat MAE. "
    "It is unavailable when the constant-drift MAE is zero.",
    "- ΔMAE vs drift uses the trailing-drift MAE in place of the flat MAE. "
    "It is unavailable when the trailing-drift MAE is zero or unavailable.",
    "- Model and trailing-drift rank ICs use the same symbols with all three endpoint returns available.",
    "- Direction hit rate uses steps with both daily moves available. The first move starts at the reference close.",
    "- Endpoint returns are cumulative from the reference close through the final forecast step. "
    "Endpoint error is model return minus actual return in percentage points. Missing final closes leave "
    "actual endpoint results unavailable.",
    "- Aggregates use scored symbols and omit unavailable values from medians. "
    "Dashes in the report and empty CSV fields indicate unavailable values.",
]


class UniverseSymbol(BaseModel):
    """Symbol metadata used in the reports and chart filenames."""

    symbol: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    name: str = Field(min_length=1)
    type: str = Field(min_length=1)


class Universe(BaseModel):
    """A named market and its ordered list of symbols."""

    market: str = Field(min_length=1)
    symbols: list[UniverseSymbol] = Field(min_length=1)


def _mean_return(anchor: float, prices: np.ndarray) -> float:
    # A missing close makes the full-window mean undefined.
    return 100 * (prices.mean() / anchor - 1)


def _metric_notes(signal: str) -> list[str]:
    if signal == "mean":
        return [
            *METRIC_NOTES,
            "- Path-mean ICs pair model, trailing drift, and actual signals on the same symbols. "
            "The actual path-mean signal requires an observed close at every forecast step.",
        ]
    return METRIC_NOTES


def _score(member: UniverseSymbol, forecast: SymbolForecast, closes: pd.Series, config: BatchConfig) -> dict:
    anchor = forecast.reference_close
    future = forecast.future
    actual = future["Actual"].to_numpy()
    predicted = future["Model forecast"].to_numpy()
    model = path_metrics(anchor, predicted, actual)
    flat = path_metrics(anchor, future["Random walk (flat)"].to_numpy(), actual)
    endpoint_actual = 100 * (actual[-1] / anchor - 1)
    use_mean = config.signal == "mean"
    model_signal = _mean_return(anchor, predicted) if use_mean else model.endpoint_return
    actual_signal = _mean_return(anchor, actual) if use_mean else endpoint_actual
    if model.mae < flat.mae:
        verdict = "beats_flat"
    elif model.mae > flat.mae:
        verdict = "loses_to_flat"
    else:
        verdict = "tie"
    score = {
        **member.model_dump(),
        "reference_close": anchor,
        "mae": model.mae,
        "flat_mae": flat.mae,
        "delta_mae_pct": 100 * (model.mae - flat.mae) / flat.mae if flat.mae else float("nan"),
        "direction_hit_rate": model.direction_hit_rate,
        "signal_model_pct": model_signal,
        "signal_actual_pct": actual_signal,
        "signal_error_pp": model_signal - actual_signal,
        "endpoint_model_pct": model.endpoint_return,
        "endpoint_actual_pct": endpoint_actual,
        "endpoint_error_pp": model.endpoint_error,
        "verdict": verdict,
    }
    if len(closes) == config.trailing:
        daily_drift = (closes.iat[-1] / closes.iat[0]) ** (1 / (len(closes) - 1)) - 1
        prices = anchor * (1 + daily_drift) ** np.arange(1, len(future) + 1)
        drift = path_metrics(anchor, prices, actual)
        difference = model.mae - drift.mae
        score.update(
            drift_mae=drift.mae,
            delta_mae_vs_drift_pct=100 * difference / drift.mae if drift.mae else np.nan,
            beats_drift="true" if difference < 0 else "false",
            drift_ic_endpoint_pct=drift.endpoint_return,
            drift_signal_pct=_mean_return(anchor, prices) if use_mean else drift.endpoint_return,
        )
    return score


def _compare_constant(scores: pd.DataFrame, actual_paths: list[np.ndarray], horizon: int) -> None:
    median_return = scores["endpoint_model_pct"].median() / 100
    drift = (1 + median_return) ** (np.arange(1, horizon + 1) / horizon)
    anchors = scores["reference_close"].astype(float)
    constant_mae = pd.Series(
        [path_metrics(anchor, anchor * drift, actual).mae for anchor, actual in zip(anchors, actual_paths)],
        index=scores.index,
        dtype=float,
    )
    difference = scores["mae"] - constant_mae
    # Reconstructing the median drift can shift identical paths by a few floating-point units.
    price_scale = anchors * max(1.0, 1 + median_return)
    difference = difference.mask(difference.abs() <= 4 * np.spacing(price_scale), 0)
    scores["beats_constant"] = difference.lt(0).map({True: "true", False: "false"}).where(difference.notna())
    scores["delta_mae_vs_constant_pct"] = 100 * difference / constant_mae.where(constant_mae.ne(0))


def _rank_ic(scores: pd.DataFrame, prediction: str, actual: str) -> tuple[float, int, float]:
    pairs = scores[[prediction, actual]]
    count = len(pairs)
    unavailable = float("nan")
    if pairs.nunique().lt(2).any():
        return unavailable, count, unavailable

    ranks = pairs.rank()
    ic = float(ranks[prediction].corr(ranks[actual], method="pearson"))
    ic = max(-1.0, min(ic, 1.0))
    if count < 4:
        return ic, count, unavailable
    if abs(ic) == 1:
        return ic, count, 0.0
    z = atanh(ic) * sqrt(count - 3)
    return ic, count, 1 - erf(abs(z) / sqrt(2))


def _signal_columns(signal: str) -> tuple[str, str, str]:
    if signal == "mean":
        return "signal_model_pct", "signal_actual_pct", "drift_signal_pct"
    return "endpoint_model_pct", "endpoint_actual_pct", "drift_ic_endpoint_pct"


def _rank_ics(scores: pd.DataFrame, signal: str) -> tuple[tuple[float, int, float], tuple[float, int, float]]:
    model, actual, drift = _signal_columns(signal)
    paired = scores.dropna(subset=[model, actual, drift])
    return _rank_ic(paired, model, actual), _rank_ic(paired, drift, actual)


def _format(value: float, suffix: str = "", digits: int = 2, *, signed: bool = False) -> str:
    if pd.isna(value):
        return "—"
    number = f"{value:+.{digits}f}" if signed else f"{value:,.{digits}f}"
    return number + suffix


def _wins(scores: pd.DataFrame) -> int:
    return int(scores["verdict"].eq("beats_flat").sum())


def _table_label(value: str) -> str:
    return " ".join(value.splitlines()).replace("|", r"\|")


def _win_count(wins: int, count: int) -> str:
    return f"{wins} ({wins / count:.0%})" if count else "—"


def _aggregate(group: str, scores: pd.DataFrame) -> str:
    count = len(scores)
    win_count = _win_count(_wins(scores), count)
    delta = _format(scores["delta_mae_pct"].median(), "%", 1)
    direction = _format(scores["direction_hit_rate"].median(), "%", 1)
    error = _format(scores["endpoint_error_pp"].abs().median(), " pp", 1)
    return f"| {_table_label(group)} | {count} | {win_count} | {delta} | {direction} | {error} |"


def _aggregate_table(universe: Universe, scores: pd.DataFrame) -> list[str]:
    groups = dict.fromkeys(member.type for member in universe.symbols)
    return [
        "## Aggregates",
        "",
        r"| Group | n | Beats flat | Median ΔMAE | Median direction hit | Median \|endpoint error\| |",
        "|---|---:|---:|---:|---:|---:|",
        _aggregate("all", scores),
        *(_aggregate(group, scores.loc[scores["type"] == group]) for group in groups),
    ]


def _ordering_reading(ic: float, count: int, p: float) -> str:
    if count < 4:
        return "too few scored symbols to rank."
    if pd.isna(ic) or ic == 0:
        return "no usable ordering."
    if p < 0.05:
        if ic > 0:
            return "the ordering is positive and unlikely at this sample size."
        return "the ordering is inverted."
    direction = "positive" if ic > 0 else "negative"
    return f"{direction} but indistinguishable from noise at this sample size."


def _level_cells(predicted: float, actual: float) -> tuple[str, str, str]:
    return (
        _format(predicted, "%", 1, signed=True),
        _format(actual, "%", 1, signed=True),
        _format(predicted - actual, " pp", 1, signed=True),
    )


def _signal_tables(
    scores: pd.DataFrame, mean_ics: tuple[tuple[float, int, float], tuple[float, int, float]],
) -> list[str]:
    header = [
        "| Signal | Rank IC | p | Median predicted | Median actual | Level bias |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    model_rows = []
    drift_rows = []
    signals = [("mean", "mean (path)", mean_ics), ("endpoint", "endpoint", _rank_ics(scores, "endpoint"))]
    for signal, label, ics in signals:
        model, actual, drift = _signal_columns(signal)
        actual_median = scores[actual].median()
        for rows, prediction, (ic, _, p) in zip((model_rows, drift_rows), (model, drift), ics):
            levels = " | ".join(_level_cells(scores[prediction].median(), actual_median))
            rows.append(f"| {label} | {_format(ic, signed=True)} | {_format(p)} | {levels} |")
    return [*header, *model_rows, "", "## Trailing drift cross-section", "", *header, *drift_rows]


def _markdown(
    config: BatchConfig, universe: Universe, model: str, scores: pd.DataFrame, skipped: dict[str, str],
) -> str:
    ics = _rank_ics(scores, config.signal)
    (ic, rank_count, p), (drift_ic, _, _) = ics
    model_column, actual_column, _ = _signal_columns(config.signal)
    predicted_text, actual_text, bias_text = _level_cells(
        scores[model_column].median(), scores[actual_column].median(),
    )
    constant_wins = int(scores["beats_constant"].eq("true").sum())
    constant_delta = scores["delta_mae_vs_constant_pct"].median()
    ic_text = _format(ic, signed=True)
    p_text = _format(p)
    count = len(scores)
    lines = [
        f"# Batch forecast · {universe.market} · {len(universe.symbols)} symbols",
        "",
        f"Model **{model}** · Signal date **{config.as_of}** · "
        f"Horizon **{config.horizon} trading days** · **{config.sample_count}** samples",
        "",
        "## Per symbol",
        "",
        "| Symbol | Type | Ref close | MAE | Flat MAE | ΔMAE vs flat | Direction hit | "
        "Endpoint model | Endpoint actual | Endpoint error | Verdict |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in scores.itertuples(index=False):
        lines.append(
            f"| {row.symbol} | {_table_label(row.type)} | {_format(row.reference_close)} | {_format(row.mae)} | "
            f"{_format(row.flat_mae)} | {_format(row.delta_mae_pct, '%', 1)} | "
            f"{_format(row.direction_hit_rate, '%', 1)} | {_format(row.endpoint_model_pct, '%')} | "
            f"{_format(row.endpoint_actual_pct, '%')} | {_format(row.endpoint_error_pp, ' pp')} | {row.verdict} |"
        )
    lines.extend(["", "## Cross-section", ""])
    if config.signal == "mean":
        lines.extend([
            *_signal_tables(scores, ics),
            "",
            "## Constant drift",
            "",
            "| Beats constant | Median ΔMAE vs constant |",
            "|---:|---:|",
            f"| {constant_wins} | {_format(constant_delta, '%', 1)} |",
        ])
    else:
        lines.extend([
            "| Rank IC | p | Median predicted | Median actual | Level bias | Beats constant | Median ΔMAE vs constant |",
            "|---:|---:|---:|---:|---:|---:|---:|",
            f"| {ic_text} | {p_text} | {predicted_text} | {actual_text} | {bias_text} | {constant_wins} | "
            f"{_format(constant_delta, '%', 1)} |",
        ])
    constant_target = "the median predicted endpoint" if config.signal == "mean" else "the same median"
    lines.extend([
        "",
        *_aggregate_table(universe, scores),
        "",
        "## Verdict",
        "",
        f"- Cross-section: rank IC {ic_text} (n={rank_count}, p={p_text}) — {_ordering_reading(ic, rank_count, p)}",
        f"- Level: the model predicted a median {predicted_text} move while the realised median was "
        f"{actual_text} (bias {bias_text}).",
        f"- Versus drift: rank IC {ic_text} for the model against {_format(drift_ic, signed=True)} "
        f"for a {config.trailing}-day trailing drift.",
        f"- Against baselines: {_wins(scores)}/{count} symbols beat the flat baseline; "
        f"{constant_wins}/{count} beat a constant drift at {constant_target}.",
        "",
        f"This is one signal date across {count} symbols, not statistical evidence. Repeat across several "
        "dates before citing it. MAE is compared with a flat baseline that predicts the reference close "
        "for every step; direction hit rate compares daily moves and skips flat predictions.",
        "",
        "## Notes",
        "",
        *(f"- Skipped {symbol}: {reason}" for symbol, reason in skipped.items()),
        *_metric_notes(config.signal),
    ])
    return "\n".join(lines) + "\n"


def _sign_test(positive: int, count: int) -> float:
    if count == 0:
        return float("nan")
    tail = max(positive, count - positive)
    return min(1.0, 2 * sum(comb(count, i) for i in range(tail, count + 1)) / 2**count)


def _sweep_ordering_reading(count: int, positive: int, p: float, mean_ic: float, min_ic: float) -> str:
    if count < 3:
        return f"Only {count} dates produced a rank IC. Repeat the sweep with at least three dates before reading a result."
    if p >= 0.05:
        return (
            f"Rank IC is positive on {positive}/{count} dates but the sign test does not separate it from chance "
            f"(p={p:.3f}, mean IC {mean_ic:+.2f})."
        )
    if mean_ic > min_ic:
        return (
            f"Rank IC is positive on {positive}/{count} dates (sign test p={p:.3f}, mean IC {mean_ic:+.2f}): "
            "the ordering holds across dates at this sample size."
        )
    if mean_ic < -min_ic:
        return (
            f"Rank IC is negative on {count - positive}/{count} dates "
            f"(sign test p={p:.3f}, mean IC {mean_ic:+.2f}): "
            "the ordering is inverted across dates."
        )
    direction = "positive" if positive > count / 2 else "negative"
    return (
        f"Rank IC is consistently {direction} on {positive}/{count} dates (sign test p={p:.3f}) "
        f"but the mean IC {mean_ic:+.2f} is within the {min_ic:.2f} materiality threshold."
    )


def _pooled_ic_row(source: str, ics: pd.Series) -> str:
    count = len(ics)
    positive = int(ics.gt(0).sum())
    positive_dates = f"{positive}/{count}" if count else "—"
    return (
        f"| {source} | {_format(ics.mean(), signed=True)} | {_format(ics.std())} | "
        f"{positive_dates} | {_format(_sign_test(positive, count), digits=3)} |"
    )


def _drift_reading(trailing: int, higher: int, count: int, p: float) -> str:
    baseline = f"a {trailing}-day trailing drift"
    if not count:
        return f"- Versus drift: no dates have rank ICs for both the model and {baseline}."
    return (
        f"- Versus drift: the model's ordering exceeded {baseline} on {higher}/{count} dates (sign test p={p:.3f})."
    )


def _sweep_markdown(
    config: BatchConfig, universe: Universe, model: str, scores: pd.DataFrame,
    scores_by_date: dict[str, pd.DataFrame], skips_by_date: dict[str, dict[str, str]],
) -> str:
    signal_label = " · Ranking signal **mean (path)**" if config.signal == "mean" else ""
    lines = [
        f"# Batch forecast · {universe.market} · {len(universe.symbols)} symbols",
        "",
        f"Model **{model}** · **{len(scores_by_date)} signal dates** · "
        f"Horizon **{config.horizon} trading days** · **{config.sample_count}** samples{signal_label}",
        "",
        "## Per date",
        "",
        "| Date | n | Rank IC | p | Median predicted | Median actual | Level bias | Beats flat | Beats constant | "
        "Drift IC | Beats drift |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    daily_rows = []
    model_column, actual_column, drift_column = _signal_columns(config.signal)
    for day, day_scores in scores_by_date.items():
        (ic, _, p), (drift_ic, _, _) = _rank_ics(day_scores, config.signal)
        predicted = day_scores[model_column].median()
        actual = day_scores[actual_column].median()
        bias = predicted - actual
        count = len(day_scores)
        flat_wins = _wins(day_scores)
        constant_wins = int(day_scores["beats_constant"].eq("true").sum())
        drift_wins = int(day_scores["beats_drift"].eq("true").sum())
        drift_count = day_scores["beats_drift"].count()
        lines.append(
            f"| {day} | {count} | {_format(ic, signed=True)} | {_format(p)} | "
            f"{_format(predicted, '%', 1, signed=True)} | {_format(actual, '%', 1, signed=True)} | "
            f"{_format(bias, ' pp', 1, signed=True)} | "
            f"{_win_count(flat_wins, count)} | {_win_count(constant_wins, count)} | "
            f"{_format(drift_ic, signed=True)} | {_win_count(drift_wins, drift_count)} |"
        )
        daily_rows.append({
            "date": day, "ic": ic, "drift_ic": drift_ic, "bias": bias,
            "flat_share": 100 * flat_wins / count if count else np.nan,
            "constant_share": 100 * constant_wins / count if count else np.nan,
        })

    daily = pd.DataFrame(daily_rows)
    ranked = daily.dropna(subset=["ic"])
    count = len(ranked)
    positive = int(ranked["ic"].gt(0).sum())
    mean_ic = ranked["ic"].mean()
    sign_p = _sign_test(positive, count)
    material = int(ranked["ic"].abs().gt(config.min_ic).sum())
    ordering = _sweep_ordering_reading(count, positive, sign_p, mean_ic, config.min_ic)
    if count >= 3:
        pairs = scores.loc[scores["date"].isin(ranked["date"])].dropna(
            subset=[model_column, actual_column, drift_column],
        )
        symbols = pairs["symbol"].nunique()
        ordering += (
            f" A |IC| of {abs(mean_ic):.2f} on {symbols} symbols and {count} dates "
            "is what this sample can and cannot establish."
        )
    differences = (daily["ic"] - daily["drift_ic"]).dropna()
    higher = int(differences.gt(0).sum())
    paired_count = len(differences)
    comparison_p = _sign_test(higher, paired_count)
    higher_dates = f"{higher}/{paired_count}" if paired_count else "—"
    constant_target = "the daily median predicted endpoint" if config.signal == "mean" else "the same daily median"
    lines.extend([
        "",
        "## Pooled",
        "",
        "| Source | Mean IC | SD IC | Positive dates | Sign test p |",
        "|---|---:|---:|---:|---:|",
        _pooled_ic_row("Model", ranked["ic"]),
        _pooled_ic_row(f"Trailing drift ({config.trailing}d)", daily["drift_ic"].dropna()),
        "",
        "| Comparison | Dates | Model higher | Sign test p |",
        "|---|---:|---:|---:|",
        f"| Model IC vs drift IC | {paired_count} | {higher_dates} | {_format(comparison_p, digits=3)} |",
    ])
    if not ranked["ic"].ne(0).any():
        lines.extend(["", "The sweep produced no usable ordering."])
    lines.extend([
        "",
        "## Verdict",
        "",
        f"- {ordering}",
        f"- Materiality: mean IC {_format(mean_ic, signed=True)} against a {config.min_ic:.2f} threshold; "
        f"{material} of {count} dates exceed it.",
        f"- Level: the median daily level bias was {_format(daily['bias'].median(), ' pp', 1, signed=True)}.",
        f"- Against baselines: across dates, a mean {_format(daily['flat_share'].mean(), '%', 1)} of symbols "
        f"beat the flat baseline and {_format(daily['constant_share'].mean(), '%', 1)} beat a constant drift "
        f"at {constant_target}.",
        _drift_reading(config.trailing, higher, paired_count, comparison_p),
        "",
        *_aggregate_table(universe, scores),
        "",
        "## Notes",
        "",
        *(f"- {day}: rank IC is undefined and the date is excluded from the pooled statistics."
          for day in daily.loc[daily["ic"].isna(), "date"]),
        *(f"- Skipped {symbol} on {day}: {reason}"
          for day, skipped in skips_by_date.items() for symbol, reason in skipped.items()),
        *_metric_notes(config.signal),
    ])
    return "\n".join(lines) + "\n"


def _warn_overlaps(dates: list[str], horizon: int) -> None:
    for first, second in zip(dates, dates[1:]):
        gap = abs((date.fromisoformat(second) - date.fromisoformat(first)).days)
        if gap < 20:
            print(
                f"Warning: {first} and {second} are {gap} days apart while horizon={horizon}. Overlapping label "
                f"windows inflate agreement between dates. Space the dates at least {horizon * 2} calendar days apart.",
                file=sys.stderr,
            )


def run_batch(config: BatchConfig, catalog: Catalog, expected: dict | None = None) -> str:
    """Forecast and score a local universe, then publish one run directory."""
    version = "v1" if (config.model, config.version) == ("mock", "small") else config.version
    entry = catalog.find(config.model, version)
    model = f"{entry.name}@{entry.version}"
    universe_path = catalog.path(config.universe)
    path = catalog.path(config.dataset_path)
    weights = catalog.path(entry.weights_path) if entry.weights_path else None
    run = Run(catalog, "batch", config.model_dump(mode="json", exclude_none=True))
    warn_single_sample(config)
    sweep = config.as_of_list is not None
    dates = config.as_of_list if sweep else [config.as_of]
    if not config.panel_metrics:
        _warn_overlaps(dates, config.horizon)
    run.config.update(
        universe=catalog.recorded_path(universe_path), dataset_path=catalog.recorded_path(path), version=entry.version,
    )

    started = perf_counter()
    universe = Universe.model_validate(read_config(universe_path))
    symbols = [member.symbol for member in universe.symbols]
    if len(symbols) != len(set(symbols)):
        raise ValueError(f"Universe symbols must be unique: {universe_path}")
    data = read_data(path, symbols, allow_missing_symbols=True).set_index("timestamp")
    hashes = {
        "data_hash": fingerprint(path),
        "weights_hash": forecast_weights_hash(entry, weights),
    }
    metadata = {
        "universe": run.config["universe"],
        "universe_hash": fingerprint(universe_path),
        "model_entry": entry.model_dump(),
        "seed": FORECAST_SEED,
    }
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes, universe_hash=metadata["universe_hash"])
        if expected.get("model_entry") != metadata["model_entry"]:
            raise ValueError("Reproduction input check failed: model_entry")

    started = perf_counter()
    adapter = catalog.adapter(
        entry, weights, config.device, FORECAST_SEED, config.horizon,
        lookback=config.lookback, sample_count=config.sample_count,
    )
    if config.panel_metrics and not hasattr(adapter, "predict_ohlc"):
        raise ValueError("Panel metrics require an adapter with OHLC forecasts")
    run.mark("adapter_load", started)

    started = perf_counter()
    forecast_settings = {
        key: value for key, value in run.config.items()
        if key not in {"universe", "as_of", "as_of_list", "trailing", "signal", "min_ic", "panel_metrics"}
    }
    bars_by_symbol = {symbol: bars for symbol, bars in data.groupby("symbol", sort=False)}
    sessions = data.index.unique()
    extra_columns = panel.COLUMNS if config.panel_metrics else []
    required_history = max(config.lookback, config.trailing, 21)
    previous_exit = None
    files = {}
    scores_by_date = {}
    skips_by_date = {}
    for day in dates:
        as_of = pd.Timestamp(day)
        if config.panel_metrics:
            if as_of not in sessions or (previous_exit is not None and as_of < previous_exit):
                raise ValueError("Panel dates must be ordered market sessions with disjoint horizons")
            pos = sessions.get_loc(as_of)
            future = sessions[pos + 1:pos + 1 + config.horizon]
            if len(future) != config.horizon:
                raise ValueError("Incomplete panel horizon")
            previous_exit = future[-1]
        chart_dir = f"charts/{day}" if sweep else "charts"
        skipped = {}
        rows = []
        actual_paths = []
        for member in universe.symbols:
            symbol = member.symbol
            bars = bars_by_symbol.get(symbol)
            if bars is None:
                skipped[symbol] = "No bars in the dataset."
                continue
            if config.panel_metrics:
                history = bars.reindex(sessions[:pos + 1][-required_history:])
                if len(history) < required_history or history[OHLC].isna().any().any():
                    skipped[symbol] = "Incomplete panel history."
                    continue
                actual = bars.reindex(future)
                prediction = adapter.predict_ohlc(history.tail(config.lookback), future)
                metrics = panel.pair_scores(history.close, prediction, actual)
                anchor = history.close.iat[-1]
                paths = pd.DataFrame({"Model forecast": prediction.close, "Actual": actual.close,
                                      "Random walk (flat)": anchor})
                forecast = SymbolForecast(symbol, as_of, anchor, history.close, paths)
                score = _score(member, forecast, history.close.tail(config.trailing), config)
                rows.append({"date": day, **score, **metrics})
                actual_paths.append(actual.close.to_numpy())
                continue
            after_signal = bars.loc[bars.index > as_of, "close"]
            if after_signal.count() < 2:
                skipped[symbol] = f"Fewer than 2 observed closes after {day}."
                continue
            if not after_signal.head(config.horizon).count():
                skipped[symbol] = "No observed closes within the forecast horizon."
                continue
            try:
                forecast = forecast_symbol(ForecastConfig(symbol=symbol, as_of=day, **forecast_settings), bars, adapter)
            except InsufficientHistory as exc:
                skipped[symbol] = str(exc) + "."
                continue
            closes = bars.loc[:as_of, "close"].dropna().tail(config.trailing)
            rows.append({"date": day, **_score(member, forecast, closes, config)})
            actual_paths.append(forecast.future["Actual"].to_numpy())
            files[f"{chart_dir}/{symbol}.svg"] = render_svg(
                symbol, as_of, forecast.chart_history, forecast.future,
                subtitle=f"{model} · {config.sample_count} samples",
            )
        scores = pd.DataFrame(rows, columns=[*MEAN_SCORE_COLUMNS, "reference_close", *extra_columns])
        _compare_constant(scores, actual_paths, config.horizon)
        scores_by_date[day] = scores
        skips_by_date[day] = skipped

    if sweep:
        scored_dates = [frame for frame in scores_by_date.values() if not frame.empty]
        if scored_dates:
            scores = pd.concat(scored_dates, ignore_index=True)
        files["batch.md"] = _sweep_markdown(config, universe, model, scores, scores_by_date, skips_by_date)
    else:
        files["batch.md"] = _markdown(config, universe, model, scores, skipped)
    if config.signal == "mean":
        csv_scores = scores[MEAN_SCORE_COLUMNS].rename(columns={"drift_ic_endpoint_pct": "drift_endpoint_pct"})
    else:
        csv_scores = scores[CSV_COLUMNS]
    if config.panel_metrics:
        csv_scores = pd.concat([csv_scores, scores[extra_columns]], axis=1)
        files["batch.md"] += panel.panel_report(csv_scores)
    files["batch.csv"] = csv_scores.to_csv(index=False)
    run.mark("comparison", started)
    return run.publish_files(files, **hashes, extra=metadata)
