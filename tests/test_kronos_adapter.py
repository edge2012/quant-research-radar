"""Test local Kronos loading and MPS fallback without Torch."""

import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from radar.adapters import get
from radar.catalog import Catalog, ModelEntry


@pytest.mark.parametrize("version", ["small", "base"])
def test_kronos_retries_on_cpu_and_keeps_amount(tmp_path, monkeypatch, capsys, version):
    vendor = tmp_path / "vendor/kronos"
    (vendor / "model").mkdir(parents=True)
    (vendor / "model/__init__.py").touch()
    monkeypatch.setenv("RADAR_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "path", sys.path.copy())

    weights = tmp_path / "weights"
    for name in (f"Kronos-{version}", "Kronos-Tokenizer-base"):
        snapshot = weights / name
        snapshot.mkdir(parents=True)
        (snapshot / "config.json").touch()
        (snapshot / "model.safetensors").touch()

    snapshots, attempts, seeds = [], [], []

    class LocalModel:
        @classmethod
        def from_pretrained(cls, path, *, local_files_only):
            assert local_files_only
            snapshots.append(path)
            return cls()

        def eval(self):
            return self

    class FakePredictor:
        def __init__(self, model, tokenizer, *, device, max_context):
            self.device = device
            assert max_context == 512
            assert sys.path[0] == str(vendor)

        def predict(self, *, df, x_timestamp, y_timestamp, pred_len, sample_count, verbose):
            attempts.append(self.device)
            assert len(df) == 2 and df.index.equals(x_timestamp.index)
            assert df["amount"].tolist() == [1100.0, 1200.0]
            assert df["volume"].eq(0.0).all()
            assert x_timestamp.dt.day.tolist() == [8, 9]
            assert y_timestamp.dt.day.tolist() == [12, 13]
            assert pred_len == 2 and sample_count == 8 and not verbose
            if self.device == "mps":
                raise NotImplementedError("MPS does not support this sampling operator")
            return pd.DataFrame({"open": [11.0, 14.0], "close": [12.0, 13.0]}, index=y_timestamp)

    monkeypatch.setitem(sys.modules, "model", SimpleNamespace(
        Kronos=LocalModel, KronosTokenizer=LocalModel, KronosPredictor=FakePredictor,
    ))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True)),
        manual_seed=seeds.append,
    ))

    entry = ModelEntry(name="kronos", version=version, params_m=0, status="ready")
    adapter = Catalog(tmp_path).adapter(entry, weights, "auto", 42, horizon=2, lookback=2, sample_count=8)
    history = pd.DataFrame(
        {"open": [10.0, 11.0, 12.0], "high": [11.0, 12.0, 13.0], "low": [9.0, 10.0, 11.0],
         "close": [10.0, 11.0, 12.0], "amount": [1000.0, 1100.0, 1200.0]},
        index=pd.bdate_range("2026-01-07", periods=3),
    )
    expected = pd.Series([12.0, 13.0], index=pd.bdate_range("2026-01-12", periods=2), name="close")
    pd.testing.assert_series_equal(adapter.predict(history), expected)
    pd.testing.assert_series_equal(adapter.predict(history), expected)
    assert "volume" not in history
    assert snapshots == [str(weights / "Kronos-Tokenizer-base"), str(weights / f"Kronos-{version}")]
    assert attempts == ["mps", "cpu", "cpu"]
    assert seeds == [42, 42, 42]
    assert capsys.readouterr().err.count("switched to CPU") == 1


def test_kronos_missing_weights_include_setup_hint(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"Kronos-base.*bash scripts/macbook_setup\.sh"):
        get("kronos")(version="base").load(str(tmp_path / "weights"), "auto")
