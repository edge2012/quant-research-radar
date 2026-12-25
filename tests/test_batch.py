"""Exercise universe scoring, report artifacts, and CLI error handling."""

import csv
import hashlib
import json
import sys
from datetime import date
from math import atanh, erf, sqrt
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from radar import batch
from radar.catalog import Catalog
from radar.config import BatchConfig, read_config
from radar.data import synthetic_data
from radar.serving.cli import app

ROOT = Path(__file__).resolve().parents[1]


def test_no_causal_drift_phrase_in_source_or_docs():
    phrase = b"explains" + b" it"
    matches = [
        path.relative_to(ROOT)
        for directory in ("src", "docs")
        for path in (ROOT / directory).rglob("*")
        if path.is_file() and path.suffix != ".pyc" and phrase in path.read_bytes()
    ]
    assert not matches, f"Causal wording found in {matches}"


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
        "date", "symbol", "name", "type", "mae", "flat_mae", "delta_mae_pct", "direction_hit_rate",
        "endpoint_model_pct", "endpoint_actual_pct", "endpoint_error_pp", "verdict", "beats_constant",
        "drift_mae", "delta_mae_vs_drift_pct", "beats_drift", "drift_ic_endpoint_pct",
    ]
    assert scores["date"].tolist() == ["2026-09-01"] * 2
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
    assert verdict[2].startswith("- Versus drift: rank IC ")
    assert verdict[3] == (
        f"- Against baselines: {wins}/{count} symbols beat the flat baseline; "
        f"{constant_wins}/{count} beat a constant drift at the same median."
    )
    assert f"| all | {count} | {wins} ({win_rate:.0%}) |" in report
    assert "| blue_chip | 1 |" in report
    assert "| tech | 1 |" in report

    manifest = directory / "run.json"
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assert record["operation"] == "batch"
    assert record["config"]["min_ic"] == 0.02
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


def _set_sweep_dates(config: Path, dates: list[str]) -> None:
    config.write_text(
        config.read_text(encoding="utf-8").replace("as_of: 2026-09-01", f"as_of_list: [{', '.join(dates)}]"),
        encoding="utf-8",
    )


def _table_rows(report: str, heading: str) -> list[list[str]]:
    table = report.split(f"## {heading}\n\n")[1].split("\n\n")[0]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table.splitlines()[2:]]


@pytest.mark.parametrize(
    ("dates", "markdown_hash", "csv_hash"),
    [
        (
            None,
            "b3224e66d3ef7b4fbdfa03f22a7e47b2a00e850c6bb73653833e0b2aee5dd27b",
            "b36a171e370b7a07aa95d3d8b8244e2f0b0ae14c773d64ca9a551e330a06fd14",
        ),
        (
            ["2026-09-01", "2026-08-03"],
            "72f568dd793c56b1b85719e6a6ce59d01fb187e787c4285d02818051be009aaf",
            "c2a59108dd325047251bdc138b8583d34321ea91c9b4bd6aa73f02d66047ac90",
        ),
    ],
)
def test_batch_endpoint_matches_baseline(batch_inputs, dates, markdown_hash, csv_hash):
    # The sweep Markdown hash includes the descriptive drift verdict.
    config, _ = batch_inputs
    if dates is not None:
        _set_sweep_dates(config, dates)
    with config.open("a", encoding="utf-8") as stream:
        stream.write("signal: endpoint\n")

    directory = _run(config)

    assert hashlib.sha256((directory / "batch.md").read_bytes()).hexdigest() == markdown_hash
    assert hashlib.sha256((directory / "batch.csv").read_bytes()).hexdigest() == csv_hash


