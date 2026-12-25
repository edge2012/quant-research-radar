"""Exercise universe scoring, report artifacts, and CLI error handling."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from radar import batch
from radar.catalog import Catalog
from radar.data import synthetic_data
from radar.serving.cli import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def batch_inputs(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setenv("RADAR_PROJECT_ROOT", str(ROOT))
    monkeypatch.setenv("RADAR_RESULTS_DIR", str(tmp_path / "results"))
    data_path = tmp_path / "bars.parquet"
    data = synthetic_data(["AAA", "BBB"], seed=42, start="2026-01-01")
    data.loc[data["timestamp"] <= "2026-09-15"].to_parquet(data_path)
    universe = tmp_path / "universe.yaml"
    universe.write_text(
        "market: test\nsymbols:\n"
        "  - {symbol: AAA, name: Alpha, type: blue_chip}\n"
        "  - {symbol: BBB, name: Beta, type: tech}\n",
        encoding="utf-8",
    )
    config = tmp_path / "batch.yaml"
    config.write_text(
        f"universe: {universe}\nmodel: mock\nas_of: 2026-09-01\ndataset_path: {data_path}\n",
        encoding="utf-8",
    )
    return config, data_path


def _run(config: Path) -> Path:
    result = CliRunner().invoke(app, ["batch", "--config", str(config)])
    assert result.exit_code == 0, result.output
    return config.parent / "results" / result.stdout.strip()


def test_batch_reports_and_replay(batch_inputs):
    config, _ = batch_inputs
    original_adapter = Catalog.adapter
    with (
        patch.object(batch, "read_data", wraps=batch.read_data) as read,
        patch.object(Catalog, "adapter", autospec=True, side_effect=original_adapter) as load,
    ):
        directory = _run(config)
        read.assert_called_once()
        load.assert_called_once()

    scores = pd.read_csv(directory / "batch.csv")
    assert list(scores.columns) == [
        "symbol", "name", "type", "mae", "flat_mae", "delta_mae_pct", "direction_hit_rate",
        "endpoint_model_pct", "endpoint_actual_pct", "endpoint_error_pp", "verdict", "beats_constant",
    ]
    assert scores["symbol"].tolist() == ["AAA", "BBB"]
    assert scores["name"].tolist() == ["Alpha", "Beta"]
    assert scores["type"].tolist() == ["blue_chip", "tech"]
    assert {chart.name for chart in (directory / "charts").iterdir()} == {"AAA.svg", "BBB.svg"}
    for chart in (directory / "charts").iterdir():
        assert "mock@v1 · 50 samples" in chart.read_text(encoding="utf-8")

    report = (directory / "batch.md").read_text(encoding="utf-8")
    wins = int((scores["mae"] < scores["flat_mae"]).sum())
    count = len(scores)
    constant_wins = int(scores["beats_constant"].sum())
    win_rate = wins / count
    verdict = report.split("## Verdict\n\n")[1].splitlines()
    assert verdict[0].endswith("(n=2, p=—) — too few scored symbols to rank.")
    assert verdict[2] == (
        f"- Against baselines: {wins}/{count} symbols beat the flat baseline; "
        f"{constant_wins}/{count} beat a constant drift at the same median."
    )
    assert f"| all | {count} | {wins} ({win_rate:.0%}) |" in report
    assert "| blue_chip | 1 |" in report
    assert "| tech | 1 |" in report

    manifest = directory / "run.json"
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assert record["operation"] == "batch"
    assert record["universe"] == str(config.with_name("universe.yaml"))
    assert record["model_entry"]["version"] == "v1"
    assert all(len(record[key]) == 64 for key in ("data_hash", "weights_hash", "universe_hash"))
    assert (directory / "reproduce.sh").stat().st_mode & 0o111
    replay = CliRunner().invoke(app, ["reproduce", str(manifest)])
    assert replay.exit_code == 0, replay.output
    for filename in ("batch.md", "batch.csv", "charts/AAA.svg", "charts/BBB.svg"):
        assert (directory.parent / replay.stdout.strip() / filename).read_bytes() == (directory / filename).read_bytes()


@pytest.mark.parametrize(
    ("prediction_returns", "expected_ic", "expected_reading", "expected_wins"),
    [
        ([-0.125] * 5, None, "no usable ordering.", 0),
        ([-0.5, -0.375, -0.25, -0.125, 0], 1, "the ordering is positive and unlikely at this sample size.", 4),
        ([0, -0.125, -0.25, -0.375, -0.5], -1, "the ordering is inverted.", 0),
    ],
)
def test_batch_cross_section(
    batch_inputs, prediction_returns, expected_ic, expected_reading, expected_wins,
):
    config, data_path = batch_inputs
    symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    actual_returns = [-0.5, -0.375, -0.25, -0.125, 0]
    data = synthetic_data(symbols, seed=42, start="2026-01-01")
    data = data.loc[data["timestamp"] <= "2026-09-15"].copy()
    signal = data["timestamp"].eq("2026-09-01")
    after_signal = data["timestamp"].gt("2026-09-01")
    steps = np.arange(1, 11) / 10
    for index, (symbol, actual_return) in enumerate(zip(symbols, actual_returns)):
        member = data["symbol"].eq(symbol)
        anchor = 32.0 * 2 ** index
        data.loc[member & signal, "close"] = anchor
        data.loc[member & after_signal, "close"] = anchor * (1 + actual_return) ** steps
    data.to_parquet(data_path)
    config.with_name("universe.yaml").write_text(
        "market: test\nsymbols:\n"
        + "".join(f"  - {{symbol: {symbol}, name: {symbol}, type: test}}\n" for symbol in symbols),
        encoding="utf-8",
    )

    class FixedPathAdapter:
        def predict(self, context):
            symbol = context["symbol"].iat[-1]
            anchor = context["close"].iat[-1]
            return pd.Series(anchor * (1 + prediction_returns[symbols.index(symbol)]) ** steps)

    with patch.object(Catalog, "adapter", return_value=FixedPathAdapter()):
        directory = _run(config)

    scores = pd.read_csv(directory / "batch.csv", dtype={"beats_constant": str})
    report = (directory / "batch.md").read_text(encoding="utf-8")
    cross_section, _ = report.split("## Cross-section\n\n")[1].split("\n\n## Aggregates")
    cells = cross_section.splitlines()[-1].strip("|").split("|")
    ic, p, predicted, actual, bias, wins, delta = [cell.strip() for cell in cells]
    predicted_pct = scores["endpoint_model_pct"]
    actual_pct = scores["endpoint_actual_pct"]
    assert predicted == f"{predicted_pct.median():+.1f}%"
    assert actual == f"{actual_pct.median():+.1f}%"
    assert bias == f"{predicted_pct.median() - actual_pct.median():+.1f} pp"
    assert int(wins) == scores["beats_constant"].eq("true").sum() == expected_wins
    assert set(scores["beats_constant"]) <= {"true", "false"}
    anchors = data.loc[signal, "close"].to_numpy()
    constant = anchors[:, None] * (1 + predicted_pct.median() / 100) ** steps
    observed = data.loc[after_signal, "close"].to_numpy().reshape(len(symbols), len(steps))
    constant_mae = pd.Series(np.abs(constant - observed).mean(axis=1))
    median_delta = (100 * (scores["mae"] - constant_mae) / constant_mae.replace(0, np.nan)).median()
    assert delta == f"{median_delta:.1f}%"
    if expected_ic is None:
        assert predicted_pct.nunique() == 1
        assert scores["verdict"].eq("beats_flat").any()
        assert (ic, p) == ("—", "—")
    else:
        csv_ic = predicted_pct.rank().corr(actual_pct.rank())
        assert csv_ic == pytest.approx(expected_ic)
        assert float(ic) == pytest.approx(csv_ic)
        assert p == "0.00"
    assert f"- Cross-section: rank IC {ic} (n=5, p={p}) — {expected_reading}" in report
    assert f"(bias {bias})." in report


@pytest.mark.parametrize(
    ("start", "end", "reason"),
    [
        ("2026-08-28", "2026-09-15", "fewer than lookback=128 valid bars"),
        ("2026-01-01", "2026-09-02", "Fewer than 2 observed closes"),
        ("2026-09-16", "2026-09-17", "No bars in the dataset"),
    ],
)
def test_batch_skips_symbols_with_insufficient_data(batch_inputs, start, end, reason):
    config, data_path = batch_inputs
    data = pd.read_parquet(data_path)
    data.loc[(data["symbol"] == "AAA") | data["timestamp"].between(start, end)].to_parquet(data_path)

    directory = _run(config)
    assert pd.read_csv(directory / "batch.csv")["symbol"].tolist() == ["AAA"]
    assert list((directory / "charts").iterdir()) == [directory / "charts" / "AAA.svg"]
    report = (directory / "batch.md").read_text(encoding="utf-8")
    assert any(line.startswith("- Skipped BBB:") and reason in line for line in report.splitlines())


def test_batch_missing_dataset_is_a_cli_error(batch_inputs):
    config, data_path = batch_inputs
    data_path.unlink()
    result = CliRunner().invoke(app, ["batch", "--config", str(config)])
    assert result.exit_code == 2
    assert "Error: Market data file does not exist:" in result.output
