"""Score forecasts across a named market universe and compare price paths."""

from math import atanh, erf, sqrt
from time import perf_counter

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from radar.artifacts import Run, fingerprint
from radar.catalog import Catalog
from radar.config import BatchConfig, ForecastConfig, read_config
from radar.data import read_data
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

CSV_COLUMNS = [
    "symbol", "name", "type", "mae", "flat_mae", "delta_mae_pct", "direction_hit_rate",
    "endpoint_model_pct", "endpoint_actual_pct", "endpoint_error_pp", "verdict", "beats_constant",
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


def _score(member: UniverseSymbol, forecast: SymbolForecast) -> dict:
    anchor = forecast.reference_close
    future = forecast.future
    actual = future["Actual"].to_numpy()
    model = path_metrics(anchor, future["Model forecast"].to_numpy(), actual)
    flat = path_metrics(anchor, future["Random walk (flat)"].to_numpy(), actual)
    if model.mae < flat.mae:
        verdict = "beats_flat"
    elif model.mae > flat.mae:
        verdict = "loses_to_flat"
    else:
        verdict = "tie"
    return {
        **member.model_dump(),
        "reference_close": anchor,
        "mae": model.mae,
        "flat_mae": flat.mae,
        "delta_mae_pct": 100 * (model.mae - flat.mae) / flat.mae if flat.mae else float("nan"),
        "direction_hit_rate": model.direction_hit_rate,
        "endpoint_model_pct": model.endpoint_return,
        "endpoint_actual_pct": 100 * (actual[-1] / anchor - 1),
        "endpoint_error_pp": model.endpoint_error,
        "verdict": verdict,
    }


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


def _rank_ic(scores: pd.DataFrame) -> tuple[float, int, float]:
    endpoints = scores[["endpoint_model_pct", "endpoint_actual_pct"]].dropna()
    count = len(endpoints)
    unavailable = float("nan")
    if endpoints.nunique().lt(2).any():
        return unavailable, count, unavailable

    ranks = endpoints.rank()
    ic = float(ranks["endpoint_model_pct"].corr(ranks["endpoint_actual_pct"], method="pearson"))
    ic = max(-1.0, min(ic, 1.0))
    if count < 4:
        return ic, count, unavailable
    if abs(ic) == 1:
        return ic, count, 0.0
    z = atanh(ic) * sqrt(count - 3)
    return ic, count, 1 - erf(abs(z) / sqrt(2))


def _format(value: float, suffix: str = "", digits: int = 2, *, signed: bool = False) -> str:
    if pd.isna(value):
        return "—"
    number = f"{value:+.{digits}f}" if signed else f"{value:,.{digits}f}"
    return number + suffix


def _wins(scores: pd.DataFrame) -> int:
    return int(scores["verdict"].eq("beats_flat").sum())


def _table_label(value: str) -> str:
    return " ".join(value.splitlines()).replace("|", r"\|")


def _aggregate(group: str, scores: pd.DataFrame) -> str:
    count = len(scores)
    wins = _wins(scores)
    win_count = f"{wins} ({wins / count:.0%})" if count else "—"
    delta = _format(scores["delta_mae_pct"].median(), "%", 1)
    direction = _format(scores["direction_hit_rate"].median(), "%", 1)
    error = _format(scores["endpoint_error_pp"].abs().median(), " pp", 1)
    return f"| {_table_label(group)} | {count} | {win_count} | {delta} | {direction} | {error} |"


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


def _markdown(
    config: BatchConfig, universe: Universe, model: str, scores: pd.DataFrame, skipped: dict[str, str],
) -> str:
    ic, rank_count, p = _rank_ic(scores)
    predicted = scores["endpoint_model_pct"].median()
    actual = scores["endpoint_actual_pct"].median()
    bias = predicted - actual
    constant_wins = int(scores["beats_constant"].eq("true").sum())
    constant_delta = scores["delta_mae_vs_constant_pct"].median()
    ic_text = _format(ic, signed=True)
    p_text = _format(p)
    predicted_text = _format(predicted, "%", 1, signed=True)
    actual_text = _format(actual, "%", 1, signed=True)
    bias_text = _format(bias, " pp", 1, signed=True)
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
    groups = dict.fromkeys(member.type for member in universe.symbols)
    lines.extend([
        "",
        "## Cross-section",
        "",
        "| Rank IC | p | Median predicted | Median actual | Level bias | Beats constant | Median ΔMAE vs constant |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        f"| {ic_text} | {p_text} | {predicted_text} | {actual_text} | {bias_text} | {constant_wins} | "
        f"{_format(constant_delta, '%', 1)} |",
        "",
        "## Aggregates",
        "",
        r"| Group | n | Beats flat | Median ΔMAE | Median direction hit | Median \|endpoint error\| |",
        "|---|---:|---:|---:|---:|---:|",
        _aggregate("all", scores),
        *(_aggregate(group, scores.loc[scores["type"] == group]) for group in groups),
        "",
        "## Verdict",
        "",
        f"- Cross-section: rank IC {ic_text} (n={rank_count}, p={p_text}) — {_ordering_reading(ic, rank_count, p)}",
        f"- Level: the model predicted a median {predicted_text} move while the realised median was "
        f"{actual_text} (bias {bias_text}).",
        f"- Against baselines: {_wins(scores)}/{count} symbols beat the flat baseline; "
        f"{constant_wins}/{count} beat a constant drift at the same median.",
        "",
        f"This is one signal date across {count} symbols, not statistical evidence. Repeat across several "
        "dates before citing it. MAE is compared with a flat baseline that predicts the reference close "
        "for every step; direction hit rate compares daily moves and skips flat predictions.",
        "",
        "## Notes",
        "",
        *(f"- Skipped {symbol}: {reason}" for symbol, reason in skipped.items()),
        "- MAE averages absolute errors in price units over steps with an observed close. "
        "ΔMAE is the model MAE minus flat MAE, divided by flat MAE and expressed as a percent. "
        "It is unavailable when flat MAE is zero.",
        "- ΔMAE vs constant uses the constant-drift MAE in place of the flat MAE. "
        "It is unavailable when the constant-drift MAE is zero.",
        "- Direction hit rate uses steps with both daily moves available. The first move starts at the reference close.",
        "- Endpoint returns are cumulative from the reference close through the final forecast step. "
        "Endpoint error is model return minus actual return in percentage points. Missing final closes leave "
        "actual endpoint results unavailable.",
        "- Aggregates use scored symbols and omit unavailable values from medians. "
        "Dashes in the report and empty CSV fields indicate unavailable values.",
    ])
    return "\n".join(lines) + "\n"


def run_batch(config: BatchConfig, catalog: Catalog, expected: dict | None = None) -> str:
    """Forecast and score a local universe, then publish one run directory."""
    version = "v1" if (config.model, config.version) == ("mock", "small") else config.version
    entry = catalog.find(config.model, version)
    model = f"{entry.name}@{entry.version}"
    universe_path = catalog.path(config.universe)
    path = catalog.path(config.dataset_path)
    weights = catalog.path(entry.weights_path) if entry.weights_path else None
    run = Run(catalog, "batch", config.model_dump(mode="json"))
    warn_single_sample(config)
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
    run.mark("adapter_load", started)

    started = perf_counter()
    as_of = pd.Timestamp(config.as_of)
    forecast_settings = {key: value for key, value in run.config.items() if key != "universe"}
    files = {}
    skipped = {}
    rows = []
    actual_paths = []
    for member in universe.symbols:
        symbol = member.symbol
        bars = data.loc[data["symbol"] == symbol]
        after_signal = bars.loc[bars.index > as_of, "close"]
        if bars.empty:
            skipped[symbol] = "No bars in the dataset."
            continue
        if after_signal.count() < 2:
            skipped[symbol] = f"Fewer than 2 observed closes after {config.as_of}."
            continue
        if not after_signal.head(config.horizon).count():
            skipped[symbol] = "No observed closes within the forecast horizon."
            continue
        try:
            forecast = forecast_symbol(ForecastConfig(symbol=symbol, **forecast_settings), bars, adapter)
        except InsufficientHistory as exc:
            skipped[symbol] = str(exc) + "."
            continue
        rows.append(_score(member, forecast))
        actual_paths.append(forecast.future["Actual"].to_numpy())
        files[f"charts/{symbol}.svg"] = render_svg(
            symbol, as_of, forecast.chart_history, forecast.future,
            subtitle=f"{model} · {config.sample_count} samples",
        )
    scores = pd.DataFrame(rows, columns=[*CSV_COLUMNS, "reference_close"])
    _compare_constant(scores, actual_paths, config.horizon)
    files["batch.csv"] = scores.to_csv(index=False, columns=CSV_COLUMNS)
    files["batch.md"] = _markdown(config, universe, model, scores, skipped)
    run.mark("comparison", started)
    return run.publish_files(files, **hashes, extra=metadata)