@pytest.mark.parametrize("sweep", [False, True])
def test_batch_mean_signal(batch_inputs, sweep):
    config, data_path = batch_inputs
    dates = ["2026-09-01", "2026-07-01"] if sweep else ["2026-09-01"]
    if sweep:
        _set_sweep_dates(config, dates)
    with config.open("a", encoding="utf-8") as stream:
        stream.write("signal: mean\nhorizon: 3\n")

    model_paths = {
        "AAA": [34, 36, 38],
        "BBB": [32, 33, 40],
        "CCC": [30, 31, 32],
        "DDD": [33, 35, 36],
        "EEE": [37, 38, 39],
    }
    actual_paths = [
        [33, 34, 35], [33, 34, 40], [31, 32, 33], [34, 35, 36], [41, np.nan, 32],
    ]
    first_closes = [32, 28, 35, 30, 33]
    data = synthetic_data(list(model_paths), seed=42, start="2026-01-01")
    for day in dates:
        for symbol, first, actual in zip(model_paths, first_closes, actual_paths):
            member = data["symbol"].eq(symbol)
            history = data.loc[member & data["timestamp"].le(day)].tail(20)
            data.loc[history.index[[0, -1]], "close"] = [first, 32]
            future = data.loc[member & data["timestamp"].gt(day)].head(3)
            data.loc[future.index, "close"] = actual
    data.to_parquet(data_path)
    config.with_name("universe.yaml").write_text(
        "market: test\nsymbols:\n"
        + "".join(f"  - {{symbol: {symbol}, name: {symbol}, type: test}}\n" for symbol in model_paths),
        encoding="utf-8",
    )

    class FixedPathAdapter:
        def predict(self, context):
            return pd.Series(model_paths[context["symbol"].iat[-1]])

    with patch.object(Catalog, "adapter", return_value=FixedPathAdapter()):
        directory = _run(config)

    scores = pd.read_csv(directory / "batch.csv")
    report = (directory / "batch.md").read_text(encoding="utf-8")
    with (directory / "batch.csv").open(encoding="utf-8", newline="") as stream:
        incomplete_rows = [row for row in csv.DictReader(stream) if row["symbol"] == "EEE"]
    assert len(incomplete_rows) == len(dates)
    assert all(row["signal_actual_pct"] == row["signal_error_pp"] == "" for row in incomplete_rows)
    assert scores.columns[8:16].tolist() == [
        "signal_model_pct", "signal_actual_pct", "signal_error_pp",
        "endpoint_model_pct", "endpoint_actual_pct", "endpoint_error_pp", "drift_endpoint_pct", "drift_signal_pct",
    ]

    def expected_row(label, daily, prediction, actual, model, drift):
        paired = daily.dropna(subset=[model, actual, drift])
        ic = paired[prediction].rank().corr(paired[actual].rank())
        if abs(ic) >= 1:
            p = 0.0
        else:
            p = 1 - erf(abs(atanh(ic)) * sqrt((len(paired) - 3) / 2))
        predicted_median = daily[prediction].median()
        actual_median = daily[actual].median()
        bias = predicted_median - actual_median
        return [
            label, f"{ic:+.2f}", f"{p:.2f}",
            f"{predicted_median:+.1f}%", f"{actual_median:+.1f}%", f"{bias:+.1f} pp",
        ]

    for day in dates:
        daily = scores.loc[scores["date"].eq(day)].set_index("symbol")
        rising = daily.loc["AAA"]
        assert rising["signal_model_pct"] == 12.5
        assert rising["endpoint_model_pct"] == 18.75
        assert rising["signal_actual_pct"] == 6.25
        assert rising["signal_error_pp"] == 6.25
        incomplete = daily.loc["EEE"]
        assert incomplete["endpoint_actual_pct"] == 0
        assert incomplete[["signal_actual_pct", "signal_error_pp"]].isna().all()
        assert pd.notna(incomplete["mae"])

        daily_drift = (32 / 28) ** (1 / 19) - 1
        prices = 32 * (1 + daily_drift) ** np.arange(1, 4)
        assert daily.loc["BBB", "drift_signal_pct"] == pytest.approx(100 * (prices.mean() / 32 - 1))
        assert daily.loc["BBB", "drift_endpoint_pct"] == pytest.approx(100 * (prices[-1] / 32 - 1))
        for prefix, label, drift in (
            ("signal", "mean (path)", "drift_signal_pct"), ("endpoint", "endpoint", "drift_endpoint_pct"),
        ):
            model, actual = f"{prefix}_model_pct", f"{prefix}_actual_pct"
            model_row = expected_row(label, daily, model, actual, model, drift)
            drift_row = expected_row(label, daily, drift, actual, model, drift)
            if not sweep:
                assert model_row in _table_rows(report, "Cross-section")
                assert drift_row in _table_rows(report, "Trailing drift cross-section")
                if prefix == "signal":
                    assert f"rank IC {model_row[1]} (n=4, p={model_row[2]})" in report
            elif prefix == "signal":
                row = next(row for row in _table_rows(report, "Per date") if row[0] == day)
                assert row[1] == "5"
                assert row[2:7] == model_row[1:]
                assert row[9] == drift_row[1]


