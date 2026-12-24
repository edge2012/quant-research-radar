"""模型推理的公共接口。"""

from abc import ABC, abstractmethod

import pandas as pd


class BaseAdapter(ABC):
    """以历史 OHLC 预测未来价格路径。"""

    def __init__(self, *, horizon: int = 6, seed: int = 42):
        self.horizon = horizon
        self.seed = seed

    @abstractmethod
    def load(self, weights_dir: str, device: str) -> None:
        """加载指定设备上的模型权重。"""

    @abstractmethod
    def predict(self, df: pd.DataFrame) -> pd.Series:
        """由历史 OHLC 返回未来各时间戳的预测价格。"""
