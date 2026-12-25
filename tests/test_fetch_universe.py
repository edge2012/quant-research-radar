"""Check volume normalization with in-memory vendor responses."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest


START = "2024-01-02"
END = "2024-01-04"


@pytest.fixture
def fetch_universe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import fetch_universe

    return fetch_universe


def test_a_share_volume(fetch_universe, monkeypatch):
    records = [
        [START, "8", "12", "7", "10", "25", "240", "1", "2", "0"],
        [END, "8", "12", "7", "10", "", "230", "1", "2", "0"],
    ]
    result = SimpleNamespace(
        error_code="0",
        next=Mock(side_effect=[True, True, False]),
        get_row_data=Mock(side_effect=records),
    )
    baostock = SimpleNamespace(
        login=lambda: SimpleNamespace(error_code="0"),
        logout=lambda: None,
        query_history_k_data_plus=lambda *args, **kwargs: result,
    )
    monkeypatch.setitem(sys.modules, "baostock", baostock)

    frame, failed = fetch_universe.fetch_a(["600519.SH"], START, END, 0)

    assert failed == []
    assert frame["volume"].iloc[0] == 25
    assert pd.isna(frame["volume"].iloc[1])
    assert frame["amount"].tolist() == [240, 230]


@pytest.mark.parametrize(
    ("market", "symbol", "response", "expected_amount"),
    [
        (
            "hk",
            "00700.HK",
            json.dumps({"data": {"hk00700": {"qfqday": [
                [START, "8", "10", "12", "7", "25"],
                ["2024-01-03", "8", "10", "12", "7"],
                [END, "8", "10", "12", "7", "0"],
            ]}}}),
            [250, 0, 0],
        ),
        (
            "us",
            "AAPL",
            "var t=(" + json.dumps([
                {"d": START, "o": "8", "c": "10", "h": "12", "l": "7", "v": "25"},
                {"d": "2024-01-03", "o": "8", "c": "10", "h": "12", "l": "7"},
                {"d": END, "o": "8", "c": "10", "h": "12", "l": "7", "v": "0"},
            ]) + ");",
            [250, 0, 0],
        ),
        (
            "crypto",
            "BTC-USDT",
            json.dumps({"data": [
                ["1704326400000", "8", "12", "7", "10", "0"],
                ["1704240000000", "8", "12", "7", "10", None, "", "230"],
                ["1704153600000", "8", "12", "7", "10", "25"],
            ]}),
            [250, 230, 0],
        ),
    ],
)
def test_web_volume(fetch_universe, monkeypatch, market, symbol, response, expected_amount):
    monkeypatch.setattr(fetch_universe, "_get_json", lambda *args, **kwargs: response)

    frame, failed = fetch_universe.FETCHERS[market]([symbol], START, END, 0)

    assert failed == []
    assert frame["volume"].iloc[0] == 25
    assert pd.isna(frame["volume"].iloc[1])
    assert frame["volume"].iloc[2] == 0
    assert frame["amount"].tolist() == expected_amount