def test_batch_sweep_reports(batch_inputs):
    config, _ = batch_inputs
    dates = ["2026-09-01", "2026-08-03"]
    _set_sweep_dates(config, dates)

    with (
        patch.object(batch, "read_data", wraps=batch.read_data) as read,
        patch.object(Catalog, "adapter", autospec=True, side_effect=Catalog.adapter) as load,
    ):
        directory = _run(config)
        read.assert_called_once()
        load.assert_called_once()

    scores = pd.read_csv(directory / "batch.csv")
    assert scores.columns[0] == "date"
    assert list(zip(scores["date"], scores["symbol"])) == [(day, symbol) for day in dates for symbol in ("AAA", "BBB")]
    report = (directory / "batch.md").read_text(encoding="utf-8")
    per_date = _table_rows(report, "Per date")
    assert [row[:2] for row in per_date] == [[day, "2"] for day in dates]
    positive = 0
    for row in per_date:
        ranked = scores.loc[scores["date"] == row[0], [
            "endpoint_model_pct", "endpoint_actual_pct", "drift_ic_endpoint_pct",
        ]].dropna().rank()
        ic = ranked["endpoint_model_pct"].corr(ranked["endpoint_actual_pct"])
        assert float(row[2]) == pytest.approx(ic)
        drift_ic = ranked["drift_ic_endpoint_pct"].corr(ranked["endpoint_actual_pct"])
        assert row[9] == f"{drift_ic:+.2f}"
        positive += int(ic > 0)
    assert _table_rows(report, "Pooled")[0][3] == f"{positive}/{len(dates)}"
    assert "| all | 4 |" in report
    assert "| blue_chip | 2 |" in report
    assert "| tech | 2 |" in report
    assert "Only 2 dates produced a rank IC." in report
    assert "is what this sample can and cannot establish." not in report
    assert {chart.relative_to(directory).as_posix() for chart in directory.rglob("*.svg")} == {
        f"charts/{day}/{symbol}.svg" for day in dates for symbol in ("AAA", "BBB")
    }


