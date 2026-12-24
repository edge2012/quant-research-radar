"""加载行情快照和固定种子的合成行情。"""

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
    """生成约三年半工作日的示例 OHLC 与可交易状态。"""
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
) -> pd.DataFrame:
    """读取本地 Parquet，校验日线主键、价格及回测所需的交易字段。"""
    if path is None:
        if not symbols:
            raise ValueError("合成行情需要指定标的")
        data = synthetic_data(symbols, seed)
    else:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(
                f"数据文件不存在：{path}\n"
                f"  导出真实行情到该路径，或先跑 scripts/make_sample_data.py 生成样例。"
            )
        data = pd.read_parquet(path)
    required = {"timestamp", "symbol", *OHLC}
    if trading:
        required.update(["amount", *FLAGS])
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"行情缺少字段：{', '.join(sorted(missing))}")
    if data["symbol"].isna().any():
        raise ValueError("行情 symbol 不能为空")
    data["symbol"] = data["symbol"].astype(str)
    if symbols is not None:
        data = data.loc[data["symbol"].isin(symbols)].copy()
        missing_symbols = set(symbols) - set(data["symbol"])
        if missing_symbols:
            raise ValueError(f"行情缺少标的：{', '.join(sorted(missing_symbols))}")
    data["timestamp"] = pd.to_datetime(data["timestamp"], errors="raise")
    if data.empty or data["timestamp"].isna().any():
        raise ValueError("行情及 timestamp 不能为空")
    if data["timestamp"].dt.tz is not None:
        data["timestamp"] = data["timestamp"].dt.tz_localize(None)
    data["timestamp"] = data["timestamp"].dt.normalize()
    if data.duplicated(["symbol", "timestamp"]).any():
        raise ValueError("同一标的同一交易日有重复行情")
    for column in OHLC:
        data[column] = pd.to_numeric(data[column], errors="raise").astype(float)
        available = data[column].dropna()
        if (available <= 0).any() or not np.isfinite(available).all():
            raise ValueError(f"{column} 必须为有限正数或缺失值")
    if trading:
        for column, default in (OPTIONAL_FLAGS | OPTIONAL_NUMBERS).items():
            if column not in data:
                data[column] = default
        for column in [*FLAGS, *OPTIONAL_FLAGS]:
            if not is_bool_dtype(data[column]) or data[column].isna().any():
                raise ValueError(f"{column} 必须为非空布尔值")
        for column in ["amount", *OPTIONAL_NUMBERS]:
            data[column] = pd.to_numeric(data[column], errors="raise").astype(float)
            available = data[column].dropna()
            if (available < 0).any() or not np.isfinite(available).all():
                raise ValueError(f"{column} 必须为有限非负数或缺失值")
        data["dividend"] = data["dividend"].fillna(0)
    return data.sort_values(["timestamp", "symbol"]).reset_index(drop=True)
