"""Split walk-forward training, validation, and test periods by trading day."""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from radar.config import WindowSettings


@dataclass(frozen=True)
class Window:
    """Training, validation, test, and settleable signal dates for a walk-forward window."""

    train: pd.DatetimeIndex
    val: pd.DatetimeIndex
    test: pd.DatetimeIndex
    train_signals: pd.DatetimeIndex
    val_signals: pd.DatetimeIndex
    test_signals: pd.DatetimeIndex


def walk_forward(
    calendar: pd.DatetimeIndex,
    settings: WindowSettings | None = None,
    horizon: int = 6,
) -> Iterator[Window]:
    """Keep training and validation labels within their periods, allow test settlement across windows, and trim the final window to the trading calendar."""
    settings = settings or WindowSettings()
    for start in range(0, len(calendar) - settings.train - settings.val - horizon, settings.step):
        val_start = start + settings.train
        test_start = val_start + settings.val
        train = calendar[start:val_start]
        val = calendar[val_start:test_start]
        test = calendar[test_start:test_start + settings.test]
        yield Window(
            train, val, test, train[:-horizon], val[:-horizon],
            calendar[test_start:min(test_start + settings.test, len(calendar) - horizon)],
        )
