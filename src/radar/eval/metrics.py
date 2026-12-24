"""Net asset value, turnover, and cross-sectional correlation metrics."""

import numpy as np
import pandas as pd


def correlations(
    values: pd.DataFrame,
    *,
    rank: bool = False,
    dates: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """Compute correlations from valid pairs in each period and mark constant or empty cross-sections as missing."""
    values = values[["timestamp", "score", "label"]].replace([np.inf, -np.inf], np.nan)

    def cross_section(group: pd.DataFrame) -> float:
        """Correlate valid prediction and realized return pairs for the current period."""
        pairs = group[["score", "label"]].dropna()
        if len(pairs) < 2 or pairs.nunique().min() < 2:
            return float("nan")
        if rank:
            pairs = pairs.rank(method="average")
        return float(pairs["score"].corr(pairs["label"]))

    result = pd.Series(
        {date: cross_section(group) for date, group in values.groupby("timestamp")},
        dtype=float,
    )
    return result.reindex(dates) if dates is not None else result


def ic(values: pd.DataFrame) -> float:
    """Return the equally weighted mean of period-by-period cross-sectional Pearson correlations."""
    return float(correlations(values).mean())


def rank_ic(values: pd.DataFrame) -> float:
    """Average tied ranks and return the equally weighted mean of period-by-period Pearson correlations."""
    return float(correlations(values, rank=True).mean())


def sharpe(returns: pd.Series) -> float:
    """Compute annualized net Sharpe from daily net returns, sample standard deviation, and a zero risk-free rate."""
    sigma = returns.std(ddof=1)
    return float(np.sqrt(252) * returns.mean() / sigma) if sigma > 0 else float("nan")


def max_drawdown(nav: pd.Series) -> float:
    """Compute maximum drawdown from the running peak in net asset value."""
    return float((1 - nav / nav.cummax()).max())


def turnover(amounts: pd.Series, opening_nav: pd.Series) -> float:
    """Compute average daily one-way turnover, including days with no trades."""
    return float((amounts / (2 * opening_nav.where(opening_nav > 0))).mean())
