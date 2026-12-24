"""使用可复现的对数价格随机游走演练全链路。"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .base import BaseAdapter
from .registry import register


@register("mock")
class MockAdapter(BaseAdapter):
    """由历史价格和固定种子生成路径，可加载拟合后的漂移与波动率。"""

    def load(self, weights_dir: str, device: str) -> None:
        """读取本地微调权重，空路径使用固定的示例漂移与波动率。"""
        self.parameters = None
        if weights_dir:
            self.parameters = json.loads((Path(weights_dir) / "mock.json").read_text())

    def predict(self, df: pd.DataFrame) -> pd.Series:
        """只使用传入的历史收盘价生成未来工作日开盘路径。"""
        close = df["close"].to_numpy(dtype="<f8")
        digest = hashlib.sha256(close.tobytes()).digest()
        rng = np.random.default_rng([self.seed, int.from_bytes(digest[:8], "little")])
        drift, volatility = 0.0, 0.018
        if self.parameters is not None:
            drift = self.parameters["drift"]
            volatility = self.parameters["volatility"]
        values = close[-1] * np.exp(np.cumsum(rng.normal(drift, volatility, self.horizon)))
        dates = pd.bdate_range(df.index[-1] + pd.offsets.BDay(), periods=self.horizon)
        return pd.Series(values, index=dates, name="open")

    def finetune(self, data: pd.DataFrame, min_volatility: float, destination: Path) -> dict:
        """按标的拟合对数收益的公共漂移和波动率，保存可重新加载的权重。"""
        quotes = data.loc[data["close"].notna()]
        returns = np.log(quotes["close"]).groupby(quotes["symbol"]).diff().dropna()
        if returns.empty:
            raise ValueError("微调数据至少需要一个标的的两个有效收盘价")
        parameters = {
            "drift": float(returns.mean()),
            "volatility": max(float(returns.std(ddof=0)), min_volatility),
        }
        destination.mkdir(parents=True)
        (destination / "mock.json").write_text(json.dumps(parameters) + "\n")
        return {**parameters, "samples": len(returns)}
