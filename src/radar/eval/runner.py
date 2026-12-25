"""Generate reproducible artifacts for prediction, fine-tuning, and evaluation."""

import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from radar.adapters.base import BaseAdapter
from radar.artifacts import Run, fingerprint, frame_hash
from radar.catalog import Catalog, ModelEntry, ModelUnavailable
from radar.config import ExperimentConfig, FineTuneRequest, ForecastConfig
from radar.data import OHLC, read_data
from radar.forecast import run_forecast

from .backtest import NAV_COLUMNS, TRADE_COLUMNS, backtest, market_data
from .metrics import correlations, max_drawdown, sharpe, turnover
from .windows import walk_forward

PRED_COLUMNS = ["symbol", "timestamp", "value", "signal_timestamp", "step"]
SCORE_COLUMNS = ["timestamp", "symbol", "score", "label", "window"]
WARNING = "This preliminary evaluation (n≈50) does not support statistically significant conclusions."


def _load(config: ExperimentConfig, catalog: Catalog, run: Run, expected: dict | None):
    """Pin data and weight sources, verify inputs, and load the model on demand."""
    entry = catalog.find(config.model, config.version)
    if entry.status != "ready":
        raise ModelUnavailable(f"Model is currently unavailable: {entry.name}@{entry.version} ({entry.status})")
    path = config.dataset_path
    if path is None and expected is None:
        path = os.environ.get("RADAR_DATASET_PATH")
    if path is None and config.model != "mock":
        raise ValueError("Provide a local dataset_path or set RADAR_DATASET_PATH")
    weights_path = config.weights_path or entry.weights_path
    weights = catalog.path(weights_path) if weights_path else None
    path = catalog.path(path) if path else None
    run.config.update(
        dataset_path=catalog.recorded_path(path) if path else None,
        weights_path=catalog.recorded_path(weights) if weights else None,
    )

    started = perf_counter()
    data = read_data(path, config.symbols, config.seed, trading=run.operation == "eval")
    hashes = {
        "data_hash": fingerprint(path) if path is not None else frame_hash(data),
        "weights_hash": fingerprint(weights) if weights is not None else frame_hash(pd.DataFrame()),
    }
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes)
        if expected.get("model_entry") != entry.model_dump():
            raise ValueError("Reproduction input check failed: model_entry")

    started = perf_counter()
    adapter = catalog.adapter(
        entry, weights, config.device, config.seed, config.horizon,
        lookback=config.lookback, sample_count=config.sample_count,
    )
    run.mark("adapter_load", started)
    return data, adapter, entry, hashes


def _history_by_symbol(data: pd.DataFrame, *, include_activity: bool = False) -> dict[str, pd.DataFrame]:
    """Prepare valid history for each symbol and retain trading fields required by the model."""
    if "suspended" in data:
        data = data.loc[~data["suspended"].fillna(False)]
    columns = OHLC + [column for column in ("volume", "amount") if include_activity and column in data]
    return {
        symbol: rows.set_index("timestamp")[columns].dropna(subset=OHLC)
        for symbol, rows in data.groupby("symbol")
    }


def _path(adapter: BaseAdapter, history: pd.DataFrame, date: pd.Timestamp, horizon: int) -> pd.Series:
    """Validate the price path and timestamps returned by the adapter."""
    result = adapter.predict(history.copy())
    if not isinstance(result, pd.Series) or not isinstance(result.index, pd.DatetimeIndex):
        raise ValueError("The adapter must return a Series indexed by future timestamps")
    if len(result) != horizon or not np.isfinite(result).all() or (result <= 0).any():
        raise ValueError("The adapter must return horizon finite positive prices")
    if not result.index.is_unique or not result.index.is_monotonic_increasing or (result.index <= date).any():
        raise ValueError("Adapter timestamps must be unique, increasing, and later than the signal date")
    return result


