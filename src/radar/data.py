"""Load market data snapshots and fixed-seed synthetic market data."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.api.types import is_bool_dtype

OHLC = ["open", "high", "low", "close"]
FLAGS = ["in_universe", "suspended", "limit_up", "limit_down"]
OPTIONAL_FLAGS = {"delisted": False}
OPTIONAL_NUMBERS = {"dividend": 0.0, "settlement": np.nan}


def synthetic_data(symbols: list[str], seed: int, *, start: str = "2020-01-02") -> pd.DataFrame:
    """Generate sample OHLC and tradability flags for about three and a half years of weekdays."""
    dates = pd.bdate_range(start, periods=850)
    frames = []
    for symbol in symbols:
        symbol_seed = int.from_bytes(hashlib.sha256(symbol.encode()).digest()[:8], "little")
        rng = np.random.default_rng([seed, symbol_seed])
        close = 35 * np.exp(np.cumsum(rng.normal(0.0002, 0.018, len(dates))))
        opening = close * np.exp(rng.normal(0, 0.005, len(dates)))
        frames.append(pd.DataFrame({
            "timestamp": dates,
            "symbol": symbol,
            "open": opening,
            "high": np.maximum(opening, close) * 1.01,
            "low": np.minimum(opening, close) * 0.99,
            "close": close,
            "amount": close * rng.integers(2_000_000, 5_000_000, len(dates)),
            "in_universe": True,
            "suspended": False,
            "limit_up": False,
            "limit_down": False,
        }))
    return pd.concat(frames, ignore_index=True)


def read_data(
    path: Path | None,
    symbols: list[str] | None = None,
    seed: int = 42,
    *,
    trading: bool = False,
    allow_missing_symbols: bool = False,
) -> pd.DataFrame:
    """Read and validate local daily bars, optionally allowing requested symbols to be absent."""
    if path is None:
        if not symbols:
            raise ValueError("Specify symbols for synthetic market data")
        data = synthetic_data(symbols, seed)
    else:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(
                f"Market data file does not exist: {path}\n"
                f"  Export market data to this path or run scripts/make_sample_data.py to generate a sample."
            )
        data = pd.read_parquet(path)
    required = {"timestamp", "symbol", *OHLC}
    if trading:
        required.update(["amount", *FLAGS])
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"Missing market data fields: {', '.join(sorted(missing))}")
    if data["symbol"].isna().any():
        raise ValueError("Market data symbol must be nonempty")
    data["symbol"] = data["symbol"].astype(str)
    if symbols is not None:
        data = data.loc[data["symbol"].isin(symbols)].copy()
        missing_symbols = set(symbols) - set(data["symbol"])
        if missing_symbols and not allow_missing_symbols:
            raise ValueError(f"Missing symbols in market data: {', '.join(sorted(missing_symbols))}")
    data["timestamp"] = pd.to_datetime(data["timestamp"], errors="raise")
    if (data.empty and not allow_missing_symbols) or data["timestamp"].isna().any():
        raise ValueError("Market data must be nonempty and timestamp must be present")
    if data["timestamp"].dt.tz is not None:
        data["timestamp"] = data["timestamp"].dt.tz_localize(None)
    data["timestamp"] = data["timestamp"].dt.normalize()
    if data.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("Duplicate market data for the same symbol and trading day")
    for column in OHLC:
        data[column] = pd.to_numeric(data[column], errors="raise").astype(float)
        available = data[column].dropna()
        if (available <= 0).any() or not np.isfinite(available).all():
            raise ValueError(f"{column} must be finite and positive or missing")
    if trading:
        for column, default in (OPTIONAL_FLAGS | OPTIONAL_NUMBERS).items():
            if column not in data:
                data[column] = default
        for column in [*FLAGS, *OPTIONAL_FLAGS]:
            if not is_bool_dtype(data[column]) or data[column].isna().any():
                raise ValueError(f"{column} must contain non-null boolean values")
        for column in ["amount", *OPTIONAL_NUMBERS]:
            data[column] = pd.to_numeric(data[column], errors="raise").astype(float)
            available = data[column].dropna()
            if (available < 0).any() or not np.isfinite(available).all():
                raise ValueError(f"{column} must be finite and nonnegative or missing")
        data["dividend"] = data["dividend"].fillna(0)
    return data.sort_values(["timestamp", "symbol"]).reset_index(drop=True)
