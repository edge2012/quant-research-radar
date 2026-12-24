"""Check round lots, look-ahead prevention, order execution constraints, and delisting settlements."""

import numpy as np
import pandas as pd
import pytest

from radar.config import ExperimentConfig
from radar.eval.backtest import backtest, market_data


def test_execution_constraints_and_settlement():
    config = ExperimentConfig(
        model="mock", version="v1", symbols=["A", "B"], initial_cash=50_000,
    )
    dates = pd.bdate_range("2024-01-01", periods=26)
    records = []
    for index, day in enumerate(dates):
        for symbol in config.symbols:
            records.append({
                "timestamp": day, "symbol": symbol, "open": 10.0, "close": 10.0,
                "amount": 150_000 if index < 20 else 2_000_000,
                "suspended": index == 23 and symbol == "B",
                "limit_up": index == 21 and symbol == "B",
                "limit_down": index == 21 and symbol == "A",
                "delisted": index == 24 and symbol == "B",
                "dividend": 1.0 if index == 23 and symbol == "B" else 0.0,
                "settlement": np.nan,
            })
    bars = market_data(pd.DataFrame(records), dates)
    targets = {dates[19]: ["A"], dates[20]: ["B"], dates[21]: ["B"]}
    trades, nav = backtest(bars, dates[19:], targets, config)

    assert trades.loc[0, ["status", "reason", "shares"]].tolist() == ["partial", "adv_limit", 100]
    rejected = trades.loc[trades["timestamp"] == dates[21]]
    assert rejected["reason"].tolist() == ["limit_down", "limit_up"]
    filled = trades.loc[trades["timestamp"] == dates[22]]
    assert filled["side"].tolist() == ["sell", "buy"]
    assert filled["cost"].tolist() == pytest.approx([1.3, 2.4])
    by_date = nav.set_index("timestamp")
    assert by_date.loc[dates[23], "dividends"] == 300
    assert by_date.loc[dates[24], "unknown_settlements"] == 1
    assert by_date.loc[dates[24], "nav"] == pytest.approx(by_date.loc[dates[23], "nav"] - 3000)