@pytest.mark.parametrize("ordering", ["positive", "negative", "mixed", "constant", "drift"])
def test_batch_sweep_fixed_paths(batch_inputs, ordering):
    config, data_path = batch_inputs
    dates = ["2026-02-02", "2026-03-02", "2026-04-01", "2026-05-04", "2026-06-01", "2026-07-01"]
    _set_sweep_dates(config, dates)
    symbols = ["AAA", "BBB"]
    returns = {"AAA": -0.125, "BBB": 0.125}
    steps = np.arange(1, 11)
    trailing = 15
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f"trailing: {trailing}\nhistory: 0\n")
    data = synthetic_data(symbols, seed=42, start="2025-01-01")
    for day in dates:
        for symbol in symbols:
            member = data["symbol"].eq(symbol)
            history = data.loc[member & data["timestamp"].le(day)].tail(trailing)
            data.loc[history.index[[0, -1]], "close"] = [32.0 * (1 + returns[symbol]), 32.0]
            future = data.loc[member & data["timestamp"].gt(day)].head(len(steps))
            data.loc[future.index, "close"] = 32.0 * (1 + returns[symbol]) ** (steps / len(steps))
    data.to_parquet(data_path)

    class FixedPathAdapter:
        def predict(self, context):
            symbol = context["symbol"].iat[-1]
            anchor = context["close"].iat[-1]
            if ordering == "drift":
                closes = context["close"].tail(trailing)
                daily_drift = (anchor / closes.iat[0]) ** (1 / (trailing - 1)) - 1
                return pd.Series(anchor * (1 + daily_drift) ** steps)
            predicted_return = returns[symbol]
            if ordering == "constant":
                predicted_return = 0
            if ordering == "negative" or (ordering == "mixed" and context.index[-1] == pd.Timestamp(dates[-1])):
                predicted_return = -predicted_return
            return pd.Series(anchor * (1 + predicted_return) ** (steps / len(steps)))

    with patch.object(Catalog, "adapter", return_value=FixedPathAdapter()):
        directory = _run(config)

    report = (directory / "batch.md").read_text(encoding="utf-8")
    per_date = _table_rows(report, "Per date")
    pooled = _table_rows(report, "Pooled")[0]
    drift_verdict = next(line for line in report.splitlines() if line.startswith("- Versus drift: "))
    assert all(row[9] == "-1.00" for row in per_date)
    assert _table_rows(report, "Pooled")[1] == ["Trailing drift (15d)", "-1.00", "0.00", "0/6", "0.031"]
    if ordering == "constant":
        assert all(row[2:4] == ["—", "—"] for row in per_date)
        assert pooled == ["Model", "—", "—", "—", "—"]
        assert "| Model IC vs drift IC | 0 | — | — |" in report
        assert drift_verdict == "- Versus drift: no dates have rank ICs for both the model and a 15-day trailing drift."
        assert "The sweep produced no usable ordering." in report
        assert "Only 0 dates produced a rank IC." in report
        assert "- Materiality: mean IC — against a 0.02 threshold; 0 of 0 dates exceed it." in report
        for day in dates:
            assert f"{day}: rank IC is undefined" in report
    elif ordering == "positive":
        assert all(row[2] == "+1.00" for row in per_date)
        assert pooled == ["Model", "+1.00", "0.00", "6/6", "0.031"]
        assert "the ordering holds across dates at this sample size." in report
        assert "| Model IC vs drift IC | 6 | 6/6 | 0.031 |" in report
        assert drift_verdict == (
            "- Versus drift: the model's ordering exceeded a 15-day trailing drift on 6/6 dates (sign test p=0.031)."
        )
        assert all(row[10] == "2 (100%)" for row in per_date)
    elif ordering in {"negative", "drift"}:
        assert pooled == ["Model", "-1.00", "0.00", "0/6", "0.031"]
        assert "the ordering is inverted across dates." in report
        assert "| Model IC vs drift IC | 6 | 0/6 | 0.031 |" in report
        assert drift_verdict == (
            "- Versus drift: the model's ordering exceeded a 15-day trailing drift on 0/6 dates (sign test p=0.031)."
        )
        if ordering == "drift":
            scores = pd.read_csv(directory / "batch.csv", dtype={"beats_drift": str})
            assert scores["delta_mae_vs_drift_pct"].eq(0).all()
            assert scores["beats_drift"].dropna().eq("false").all()
            assert scores["drift_mae"].equals(scores["mae"])
    else:
        assert pooled == ["Model", "+0.67", "0.82", "5/6", "0.219"]
        assert "the sign test does not separate it from chance" in report
        assert "A |IC| of 0.67 on 2 symbols and 6 dates is what this sample can and cannot establish." in report
        assert "| Model IC vs drift IC | 6 | 5/6 | 0.219 |" in report
        assert drift_verdict == (
            "- Versus drift: the model's ordering exceeded a 15-day trailing drift on 5/6 dates (sign test p=0.219)."
        )


