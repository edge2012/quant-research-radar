"""Exercise the forecast CLI, SVG output, and close-price comparisons."""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from radar.forecast import path_metrics
from radar.forecast_chart import render_svg
from radar.serving.cli import app

ROOT = Path(__file__).resolve().parents[1]


def test_mock_forecast_cli_and_replay(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setenv("RADAR_PROJECT_ROOT", str(ROOT))
    monkeypatch.setenv("RADAR_RESULTS_DIR", str(tmp_path / "results"))
    dates = pd.to_datetime(["2026-09-01", "2026-09-02", "2026-09-04", "2026-09-07"])
    bars = pd.DataFrame({"timestamp": dates, "symbol": "600519.SH"})
    for column in ("open", "high", "low", "close"):
        bars[column] = [99.0, 100.0, 102.0, float("nan")]
    bars.to_parquet(tmp_path / "bars.parquet")
    config = tmp_path / "forecast.yaml"
    config.write_text(
        "model: mock\nversion: small\nsymbol: 600519.SH\nas_of: 2026-09-02\n"
        "lookback: 2\nhorizon: 3\nhistory: 1\n"
        f"dataset_path: {tmp_path / 'bars.parquet'}\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    result = runner.invoke(app, ["forecast", "--config", str(config)])
    assert result.exit_code == 0, result.output
    directory = tmp_path / "results" / result.stdout.strip()
    manifest = directory / "run.json"
    record = json.loads(manifest.read_text())
    assert record["operation"] == "forecast"
    assert record["config"]["version"] == "v1"
    assert (directory / "reproduce.sh").stat().st_mode & 0o111
    report = (directory / "forecast.md").read_text()
    assert "Actual closes available for **1 of 3** steps" in report
    assert "| 1 | 2026-09-04 |" in report
    assert report.split("| 3 | 2026-09-08 |")[1].splitlines()[0].endswith("100.00 | — |")
    assert report.split("| Endpoint cumulative return |")[1].splitlines()[0].endswith("0.00% | — |")

    replay = runner.invoke(app, ["reproduce", str(manifest)])
    assert replay.exit_code == 0, replay.output
    replay_directory = directory.parent / replay.stdout.strip()
    for filename in ("forecast.md", "forecast.svg"):
        assert (replay_directory / filename).read_bytes() == (directory / filename).read_bytes()


def test_forecast_svg_is_parseable_with_missing_actual_and_constant_prices():
    as_of = pd.Timestamp("2026-09-01")
    history = pd.Series([100.0], index=[as_of])
    future = pd.DataFrame(
        {"Model forecast": [100.0, 100.0], "Random walk (flat)": [100.0, 100.0], "Actual": [np.nan, 100.0]},
        index=pd.to_datetime(["2026-09-02", "2026-09-03"]),
    )
    svg = ET.fromstring(render_svg("Stock & Co", as_of, history, future))
    assert int(svg.attrib["width"]) >= 720
    assert svg.attrib["viewBox"] == "0 0 900 460"
    ns = {"svg": "http://www.w3.org/2000/svg"}
    assert svg.findtext("svg:title", namespaces=ns) == "Stock & Co close-price forecast"
    subtitled = ET.fromstring(
        render_svg("Stock & Co", as_of, history, future, subtitle="kronos@small · 50 samples")
    )
    rendered = ET.tostring(subtitled, encoding="unicode")
    assert "kronos@small · 50 samples" in rendered
    assert svg.find('.//svg:line[@stroke-dasharray="5 5"]', ns) is not None
    paths = {path.attrib["stroke"]: path.attrib for path in svg.findall(".//svg:path", ns)}
    assert paths["#2563eb"]["stroke-dasharray"] == "8 5"
    assert paths["#d97706"]["stroke-dasharray"] == "1 5"
    assert paths["#111827"]["d"].count("M ") == 2


def test_forecast_metrics_against_hand_calculation():
    actual = np.array([90.0, 88.0, 92.0, 92.0])
    prices = np.array([88.0, 89.0, 95.0, 95.0])
    # Errors are 2, 1, 3, and 3. Among the three non-flat calls, the first and third match.
    result = path_metrics(80.0, prices, actual)
    assert result.mae == pytest.approx(2.25)
    assert result.mape == pytest.approx(2.8125)
    assert result.direction_hit_rate == pytest.approx(200 / 3)
    assert result.endpoint_return == pytest.approx(18.75)
    assert result.endpoint_error == pytest.approx(3.75)
    assert result.max_error_index == 2

    incomplete = path_metrics(80.0, prices, np.array([90.0, np.nan, 92.0, np.nan]))
    assert incomplete.direction_hit_rate == 100.0
    assert incomplete.mae == pytest.approx(2.5)
    assert np.isnan(incomplete.endpoint_error)
