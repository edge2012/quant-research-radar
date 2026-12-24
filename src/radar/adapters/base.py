"""Shared interface for model inference."""

from abc import ABC, abstractmethod

import pandas as pd


class BaseAdapter(ABC):
    """Predict a future price path from historical OHLC."""

    def __init__(self, *, horizon: int = 6, seed: int = 42):
        self.horizon = horizon
        self.seed = seed

    @abstractmethod
    def load(self, weights_dir: str, device: str) -> None:
        """Load model weights on the specified device."""

    @abstractmethod
    def predict(self, df: pd.DataFrame) -> pd.Series:
        """Return predicted prices at future timestamps using historical OHLC."""
