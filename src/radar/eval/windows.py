"""按交易日切分滚动训练、验证和测试段。"""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from radar.config import WindowSettings


@dataclass(frozen=True)
class Window:
    """同一滚动窗的训练、验证、测试和可结算信号日期。"""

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
    """训练及验证保留段内标签，测试可跨窗结算，末窗随交易日截短。"""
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
