"""Verify core metrics against hand-calculated values."""

import math

import pandas as pd
import pytest

from radar.eval.metrics import correlations, ic, max_drawdown, rank_ic, sharpe, turnover


def test_cross_section_correlation_with_ties_and_constant_period():
    data = pd.DataFrame({
        "timestamp": [1, 1, 1, 2, 2, 2, 3, 3],
        "score": [1, 2, 3, 1, 1, 3, 2, 2],
        "label": [2, 4, 6, 3, 2, 1, 0, 1],
    })
    expected = (1 - math.sqrt(3) / 2) / 2
    assert ic(data) == pytest.approx(expected)
    assert rank_ic(data) == pytest.approx(expected)
    assert correlations(data).isna().sum() == 1


def test_sharpe_sample_standard_deviation():
    returns = pd.Series([0.0, 0.02, 0.04])
    assert sharpe(returns) == pytest.approx(math.sqrt(252))
    assert math.isnan(sharpe(pd.Series([0.02, 0.02])))


def test_drawdown_and_turnover_include_flat_days():
    assert max_drawdown(pd.Series([100, 110, 88, 100])) == pytest.approx(0.2)
    assert turnover(pd.Series([0, 40, 0, 20]), pd.Series([100, 100, 100, 100])) == pytest.approx(0.075)
