"""Exercise the full pipeline with a reproducible log-price random walk."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .base import BaseAdapter
from .registry import register


@register("mock")
class MockAdapter(BaseAdapter):
    """Generate paths from historical prices and a fixed seed, with support for loading fitted drift and volatility."""

    def load(self, weights_dir: str, device: str) -> None:
        """Load local fine-tuned weights or use fixed sample drift and volatility when no path is supplied."""
        self.parameters = None
        if weights_dir:
            self.parameters = json.loads((Path(weights_dir) / "mock.json").read_text())

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """Generate a future weekday open-price path using only the supplied historical close prices."""
        opens, _ = self._walk(df)
        return opens

    def _walk(self, df: pd.DataFrame) -> tuple[pd.Series, np.random.Generator]:
        close = df["close"].to_numpy(dtype="<f8")
        digest = hashlib.sha256(close.tobytes()).digest()
        rng = np.random.default_rng([self.seed, int.from_bytes(digest[:8], "little")])
        drift, volatility = 0.0, 0.018
        if self.parameters is not None:
            drift = self.parameters["drift"]
            volatility = self.parameters["volatility"]
        values = close[-1] * np.exp(np.cumsum(rng.normal(drift, volatility, self.horizon)))
        dates = pd.bdate_range(df.index[-1] + pd.offsets.BDay(), periods=self.horizon)
        return pd.Series(values, index=dates, name="open"), rng

    def predict_ohlc(self, df: pd.DataFrame, future: pd.DatetimeIndex | None = None) -> pd.DataFrame:
        """Add reproducible intraday moves to the mock open path on the supplied sessions."""
        path, rng = self._walk(df)
        opens = path.to_numpy()
        close = opens * np.exp(rng.normal(0, 0.006, self.horizon))
        high = np.maximum(opens, close) * rng.uniform(1.001, 1.01, self.horizon)
        low = np.minimum(opens, close) * rng.uniform(0.99, 0.999, self.horizon)
        return pd.DataFrame({
            "open": opens, "high": high, "low": low, "close": close,
            "volume": rng.integers(1000, 100000, self.horizon),
        }, index=path.index if future is None else future)

    def finetune(self, data: pd.DataFrame, min_volatility: float, destination: Path) -> dict:
        """Fit shared drift and volatility from per-symbol log returns and save reloadable weights."""
        quotes = data.loc[data["close"].notna()]
        returns = np.log(quotes["close"]).groupby(quotes["symbol"]).diff().dropna()
        if returns.empty:
            raise ValueError("Fine-tuning data must contain at least two valid close prices for one symbol")
        parameters = {
            "drift": float(returns.mean()),
            "volatility": max(float(returns.std(ddof=0)), min_volatility),
        }
        destination.mkdir(parents=True)
        (destination / "mock.json").write_text(json.dumps(parameters) + "\n")
        return {**parameters, "samples": len(returns)}
