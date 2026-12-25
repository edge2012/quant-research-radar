"""Hand checks for the three distinct panel targets."""
import numpy as np
import pandas as pd
import pytest

from radar.data import OHLC
from radar.panel import pair_scores, panel_report


def bars(logs):
    return pd.DataFrame({key: np.exp(logs) for key in OHLC})


@pytest.mark.parametrize("factor,rank", [(-1, -1), (0.3, 1)])
def test_shape_and_scale(factor, rank):
    logs = np.array([1, 3, 2, 4, 6, 5, 7, 9, 8, 10]) / 100
    history = pd.Series(np.exp(np.arange(-20, 1) / 100))
    row = pair_scores(history, bars(factor * logs), bars(logs))
    assert row["path_rank"] == pytest.approx(rank)
    assert row["path_drift_rank"] == pytest.approx(1 - 36 / 990)
    assert row["rv_actual_pct"] == pytest.approx(np.sqrt(28))
    assert row["rv_model_pct"] == pytest.approx(abs(factor) * np.sqrt(28))
    assert row["rv_trailing_pct"] == pytest.approx(np.sqrt(10))
    assert row["rv_abs_pp"] == pytest.approx((1 - abs(factor)) * np.sqrt(28))
    assert row["endpoint_drift_pct"] == pytest.approx(100 * np.expm1(.1))
    assert row["endpoint_abs_pp"] == pytest.approx(100 * abs(np.exp(.1 * factor) - np.exp(.1)))
    assert row["endpoint_sign_hit"] == row["endpoint_beats_flat"] == int(factor > 0)
    assert row["endpoint_beats_drift"] == 0


def test_channels_ties_missing_and_constant():
    history = pd.Series(np.ones(21))
    actual = bars([1, 2, 3])
    pred = actual.copy()
    pred["open"] = [3, 2, 1]
    pred["low"] = [1, 1, 2]
    row = pair_scores(history, pred, actual)
    assert row["path_rank"] == pytest.approx((1 + np.sqrt(3)/2) / 4)
    assert np.isnan(row["path_drift_rank"])
    pred["high"] = 1
    assert np.isnan(pair_scores(history, pred, actual)["path_rank"])
    actual.loc[1, "open"] = np.nan
    with pytest.raises(ValueError, match="complete"):
        pair_scores(history, pred, actual)


def test_pair_report():
    rows = []
    for i in (1, 2):
        row = pair_scores(pd.Series(np.ones(21)), bars([i, 2*i]), bars([i, 2*i]))
        rows.append(dict(row, date=f"2025-0{i}-01", endpoint_model_pct=i, endpoint_actual_pct=i))
    report = panel_report(pd.DataFrame(rows))
    assert report.count("Pearson r 1.00000") == 2
    assert "Paired n=0" in report
    assert "sign agreement 1.00000" in report


def test_monthly_clusters_and_strict_wins():
    rows = []
    # Flat errors of 1, 1 and 4 pp, exact forecasts. Monthly residual sums are -2 and +2.
    for day, price in [("2025-01-01", 101), ("2025-01-11", 101), ("2025-02-01", 104)]:
        actual = pd.DataFrame({key: [100, price] for key in OHLC})
        row = pair_scores(pd.Series([100.] * 21), actual, actual)
        rows.append(dict(row, date=day, endpoint_model_pct=price-100, endpoint_actual_pct=price-100))
    report = panel_report(pd.DataFrame(rows))
    assert "mean gain 2.00000, positive share 1.00000, monthly cluster SE 1.33333, t 1.50000" in report
    flat = actual * 0 + 100
    tied = pair_scores(pd.Series([100.] * 21), flat, actual)
    assert tied["endpoint_beats_flat"] == tied["endpoint_beats_drift"] == tied["endpoint_sign_hit"] == 0


def test_adapter_keeps_weekends_and_four_channels(monkeypatch):
    from types import SimpleNamespace
    from radar.adapters.kronos import KronosAdapter

    history = bars([1, 2])
    history.index = pd.date_range("2025-01-02", periods=2)
    weekend = pd.date_range("2025-01-04", periods=2)
    expected = pd.DataFrame({key: [i+1, i+2] for i, key in enumerate(OHLC)}, index=weekend)

    def predict(**kwargs):
        assert kwargs["y_timestamp"].equals(weekend.to_series())
        return expected

    adapter = KronosAdapter(horizon=2)
    monkeypatch.setattr(adapter, "_predictor", SimpleNamespace(predict=predict), raising=False)
    monkeypatch.setattr(adapter, "_seed_sampling", lambda seed: None, raising=False)
    pd.testing.assert_frame_equal(adapter.predict_ohlc(history, weekend), expected)