@pytest.mark.parametrize(
    ("daily_ics", "threshold", "expected_mean", "expected_positive", "reading"),
    [
        ([0.4] * 12 + [-0.2] * 26 + [0.0] * 2, None, -0.01, 12, "within the 0.02 materiality threshold"),
        ([0.4] * 12 + [-0.2] * 22 + [-0.4] * 6, 0.06, -0.05, 12, "within the 0.06 materiality threshold"),
        ([0.4] * 12 + [-0.2] * 22 + [-0.4] * 6, 0, -0.05, 12, "the ordering is inverted across dates."),
        ([0.5] * 6, None, 0.5, 6, "the ordering holds across dates at this sample size."),
    ],
)
def test_batch_sweep_materiality(batch_inputs, daily_ics, threshold, expected_mean, expected_positive, reading):
    config, data_path = batch_inputs
    symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    dates = pd.bdate_range("2023-09-01", periods=len(daily_ics), freq="20B")
    _set_sweep_dates(config, dates.strftime("%Y-%m-%d").tolist())
    with config.open("a", encoding="utf-8") as stream:
        stream.write("horizon: 2\nlookback: 20\nhistory: 0\n")
        if threshold is not None:
            stream.write(f"min_ic: {threshold}\n")
    min_ic = BatchConfig.model_validate(read_config(config)).min_ic
    config.with_name("universe.yaml").write_text(
        "market: test\nsymbols:\n"
        + "".join(f"  - {{symbol: {symbol}, name: {symbol}, type: test}}\n" for symbol in symbols),
        encoding="utf-8",
    )
    data = synthetic_data(symbols, seed=42, start="2023-08-01")
    for rank, symbol in enumerate(symbols):
        member = data["symbol"].eq(symbol)
        for day in dates:
            data.loc[member & data["timestamp"].eq(day), "close"] = 32.0
            future = data.loc[member & data["timestamp"].gt(day)].head(2)
            data.loc[future.index, "close"] = 32.0 + rank
    data.to_parquet(data_path)

    # Each permutation has the specified Spearman IC against the observed ranks 0 to 4.
    predicted_ranks = {
        -0.4: (1, 4, 3, 2, 0),
        -0.2: (1, 4, 3, 0, 2),
        0.0: (0, 4, 3, 2, 1),
        0.4: (0, 2, 3, 4, 1),
        0.5: (0, 2, 4, 1, 3),
    }
    ranks_by_date = {day: predicted_ranks[ic] for day, ic in zip(dates, daily_ics)}

    class StubAdapter:
        def predict(self, context):
            rank = ranks_by_date[context.index[-1]][symbols.index(context["symbol"].iat[-1])]
            return pd.Series([32.0 + rank] * 2)

    with patch.object(Catalog, "adapter", return_value=StubAdapter()):
        directory = _run(config)

    scores = pd.read_csv(directory / "batch.csv")
    ic_columns = ["endpoint_model_pct", "endpoint_actual_pct", "drift_ic_endpoint_pct"]
    ics = []
    for _, daily_scores in scores.groupby("date"):
        ranks = daily_scores[ic_columns].dropna().rank()
        ics.append(ranks["endpoint_model_pct"].corr(ranks["endpoint_actual_pct"]))
    ics = pd.Series(ics).dropna()
    count = len(ics)
    assert count == len(dates)
    assert ics.mean() == pytest.approx(expected_mean)
    assert ics.gt(0).sum() == expected_positive

    report = (directory / "batch.md").read_text(encoding="utf-8")
    assert float(_table_rows(report, "Pooled")[0][-1]) < 0.05
    ordering, materiality, *_ = report.split("## Verdict\n\n")[1].splitlines()
    assert reading in ordering
    if "materiality threshold" in reading:
        assert f"consistently negative on {expected_positive}/{count} dates (sign test p=0.017)" in ordering
        assert "the ordering is inverted" not in report
    assert ordering.endswith(
        f"A |IC| of {abs(expected_mean):.2f} on {len(symbols)} symbols and {count} dates "
        "is what this sample can and cannot establish."
    )
    assert materiality == (
        f"- Materiality: mean IC {ics.mean():+.2f} against a {min_ic:.2f} threshold; "
        f"{ics.abs().gt(min_ic).sum()} of {count} dates exceed it."
    )