def run_prediction(
    config: ExperimentConfig, catalog: Catalog, expected: dict | None = None,
) -> tuple[str, pd.DataFrame, dict]:
    """Generate paths from the latest history for each symbol and publish prediction artifacts."""
    run = Run(catalog, "predict", config.model_dump())
    data, adapter, entry, hashes = _load(config, catalog, run, expected)
    started = perf_counter()
    records = []
    histories = _history_by_symbol(data, include_activity=config.model == "kronos")
    for symbol in config.symbols:
        history = histories.get(symbol, pd.DataFrame()).tail(config.lookback)
        if len(history) < config.lookback:
            raise ValueError(f"{symbol} has fewer than lookback={config.lookback} valid historical bars")
        date = history.index[-1]
        path = _path(adapter, history, date, config.horizon)
        records.extend((symbol, day, float(value), date, step)
                       for step, (day, value) in enumerate(path.items(), 1))
    predictions = pd.DataFrame(records, columns=PRED_COLUMNS)
    run.mark("predict", started)
    meta = {
        "model": entry.name, "version": entry.version, "timeframe": config.timeframe,
        "lookback": config.lookback, "horizon": config.horizon,
        "dataset": "synthetic" if run.config["dataset_path"] is None else "local",
        "data_hash": hashes["data_hash"], "weights_hash": hashes["weights_hash"],
    }
    run.publish(
        predictions=predictions, trades=pd.DataFrame(columns=TRADE_COLUMNS),
        nav=pd.DataFrame(columns=NAV_COLUMNS),
        report=(f"# Prediction · {entry.name}@{entry.version}\n\n"
                f"Symbols: {len(config.symbols)}. Forecast points: {len(predictions)}.\n\n{WARNING}\n"),
        extra={"model_entry": entry.model_dump()}, **hashes,
    )
    return run.run_id, predictions, meta


def _label(rows: pd.DataFrame, dates: pd.DatetimeIndex) -> float:
    """Compute realized open-to-open returns including cash dividends and delisting settlements during the holding period."""
    holding = rows.reindex(dates)
    first, last = holding.iloc[0], holding.iloc[-1]
    if pd.isna(first["open"]) or first["suspended"] or first["delisted"]:
        return float("nan")
    proceeds = 0.0
    for row in holding.iloc[1:].itertuples():
        if pd.notna(row.dividend):
            proceeds += row.dividend
        if pd.notna(row.delisted) and row.delisted:
            proceeds += 0.0 if pd.isna(row.settlement) else row.settlement
            return float(proceeds / first["open"] - 1)
    if pd.isna(last["open"]) or last["suspended"]:
        return float("nan")
    return float((last["open"] + proceeds) / first["open"] - 1)


def _evaluation_signals(data, calendar, dates, adapter, config):
    """Generate model scores, labels, and target lists for both baselines by day."""
    if config.top_n >= len(config.symbols):
        print(
            f"Warning: top_n={config.top_n} ≥ the number of symbols ({len(config.symbols)}). "
            "Both model and momentum20 will hold all symbols and follow identical strategies (the signals do not distinguish holdings).",
            file=sys.stderr,
        )
    histories = _history_by_symbol(data, include_activity=config.model == "kronos")
    market = {symbol: rows.set_index("timestamp") for symbol, rows in data.groupby("symbol")}
    as_of = data.loc[data["in_universe"]].groupby("timestamp")["symbol"].agg(list)
    scores, predictions = [], []
    model_targets, momentum_targets, buy_hold_targets = {}, {}, {}
    for date, window_index in dates.items():
        symbols = as_of.get(date, [])
        if symbols and not buy_hold_targets:
            buy_hold_targets[date] = sorted(symbols)
        index = calendar.get_loc(date)
        future = calendar[index + 1:index + config.horizon + 1]
        ranked, momentum = [], []
        for symbol in symbols:
            historical = histories.get(symbol)
            if historical is None:
                continue
            if index >= 20:
                closes = historical["close"].reindex([calendar[index - 20], date])
                if closes.notna().all():
                    momentum.append((symbol, closes.iloc[-1] / closes.iloc[0] - 1))
            history = historical.loc[:date].tail(config.lookback)
            if len(history) < config.lookback or history.index[-1] != date:
                continue
            path = _path(adapter, history, date, config.horizon)
            score = float(path.iloc[-1] / path.iloc[0] - 1)
            label = _label(market[symbol], future)
            scores.append((date, symbol, score, label, window_index))
            predictions.extend(
                (symbol, target, float(value), date, step, score, label, window_index, predicted_date)
                for step, (target, (predicted_date, value)) in enumerate(zip(future, path.items()), 1)
            )
            ranked.append((symbol, score))
        # Carry positions forward when no valid signal exists so data gaps do not trigger liquidation.
        for ranking, targets in ((ranked, model_targets), (momentum, momentum_targets)):
            if ranking:
                ranking.sort(key=lambda item: (-item[1], item[0]))
                targets[date] = [symbol for symbol, _ in ranking[:config.top_n]]
    return (
        pd.DataFrame(predictions, columns=[*PRED_COLUMNS, "score", "label", "window", "adapter_timestamp"]),
        pd.DataFrame(scores, columns=SCORE_COLUMNS),
        {"model": model_targets, "momentum20": momentum_targets, "equal_weight_hold": buy_hold_targets},
    )


