"""Compare a single-symbol forecast with observed closes and a flat price path."""

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from radar.adapters.base import BaseAdapter
from radar.adapters.kronos import SNAPSHOT_FILES, local_snapshots
from radar.artifacts import Run, fingerprint, frame_hash
from radar.catalog import Catalog, ModelEntry
from radar.config import BatchConfig, ForecastConfig
from radar.data import OHLC, read_data
from radar.forecast_chart import render_svg

FORECAST_SEED = 42


@dataclass(frozen=True)
class SymbolForecast:
    """Reference prices, chart history, and aligned future paths for one symbol."""

    symbol: str
    reference_date: pd.Timestamp
    reference_close: float
    chart_history: pd.Series
    future: pd.DataFrame


class InsufficientHistory(ValueError):
    """The symbol has too few valid bars to fill the model context."""


@dataclass(frozen=True)
class PathMetrics:
    mae: float
    mape: float
    direction_hit_rate: float
    endpoint_return: float
    endpoint_error: float
    max_error_index: int | None


def path_metrics(anchor: float, prices: np.ndarray, actual: np.ndarray) -> PathMetrics:
    """Compare equally sized paths with NaN for missing observations.

    Percentage metrics are expressed in percent. Endpoint error is signed in percentage points.
    """
    errors = np.abs(prices - actual)
    paired = np.flatnonzero(np.isfinite(errors))
    mae = float(errors[paired].mean()) if paired.size else float("nan")
    moves = np.diff(prices, prepend=anchor)
    actual_moves = np.diff(actual, prepend=anchor)
    comparable = np.isfinite(moves) & np.isfinite(actual_moves)
    calls = comparable & (np.sign(moves) != 0)
    hits = np.sign(moves[calls]) == np.sign(actual_moves[calls])

    return PathMetrics(
        mae=mae,
        mape=100 * mae / anchor,
        direction_hit_rate=100 * float(hits.mean()) if hits.size else float("nan"),
        endpoint_return=100 * (prices[-1] / anchor - 1),
        endpoint_error=100 * (prices[-1] - actual[-1]) / anchor,
        max_error_index=int(paired[errors[paired].argmax()]) if paired.size else None,
    )


def _format(value: float, suffix: str = "") -> str:
    return "—" if pd.isna(value) else f"{value:,.2f}{suffix}"


def _markdown(
    config: ForecastConfig, model: str, reference_close: float, reference_date: pd.Timestamp, future: pd.DataFrame,
) -> str:
    actual = future["Actual"].to_numpy()
    metrics = [path_metrics(reference_close, future[column].to_numpy(), actual) for column in future]

    def max_error_day(metric: PathMetrics, column: str) -> str:
        index = metric.max_error_index
        if index is None or column == "Actual":
            return "—"
        error = abs(future[column].iat[index] - actual[index])
        return f"{future.index[index].date()} ({_format(error)})"

    rows = [
        ("MAE (price units)", [_format(item.mae) for item in metrics]),
        ("MAPE (relative to reference close)", [_format(item.mape, "%") for item in metrics]),
        ("Daily direction hit rate", [
            _format(item.direction_hit_rate, "%") if column != "Actual" else "—"
            for item, column in zip(metrics, future)
        ]),
        ("Endpoint cumulative return", [_format(item.endpoint_return, "%") for item in metrics]),
        ("Endpoint return error", [_format(item.endpoint_error, " pp") for item in metrics]),
        ("Maximum deviation day (absolute error)",
         [max_error_day(item, column) for item, column in zip(metrics, future)]),
    ]
    lines = [
        f"# Forecast · {config.symbol}",
        "",
        f"Model **{model}** · Signal date **{config.as_of}** · Horizon **{config.horizon} trading days**",
        "",
        f"Reference close **{_format(reference_close)}** on **{reference_date.date()}**. "
        f"Actual closes available for **{np.isfinite(actual).sum()} of {config.horizon}** steps.",
        "",
        "![Historical, forecast, actual, and flat baseline close prices](forecast.svg)",
        "",
        "| Metric | Model forecast | Random walk (flat) | Actual |",
        "|---|---:|---:|---:|",
        *(f"| {name} | {' | '.join(values)} |" for name, values in rows),
        "",
        "MAE and MAPE use steps with observed closes. MAPE divides MAE by the reference close. "
        "Direction compares non-flat forecast moves with actual close changes from the reference close. "
        "A flat forecast has no direction and shows a dash; steps with a missing close are skipped. "
        f"Endpoint returns use step {config.horizon}. Endpoint error is the path return minus the actual return.",
        "",
        "## Daily close prices",
        "",
        "| Step | Date | Model forecast | Random walk (flat) | Actual |",
        "|---:|---|---:|---:|---:|",
    ]
    for step, (day, predicted, baseline, observed) in enumerate(future.itertuples(name=None), 1):
        lines.append(
            f"| {step} | {day.date()} | {_format(predicted)} | {_format(baseline)} | {_format(observed)} |"
        )
    lines.extend([
        "",
        "Forecast steps follow the symbol's dates in the snapshot. Beyond the snapshot, weekday dates are estimates. "
        "A dash indicates an unavailable value or an inapplicable comparison.",
        "",
        "This single forecast illustrates model behavior and supports visual inspection only.",
    ])
    return "\n".join(lines) + "\n"