def test_batch_scores_symbol_without_trailing_history(batch_inputs):
    config, data_path = batch_inputs
    day = pd.Timestamp("2026-09-01")
    symbols = ["AAA", "BBB", "CCC"]
    data = synthetic_data(symbols, seed=42, start="2026-07-01")
    recent = data["timestamp"].isin(pd.bdate_range(end=day, periods=5))
    data = data.loc[data["symbol"].ne("CCC") | recent | data["timestamp"].gt(day)].copy()
    steps = np.arange(1, 11)
    for index, symbol in enumerate(symbols):
        member = data["symbol"].eq(symbol)
        history = data.loc[member & data["timestamp"].le(day)].tail(20)
        data.loc[history.index[[0, -1]], "close"] = [32.0 * (1 + index / 8), 32.0]
        future = data.loc[member & data["timestamp"].gt(day)].head(len(steps))
        data.loc[future.index, "close"] = 32.0 + index * steps
    data.to_parquet(data_path)
    with config.open("a", encoding="utf-8") as stream:
        stream.write("lookback: 5\n")
    with config.with_name("universe.yaml").open("a", encoding="utf-8") as stream:
        stream.write("  - {symbol: CCC, name: Gamma, type: tech}\n")

    class FixedPathAdapter:
        def predict(self, context):
            symbol = context["symbol"].iat[-1]
            multiplier = {"AAA": 1, "BBB": 2, "CCC": -1}[symbol]
            return pd.Series(context["close"].iat[-1] + multiplier * steps)

    with patch.object(Catalog, "adapter", return_value=FixedPathAdapter()):
        directory = _run(config)

    scores = pd.read_csv(directory / "batch.csv").set_index("symbol")
    short = scores.loc["CCC"]
    assert short[["mae", "flat_mae"]].notna().all()
    assert short[["drift_mae", "delta_mae_vs_drift_pct", "beats_drift", "drift_ic_endpoint_pct"]].isna().all()
    assert scores.loc["AAA", "drift_mae"] == 0
    assert pd.isna(scores.loc["AAA", "delta_mae_vs_drift_pct"])
    report = (directory / "batch.md").read_text(encoding="utf-8")
    paired = scores[["endpoint_model_pct", "drift_ic_endpoint_pct", "endpoint_actual_pct"]].dropna().rank()
    model_ic = paired["endpoint_model_pct"].corr(paired["endpoint_actual_pct"])
    drift_ic = paired["drift_ic_endpoint_pct"].corr(paired["endpoint_actual_pct"])
    assert model_ic == pytest.approx(1)
    assert drift_ic == pytest.approx(-1)
    assert "- Cross-section: rank IC +1.00 (n=2, p=—)" in report
    assert (
        f"- Versus drift: rank IC {model_ic:+.2f} for the model against {drift_ic:+.2f} for a 20-day trailing drift."
    ) in report


def test_batch_validates_trailing_window():
    with pytest.raises(ValidationError, match="trailing"):
        BatchConfig(universe="universe.yaml", dataset_path="bars.parquet", as_of="2026-09-01", trailing=1)


def test_batch_validates_min_ic():
    with pytest.raises(ValidationError, match="min_ic"):
        BatchConfig(universe="universe.yaml", dataset_path="bars.parquet", as_of="2026-09-01", min_ic=-0.01)


@pytest.mark.parametrize(
    ("dates", "message"),
    [
        ({}, "exactly one"),
        ({"as_of": "2026-09-01", "as_of_list": ["2026-08-03", "2026-09-01"]}, "exactly one"),
        ({"as_of_list": ["2026-09-01"]}, "at least two"),
        ({"as_of_list": [date(2026, 9, 1), "20260901"]}, "must be unique"),
        ({"as_of_list": ["2026-02-30", "2026-09-01"]}, "day is out of range"),
    ],
)
def test_batch_validates_date_modes(dates, message):
    with pytest.raises(ValidationError, match=message):
        BatchConfig(universe="universe.yaml", dataset_path="bars.parquet", **dates)


