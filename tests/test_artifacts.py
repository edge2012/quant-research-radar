"""Verify end-to-end evaluation, run metadata, and reproducible results."""

import json
import os
from pathlib import Path

import pandas as pd

from radar.catalog import Catalog
from radar.config import ExperimentConfig, read_config
from radar.eval.runner import reproduce, run_evaluation

ROOT = Path(__file__).resolve().parents[1]


def test_mock_artifacts_and_replay(tmp_path):
    catalog = Catalog(ROOT, tmp_path)
    config = ExperimentConfig.model_validate(read_config(ROOT / "configs/mock.yaml"))
    run_id = run_evaluation(config, catalog)
    run_dir = tmp_path / run_id
    assert {item.name for item in run_dir.iterdir()} == {
        "run.json", "predictions.parquet", "trades.parquet", "nav.parquet",
        "report.md", "reproduce.sh", "env.txt",
    }
    record = json.loads((run_dir / "run.json").read_text())
    assert {
        "run_id", "code_sha", "weights_hash", "data_hash", "config", "env_lock_hash",
        "hardware", "started_at", "finished_at", "timings",
    } <= record.keys()
    assert record["run_id"] == run_id
    assert all(len(record[key]) == 64 for key in ("weights_hash", "data_hash", "env_lock_hash"))
    assert (run_dir / "env.txt").read_text()
    assert "does not support statistically significant conclusions" in (run_dir / "report.md").read_text()
    assert os.access(run_dir / "reproduce.sh", os.X_OK)
    next_dir = tmp_path / reproduce(run_dir / "run.json", catalog)
    for filename in ("predictions.parquet", "trades.parquet", "nav.parquet"):
        first = pd.read_parquet(run_dir / filename)
        assert not first.empty
        pd.testing.assert_frame_equal(first, pd.read_parquet(next_dir / filename))
    trades = pd.read_parquet(run_dir / "trades.parquet")
    assert (trades["shares"] % 100 == 0).all()
    assert {"model", "momentum20", "equal_weight_hold", "model_stress"} <= set(trades["strategy"])
