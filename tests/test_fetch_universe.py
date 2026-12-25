"""Check volume normalization and snapshot validation without network access."""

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


@pytest.fixture
def snapshot_cli(fetch_universe, monkeypatch, tmp_path):
    universe = tmp_path / "a_share.yaml"
    universe.write_text("market: a\nsymbols: [600519.SH]\n", encoding="utf-8")
    out = tmp_path / "a_share.parquet"
    manifest = out.with_suffix(".parquet.manifest.json")
    monkeypatch.setattr(sys, "argv", ["fetch_universe.py", "--universe", str(universe), "--out", str(out)])

    frame = pd.DataFrame({
        "timestamp": pd.date_range(START, END),
        "symbol": "600519.SH",
        "open": 8,
        "high": 12,
        "low": 7,
        "close": 10,
        "amount": 240,
        "in_universe": True,
        "suspended": False,
        "limit_up": False,
        "limit_down": False,
    })
    monkeypatch.setitem(fetch_universe.FETCHERS, "a", lambda *args: (frame, []))
    return fetch_universe.main, frame, out, manifest


@pytest.mark.parametrize(
    ("volume", "error", "existing_snapshot"),
    [
        pytest.param(None, "missing the volume column", None, id="missing-volume"),
        pytest.param(float("nan"), "no finite volume values", None, id="all-nan"),
        pytest.param(float("inf"), "no finite volume values", None, id="all-infinite"),
        pytest.param(None, "missing the volume column", b"previous snapshot", id="existing-snapshot"),
    ],
)
def test_main_rejects_invalid_volume(snapshot_cli, capsys, volume, error, existing_snapshot):
    main, frame, out, manifest = snapshot_cli
    if volume is not None:
        frame["volume"] = volume
    if existing_snapshot is not None:
        out.write_bytes(existing_snapshot)

    assert main() != 0

    stderr = capsys.readouterr().err.splitlines()
    assert len(stderr) == 1
    assert stderr[0].startswith("a snapshot from baostock")
    assert error in stderr[0]
    if existing_snapshot is None:
        assert not out.exists()
    else:
        assert out.read_bytes() == existing_snapshot
    assert not manifest.exists()


def test_main_accepts_partial_volume(snapshot_cli, capsys):
    main, frame, out, manifest = snapshot_cli
    frame["volume"] = [25, float("nan"), 0]

    assert main() == 0

    stdout = capsys.readouterr().out.splitlines()
    assert [line for line in stdout if line.startswith("Non-finite volume")] == ["Non-finite volume values: 1"]
    pd.testing.assert_series_equal(pd.read_parquet(out)["volume"], frame["volume"])
    assert manifest.is_file()