def test_batch_sweep_warns_about_overlap(batch_inputs, capsys):
    config, _ = batch_inputs
    _set_sweep_dates(config, ["2026-08-27", "2026-09-01"])
    catalog = Catalog()
    run_id = batch.run_batch(BatchConfig.model_validate(read_config(config)), catalog)
    assert (catalog.results / run_id / "batch.md").is_file()
    assert capsys.readouterr().err == (
        "Warning: 2026-08-27 and 2026-09-01 are 5 days apart while horizon=10. Overlapping label windows inflate "
        "agreement between dates. Space the dates at least 20 calendar days apart.\n"
    )


def test_batch_sweep_records_skips_for_dates_without_scores(batch_inputs):
    config, _ = batch_inputs
    dates = ["2026-02-02", "2026-08-03", "2026-10-01"]
    _set_sweep_dates(config, dates)

    directory = _run(config)
    scores = pd.read_csv(directory / "batch.csv")
    assert scores["date"].tolist() == [dates[1]] * 2
    report = (directory / "batch.md").read_text(encoding="utf-8")
    assert [row[:2] for row in _table_rows(report, "Per date")] == [
        ["2026-02-02", "0"], ["2026-08-03", "2"], ["2026-10-01", "0"],
    ]
    assert _table_rows(report, "Pooled")[0][3].endswith("/1")
    assert "- Skipped AAA on 2026-02-02: AAA has fewer than lookback=128 valid bars" in report
    assert "- Skipped AAA on 2026-10-01: Fewer than 2 observed closes" in report


def test_panel_sweep_uses_one_ohlc_call_per_pair(batch_inputs, monkeypatch):
    config, _ = batch_inputs
    config.write_text(config.read_text().replace("as_of: 2026-09-01",
                      "as_of_list: [2026-08-18, 2026-09-01]\npanel_metrics: true"))
    calls = []

    class Fixture:
        def predict_ohlc(self, history, dates):
            calls.append((history.index[-1], dates))
            return pd.DataFrame({key: range(1, 11) for key in batch.OHLC}, index=dates)

    monkeypatch.setattr(Catalog, "adapter", lambda *args, **kwargs: Fixture())
    directory = _run(config)
    scores = pd.read_csv(directory / "batch.csv")
    assert len(scores) == len(calls) == 4
    assert calls[0][1][-1] == calls[2][0]
    assert set(batch.panel.COLUMNS) <= set(scores)
    assert scores["rv_actual_pct"].gt(0).all()
    assert "## Endpoint accuracy (4 pairs)" in (directory / "batch.md").read_text()
    assert not (directory / "charts").exists()


def test_mock_panel_batch(batch_inputs):
    config, _ = batch_inputs
    config.write_text(config.read_text().replace(
        "as_of: 2026-09-01",
        "as_of_list: [2026-07-01, 2026-08-03, 2026-09-01]\nlookback: 90\npanel_metrics: true",
    ))
    first = _run(config)
    second = _run(config)
    for filename in ("batch.csv", "batch.md"):
        assert (first / filename).read_bytes() == (second / filename).read_bytes()
    rows = pd.read_csv(first / "batch.csv")
    assert len(rows) == 6
    assert np.isfinite(rows[batch.panel.COLUMNS]).all().all()
    report = (first / "batch.md").read_text().split("## Endpoint accuracy")[1]
    assert report.startswith(f" ({len(rows)} pairs)")
    assert "## Path accuracy" in report and "## Volatility accuracy" in report
    assert report.count(f"Paired n={len(rows)},") == 4
    assert f"over {len(rows)} model paths" in report
    assert all(token not in report.lower() for token in ("—", "nan", "inf"))
