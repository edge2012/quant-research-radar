"""Verify that MockAdapter follows the contract from historical OHLC to future price paths."""

import pandas as pd

from radar.adapters import get
from radar.adapters.base import BaseAdapter
from radar.data import OHLC, read_data


def test_mock_adapter_contract():
    data = read_data(None, ["600000.SH"])
    history = data.set_index("timestamp")[OHLC].head(128)
    adapter = get("mock")(horizon=6, seed=42)
    assert isinstance(adapter, BaseAdapter)
    adapter.load("", "cpu")
    result = adapter.predict(history)

    assert isinstance(result, pd.Series)
    assert isinstance(result.index, pd.DatetimeIndex)
    assert len(result) == 6
    assert result.index.is_monotonic_increasing
    assert result.index[0] > history.index[-1]
    assert (result > 0).all()
    pd.testing.assert_series_equal(result, adapter.predict(history))