def warn_single_sample(config: BatchConfig | ForecastConfig) -> None:
    """Warn when a real model will return a single sampled path."""
    if config.model != "mock" and config.sample_count == 1:
        print(
            "Warning: sample_count=1 returns one random draw from the model distribution, not its "
            "expected path. The preset forecast configs use sample_count=50.",
            file=sys.stderr,
        )


def forecast_weights_hash(entry: ModelEntry, weights: Path | None) -> str:
    """Fingerprint the local weights used by a forecast adapter."""
    if entry.name == "kronos" and weights is not None:
        snapshots = local_snapshots(weights, entry.version)
        digests = [fingerprint(snapshot / filename) for snapshot in snapshots for filename in SNAPSHOT_FILES]
        return hashlib.sha256("".join(digests).encode()).hexdigest()
    return fingerprint(weights) if weights is not None else frame_hash(pd.DataFrame())


def _context(config: ForecastConfig, history: pd.DataFrame) -> pd.DataFrame:
    context = history.dropna(subset=OHLC).tail(config.lookback)
    if len(context) < config.lookback:
        raise InsufficientHistory(
            f"{config.symbol} has fewer than lookback={config.lookback} valid bars through {config.as_of}"
        )
    return context


def forecast_symbol(config: ForecastConfig, bars: pd.DataFrame, adapter: BaseAdapter) -> SymbolForecast:
    """Forecast one symbol from sorted, timestamp-indexed bars using a loaded adapter."""
    as_of = pd.Timestamp(config.as_of)
    history = bars.loc[:as_of]
    context = _context(config, history)
    closes = history["close"].dropna()
    reference_date = closes.index[-1]
    reference_close = float(closes.iat[-1])
    chart_history = history.loc[:reference_date, "close"].tail(config.history + 1)

    predicted = adapter.predict(context).to_numpy()
    if len(predicted) != config.horizon or not np.isfinite(predicted).all() or (predicted <= 0).any():
        raise ValueError("The adapter must return horizon finite positive prices")

    observed = bars.loc[bars.index > as_of, "close"].head(config.horizon)
    last_day = observed.index[-1] if len(observed) else as_of
    remaining_days = pd.bdate_range(last_day + pd.offsets.BDay(), periods=config.horizon - len(observed))
    days = observed.index.append(remaining_days)
    future = pd.DataFrame({
        "Model forecast": predicted,
        "Random walk (flat)": reference_close,
        "Actual": observed.reindex(days),
    }, index=days)
    return SymbolForecast(config.symbol, reference_date, reference_close, chart_history, future)


def run_forecast(config: ForecastConfig, catalog: Catalog, expected: dict | None = None) -> str:
    """Run one fixed-seed forecast and atomically publish its chart and comparisons."""
    version = "v1" if (config.model, config.version) == ("mock", "small") else config.version
    entry = catalog.find(config.model, version)
    path = catalog.path(config.dataset_path)
    weights = catalog.path(entry.weights_path) if entry.weights_path else None
    run = Run(catalog, "forecast", config.model_dump(mode="json"))
    warn_single_sample(config)
    run.config["dataset_path"] = catalog.recorded_path(path)
    run.config["version"] = entry.version

    started = perf_counter()
    weights_hash = forecast_weights_hash(entry, weights)
    bars = read_data(path, [config.symbol]).set_index("timestamp")
    as_of = pd.Timestamp(config.as_of)
    # Check data sufficiency before loading the model.
    _context(config, bars.loc[:as_of])
    hashes = {"data_hash": fingerprint(path), "weights_hash": weights_hash}
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes)
        if expected.get("model_entry") != entry.model_dump():
            raise ValueError("Reproduction input check failed: model_entry")

    started = perf_counter()
    adapter = catalog.adapter(
        entry, weights, config.device, FORECAST_SEED, config.horizon,
        lookback=config.lookback, sample_count=config.sample_count,
    )
    run.mark("adapter_load", started)

    started = perf_counter()
    forecast = forecast_symbol(config, bars, adapter)
    run.mark("predict", started)

    started = perf_counter()
    files = {
        "forecast.md": _markdown(
            config, f"{entry.name}@{entry.version}", forecast.reference_close, forecast.reference_date, forecast.future,
        ),
        "forecast.svg": render_svg(
            forecast.symbol, as_of, forecast.chart_history, forecast.future,
            subtitle=f"{entry.name}@{entry.version} · {config.sample_count} "
            f"sample{'s' if config.sample_count != 1 else ''}",
        ),
    }
    run.mark("comparison", started)
    return run.publish_files(files, extra={"model_entry": entry.model_dump(), "seed": FORECAST_SEED}, **hashes)
