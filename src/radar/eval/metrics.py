"""净值、换手与横截面相关性指标。"""

import numpy as np
import pandas as pd


def correlations(
    values: pd.DataFrame,
    *,
    rank: bool = False,
    dates: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """逐期计算配对有效样本的相关性，保留常数和空截面为缺失值。"""
    values = values[["timestamp", "score", "label"]].replace([np.inf, -np.inf], np.nan)

    def cross_section(group: pd.DataFrame) -> float:
        """仅对当期有效的预测与实际收益配对求相关。"""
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
    """取逐期横截面 Pearson 相关的等权均值。"""
    return float(correlations(values).mean())


def rank_ic(values: pd.DataFrame) -> float:
    """平均并列秩后取逐期 Pearson 相关的等权均值。"""
    return float(correlations(values, rank=True).mean())


def sharpe(returns: pd.Series) -> float:
    """用扣费日收益、样本标准差和零无风险利率计算年化 Sharpe。"""
    sigma = returns.std(ddof=1)
    return float(np.sqrt(252) * returns.mean() / sigma) if sigma > 0 else float("nan")


def max_drawdown(nav: pd.Series) -> float:
    """计算净值距当日及此前最高值的最大跌幅。"""
    return float((1 - nav / nav.cummax()).max())


def turnover(amounts: pd.Series, opening_nav: pd.Series) -> float:
    """计算含无成交日的平均日单边换手。"""
    return float((amounts / (2 * opening_nav.where(opening_nav > 0))).mean())