def _portfolio_metrics(nav: pd.DataFrame, initial_cash: float) -> dict:
    """Summarize return, costs, risk, and trading metrics for one net asset value series."""
    ending = nav["nav"].iloc[-1]
    fees = nav["cost"].sum()
    return {
        "Annualized net return": (ending / initial_cash) ** (252 / len(nav)) - 1,
        "Net Sharpe": sharpe(nav["net_return"]),
        "Maximum drawdown": max_drawdown(pd.concat([pd.Series([initial_cash]), nav["nav"]], ignore_index=True)),
        "Turnover": turnover(nav["amount"], nav["opening_nav"]),
        "Gross profit": ending - initial_cash + fees,
        "Costs": fees,
        "Net profit": ending - initial_cash,
        "Unknown delisting settlements": int(nav["unknown_settlements"].sum()),
    }


def _fmt(value) -> str:
    """Show missing metrics as a dash."""
    return f"{value:.6g}" if pd.notna(value) else "—"


def _quality(scores, dates, nav, windows, portfolios, primary):
    """Check missing cross-sections, per-window elimination thresholds, and eligibility for promotion."""
    test_dates = pd.DatetimeIndex(list(dates))
    pearson = correlations(scores, dates=test_dates)
    rank = correlations(scores, rank=True, dates=test_dates)
    diagnostics = []
    consecutive = 0
    eliminated = False
    for index, window in enumerate(windows):
        window_dates = [day for day, slot in dates.items() if slot == index]
        if not window_dates:
            continue
        rank_mean = rank.reindex(window_dates).mean()
        returns = nav.loc[(nav["strategy"] == primary) & nav["timestamp"].isin(window.test), "net_return"]
        window_sharpe = sharpe(returns)
        consecutive = consecutive + 1 if rank_mean < 0.02 or window_sharpe < 0 else 0
        eliminated |= consecutive >= 2
        diagnostics.append((index + 1, window.test[0].date(), len(window_dates), rank_mean, window_sharpe))

    model, stress = portfolios["model"], portfolios["model_stress"]
    promote = len(test_dates) >= 50 and all(
        model["Annualized net return"] > portfolios[baseline]["Annualized net return"]
        and model["Net Sharpe"] > portfolios[baseline]["Net Sharpe"]
        and model["Maximum drawdown"] <= portfolios[baseline]["Maximum drawdown"]
        and stress["Annualized net return"] > portfolios[f"{baseline}_stress"]["Annualized net return"]
        for baseline in ("momentum20", "equal_weight_hold")
    )
    status = "Eliminated" if eliminated else "Eligible for paper trading" if promote else "Research"
    return pearson, rank, diagnostics, status


