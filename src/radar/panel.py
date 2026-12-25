"""Pair-level forecast comparisons. Only scalar scores leave the batch."""
import numpy as np
import pandas as pd

from radar.data import OHLC

COLUMNS = [
    "endpoint_abs_pp", "endpoint_flat_abs_pp", "endpoint_drift_pct", "endpoint_drift_abs_pp",
    "endpoint_sign_hit", "endpoint_beats_flat", "endpoint_beats_drift",
    "path_rank", "path_drift_rank", "rv_model_pct", "rv_actual_pct", "rv_trailing_pct",
    "rv_abs_pp", "rv_trailing_abs_pp",
]


def _rank(prediction: pd.DataFrame, actual_ranks: pd.DataFrame) -> float:
    ranks = prediction[OHLC].rank()
    if ranks.nunique().min() < 2 or actual_ranks.nunique().min() < 2:
        return np.nan
    return float(ranks.corrwith(actual_ranks).mean(skipna=False))


def pair_scores(history: pd.Series, prediction: pd.DataFrame, actual: pd.DataFrame) -> dict:
    """Use 21 closes through the signal for 20 trailing log returns."""
    if len(history) < 21 or not prediction.index.equals(actual.index):
        raise ValueError("Panel requires 21 closes and aligned forecast sessions")
    for values in (history.tail(21), prediction[OHLC], actual[OHLC]):
        if not np.isfinite(values.to_numpy()).all() or (values.to_numpy() <= 0).any():
            raise ValueError("Panel requires complete positive prices")
    anchor = history.iat[-1]
    horizon = len(actual)
    mu = np.log(anchor / history.iat[-21]) / 20
    drift = anchor * np.exp(mu * np.arange(1, horizon + 1))
    drift_path = pd.DataFrame({key: drift for key in OHLC}, index=actual.index)
    ranks = actual[OHLC].rank()
    model = 100 * (float(prediction.close.iat[-1]) / anchor - 1)
    observed = 100 * (actual.close.iat[-1] / anchor - 1)
    baseline = 100 * (drift[-1] / anchor - 1)
    error = abs(model - observed)
    drift_error = abs(baseline - observed)

    def rv(prices):
        return 100 * np.linalg.norm(np.diff(np.log(np.asarray(prices, dtype=float))))

    forecast = rv(np.r_[anchor, prediction.close])
    realised = rv(np.r_[anchor, actual.close])
    trailing = rv(history.tail(21)) * np.sqrt(horizon / 20)
    return dict(zip(COLUMNS, [
        error, abs(observed), baseline, drift_error, int(np.sign(model) == np.sign(observed)),
        int(error < abs(observed)), int(error < drift_error),
        _rank(prediction, ranks), _rank(drift_path, ranks), forecast, realised, trailing,
        abs(forecast - realised), abs(trailing - realised),
    ], strict=True))


def panel_report(scores: pd.DataFrame) -> str:
    """Summarise one market or the concatenated batch CSVs, weighting each pair equally."""
    def fmt(x):
        return "—" if pd.isna(x) else f"{x:.5f}"

    def corr(a, b):
        return fmt(a.corr(b)) if min(a.nunique(), b.nunique()) > 1 else "—"

    def comparison(gain):
        gain = gain.dropna()
        months = s.loc[gain.index, "date"].astype(str).str[:7]
        totals = (gain - gain.mean()).groupby(months).sum()
        n = len(totals)
        se = np.linalg.norm(totals) * np.sqrt(n / (n - 1)) / len(gain) if n > 1 else np.nan
        m = gain.mean()
        return (f"Paired n={len(gain)}, mean gain {fmt(m)}, positive share {fmt((gain > 0).mean())}, "
                f"monthly cluster SE {fmt(se)}, t {fmt(m / se if se > 0 else np.nan)}, "
                f"interval [{fmt(m - 2*se)}, {fmt(m + 2*se)}].")

    s = scores.reset_index(drop=True)
    path = s.dropna(subset=["path_rank", "path_drift_rank"])
    return "\n".join([
        "", f"## Endpoint accuracy ({len(s)} pairs)", "",
        f"Pearson r {corr(s.endpoint_model_pct, s.endpoint_actual_pct)}, "
        f"sign agreement {fmt(s.endpoint_sign_hit.mean())}, "
        f"MAE (pp) model {fmt(s.endpoint_abs_pp.mean())}, flat {fmt(s.endpoint_flat_abs_pp.mean())}, "
        f"drift {fmt(s.endpoint_drift_abs_pp.mean())}.", "",
        "Against flat. " + comparison(s.endpoint_flat_abs_pp - s.endpoint_abs_pp), "",
        "Against drift. " + comparison(s.endpoint_drift_abs_pp - s.endpoint_abs_pp), "",
        "## Path accuracy", "",
        f"Mean within-pair OHLC Spearman over {s.path_rank.count()} model paths {fmt(s.path_rank.mean())}. "
        f"Matched model {fmt(path.path_rank.mean())}, drift {fmt(path.path_drift_rank.mean())}.", "",
        comparison(path.path_rank - path.path_drift_rank), "",
        "## Volatility accuracy", "",
        f"Pearson r {corr(s.rv_model_pct, s.rv_actual_pct)}, MAE (pp) model {fmt(s.rv_abs_pp.mean())}, "
        f"trailing {fmt(s.rv_trailing_abs_pp.mean())}.", "",
        comparison(s.rv_trailing_abs_pp - s.rv_abs_pp), "",
    ])
