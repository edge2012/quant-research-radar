"""Verify that changing future data leaves past signals intact and check label boundaries across windows."""

import pandas as pd

from radar.adapters import get
from radar.config import ExperimentConfig, WindowSettings
from radar.data import OHLC, read_data
from radar.eval.runner import _evaluation_signals
from radar.eval.windows import walk_forward


def test_future_rewrite_preserves_historical_scores():
    config = ExperimentConfig(model="mock", version="v1", symbols=["600000.SH", "000001.SZ"])
    data = read_data(None, config.symbols, trading=True)
    calendar = pd.DatetimeIndex(data["timestamp"].unique())
    date = calendar[600]
    revised = data.copy()
    revised.loc[revised["timestamp"] == calendar[606], OHLC] *= 2

    adapter = get("mock")()
    adapter.load("", "cpu")
    predictions, scores, _ = _evaluation_signals(data, calendar, {date: 0}, adapter, config)
    new_predictions, new_scores, _ = _evaluation_signals(revised, calendar, {date: 0}, adapter, config)
    assert len(scores) == 2
    pd.testing.assert_series_equal(scores["score"], new_scores["score"])
    pd.testing.assert_series_equal(predictions["value"], new_predictions["value"])
    assert not scores["label"].equals(new_scores["label"])


def test_tail_and_label_boundaries():
    calendar = pd.bdate_range("2020-01-01", periods=31)
    windows = list(walk_forward(calendar, WindowSettings(train=10, val=6, test=8, step=8), 2))
    assert len(windows) == 2
    first, last = windows
    assert first.train_signals[-1] == calendar[7]
    assert first.val_signals[-1] == calendar[13]
    assert first.test_signals[-1] == calendar[23]
    assert last.test[-1] == calendar[-1]
    assert last.test_signals[-1] == calendar[-3]


def test_suspended_symbol_does_not_create_a_stale_signal():
    config = ExperimentConfig(model="mock", version="v1", symbols=["600000.SH", "000001.SZ"])
    data = read_data(None, config.symbols, trading=True)
    calendar = pd.DatetimeIndex(data["timestamp"].unique())
    date = calendar[600]
    data.loc[(data["timestamp"] == date) & (data["symbol"] == "600000.SH"), "suspended"] = True
    adapter = get("mock")()
    adapter.load("", "cpu")
    _, scores, _ = _evaluation_signals(data, calendar, {date: 0}, adapter, config)
    assert scores["symbol"].tolist() == ["000001.SZ"]