def _report(entry, run, scores, dates, nav, windows, portfolios, primary) -> str:
    """Render the leaderboard, metrics, window diagnostics, and actual sample counts."""
    pearson, rank, diagnostics, status = _quality(scores, dates, nav, windows, portfolios, primary)
    metrics = portfolios[primary]
    dataset = "Synthetic daily data" if run.config["dataset_path"] is None else "Local daily snapshot"
    if dataset == "Synthetic daily data":
        status = f"Synthetic run · {status}"
    paired = scores.dropna(subset=["score", "label"]).groupby("timestamp")
    constant = ((paired.size() >= 2) & (paired[["score", "label"]].nunique().min(axis=1) < 2)).sum()
    lines = [
        f"# Evaluation · {entry.name}@{entry.version}", "",
        "| Model | Version | Paper | Dataset | IC | RankIC | Net Sharpe | Maximum drawdown | Turnover | Finding | Status |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---|---|",
        f"| {entry.name} | {entry.version} | {entry.paper or '—'} | {dataset} | {_fmt(pearson.mean())} |"
        f" {_fmt(rank.mean())} | {_fmt(metrics['Net Sharpe'])} | {_fmt(metrics['Maximum drawdown'])} |"
        f" {_fmt(metrics['Turnover'])} | Net profit {_fmt(metrics['Net profit'])} | {status} |",
        "", f"Test signal periods: {len(dates)}. Valid IC cross-sections: {pearson.count()}. "
        f"Missing cross-sections: {pearson.isna().sum()} (constant: {constant}).",
        f"Symbol samples with labels: {scores['label'].count()}. Missing labels: {scores['label'].isna().sum()}.",
        "Unknown delisting settlements are booked at zero and counted by strategy. Gross profit equals net profit plus actual costs.",
        "", f"> {WARNING}", "", "## Portfolio metrics", "",
        "| Strategy | " + " | ".join(metrics) + " |",
        "|---|" + "---:|" * len(metrics),
    ]
    lines.extend(f"| {name} | " + " | ".join(map(_fmt, values.values())) + " |"
                 for name, values in portfolios.items())
    lines += [
        "", "## Test windows", "",
        "| Window | Test start | Signals | RankIC | Net Sharpe |",
        "|---:|---|---:|---:|---:|",
    ]
    lines.extend(f"| {index} | {start} | {count} | {_fmt(ric)} | {_fmt(sr)} |"
                 for index, start, count, ric, sr in diagnostics)
    return "\n".join(lines) + "\n"


def run_evaluation(config: ExperimentConfig, catalog: Catalog, expected: dict | None = None) -> str:
    """Run walk-forward evaluation with frozen weights, continuous order execution, and seven output files."""
    run = Run(catalog, "eval", config.model_dump())
    if config.rebalance_every > config.horizon:
        print(
            f"Warning: rebalance_every={config.rebalance_every} > horizon={config.horizon}. Holdings outlive the "
            "forecast, so IC and portfolio return measure different things. Keep them equal.",
            file=sys.stderr,
        )
    if config.model != "mock" and config.sample_count == 1:
        print(
            "Warning: sample_count=1 scores each (date, symbol) with one random draw, so IC/RankIC include "
            "sampling noise. Use sample_count >= 10 for a stable ranking estimate.",
            file=sys.stderr,
        )
    data, adapter, entry, hashes = _load(config, catalog, run, expected)
    calendar = pd.DatetimeIndex(data["timestamp"].unique()).sort_values()
    all_windows = list(walk_forward(calendar, config.windows, config.horizon))
    if not all_windows:
        raise ValueError("Market history is too short for a test window with settleable signals")
    if config.model != "mock" and not entry.released_at:
        raise ValueError("Register the model weights release date as released_at before running evaluation")
    cutoffs = [
        pd.Timestamp(value).tz_localize(None).normalize()
        for value in (entry.released_at, entry.trained_through)
        if value
    ]
    windows = all_windows
    if cutoffs:
        bound = max(cutoffs)
        windows = [window for window in all_windows if window.test[0] > bound]
        if not windows:
            raise ValueError(
                f"No test window starts after the weights release or fine-tuning cutoff date {bound.date()}. "
                "Shorten train/val or add more recent market data"
            )
        if len(windows) < len(all_windows):
            print(
                f"Note: skipping {len(all_windows) - len(windows)} test windows not later than {bound.date()} "
                "(prevents using data from the model's training period)",
                file=sys.stderr,
            )
    if config.test_start:
        bound = pd.Timestamp(config.test_start).normalize()
        windows = [window for window in windows if window.test[0] >= bound]
        if not windows:
            raise ValueError(f"No test window starts at or after test_start {bound.date()}")
    first_test = windows[0].test[0]
    start_index = calendar.get_loc(first_test)
    dates = {
        day: index for index, window in enumerate(windows) for day in window.test_signals
        if (calendar.get_loc(day) - start_index) % config.rebalance_every == 0
    }

    started = perf_counter()
    predictions, scores, targets = _evaluation_signals(data, calendar, dates, adapter, config)
    run.mark("signals", started)
    if predictions.empty:
        raise ValueError("No prediction samples meet lookback in test windows with settleable signals")

    started = perf_counter()
    last_day = calendar.get_loc(max(dates)) + config.horizon
    trading_dates = calendar[start_index:last_day + 1]
    bars = market_data(data, calendar)
    all_trades, all_nav, portfolios = [], [], {}
    for stress in (False, True):
        scenario = config.model_copy(update={"costs": config.costs.model_copy(update={"stress": stress})})
        for strategy, orders in targets.items():
            name = f"{strategy}_stress" if stress else strategy
            trades, nav = backtest(bars, trading_dates, orders, scenario)
            all_trades.append(trades.assign(strategy=name))
            all_nav.append(nav.assign(strategy=name))
            portfolios[name] = _portfolio_metrics(nav, config.initial_cash)
    run.mark("backtest", started)
    started = perf_counter()
    nav = pd.concat(all_nav, ignore_index=True)
    report = _report(entry, run, scores, dates, nav, windows, portfolios,
                     "model_stress" if config.costs.stress else "model")
    run.mark("metrics", started)
    filled = [frame for frame in all_trades if not frame.empty]
    return run.publish(
        predictions=predictions, trades=pd.concat(filled, ignore_index=True) if filled else all_trades[0],
        nav=nav, report=report, extra={"model_entry": entry.model_dump()}, **hashes,
    )


def run_finetune(
    request: FineTuneRequest, catalog: Catalog, expected: dict | None = None,
    progress: Callable[[float], None] | None = None,
) -> str:
    """Train an adapter that supports fine-tuning and publish its weights and reproduction metadata."""
    entry: ModelEntry = catalog.find(request.model, request.version)
    if entry.status != "ready":
        raise ModelUnavailable(f"Model is currently unavailable for fine-tuning: {entry.name}@{entry.version} ({entry.status})")
    run = Run(catalog, "finetune", request.model_dump())
    path = catalog.path(request.dataset_path)
    source_weights = catalog.path(entry.weights_path) if entry.weights_path else None
    run.config["dataset_path"] = catalog.recorded_path(path)
    started = perf_counter()
    data = read_data(path)
    hashes = {
        "data_hash": fingerprint(path),
        "weights_hash": fingerprint(source_weights) if source_weights is not None else frame_hash(pd.DataFrame()),
    }
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes)
        if expected.get("model_entry") != entry.model_dump():
            raise ValueError("Reproduction input check failed: model_entry")
    started = perf_counter()
    adapter = catalog.adapter(entry, source_weights, request.config.device, request.config.seed)
    fit = getattr(adapter, "finetune", None)
    if fit is None:
        raise ModelUnavailable(f"Model does not implement fine-tuning: {entry.name}@{entry.version}")
    run.mark("adapter_load", started)
    if progress is not None:
        progress(0.3)
    with tempfile.TemporaryDirectory(prefix="radar-finetune-") as temporary:
        weights = Path(temporary) / "weights"
        started = perf_counter()
        stats = fit(data, request.config.min_volatility, weights)
        checkpoint_hash = fingerprint(weights)
        run.mark("fit", started)
        if progress is not None:
            progress(0.8)
        return run.publish(
            predictions=pd.DataFrame(columns=PRED_COLUMNS), trades=pd.DataFrame(columns=TRADE_COLUMNS),
            nav=pd.DataFrame(columns=NAV_COLUMNS),
            report=(f"# Fine-tuning · {entry.name}@{entry.version}\n\n"
                    f"Use version `{run.run_id}` for prediction requests.\n\n"
                    "| Training statistic | Value |\n|---|---:|\n"
                    + "".join(f"| {key} | {_fmt(value)} |\n" for key, value in stats.items())
                    + f"\n> {WARNING}\n"),
            checkpoint=weights, extra={
                "checkpoint_hash": checkpoint_hash,
                "trained_through": data["timestamp"].max().date().isoformat(),
                "model_entry": entry.model_dump(),
            }, **hashes,
        )


def reproduce(manifest: Path, catalog: Catalog) -> str:
    """Rerun the operation from the manifest configuration and verify the source, data, and initial weights."""
    run = json.loads(manifest.read_text(encoding="utf-8"))
    if run["operation"] == "finetune":
        return run_finetune(FineTuneRequest.model_validate(run["config"]), catalog, run)
    if run["operation"] == "forecast":
        return run_forecast(ForecastConfig.model_validate(run["config"]), catalog, run)
    config = ExperimentConfig.model_validate(run["config"])
    if run["operation"] == "predict":
        return run_prediction(config, catalog, run)[0]
    if run["operation"] == "eval":
        return run_evaluation(config, catalog, run)
    raise ValueError(f"Unknown run operation: {run['operation']}")
