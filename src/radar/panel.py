"""Pair-level forecast comparisons. Only scalar scores leave the batch."""
import re
from pathlib import Path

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


def _monthly_se(gain: pd.Series, dates: pd.Series) -> float:
    """Cluster jointly across all pairs sharing a signal year-month."""
    months = dates.loc[gain.index].astype(str).str[:7]
    totals = (gain - gain.mean()).groupby(months).sum()
    n = len(totals)
    return np.linalg.norm(totals) * np.sqrt(n / (n - 1)) / len(gain) if n > 1 else np.nan


def panel_report(scores: pd.DataFrame) -> str:
    """Summarise one market or the concatenated batch CSVs, weighting each pair equally."""
    def fmt(x):
        return "—" if pd.isna(x) else f"{x:.5f}"

    def corr(a, b):
        return fmt(a.corr(b)) if min(a.nunique(), b.nunique()) > 1 else "—"

    def comparison(gain):
        gain = gain.dropna()
        se = _monthly_se(gain, s.date)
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


# Registered F (2 SE) for endpoint gain, matched path gain and volatility gain.
_FLOORS = {
    "A shares": (0.55980, 0.08284, 0.14980),
    "Hong Kong": (0.98808, 0.13615, 0.19501),
    "United States": (0.64127, 0.20350, 0.37123),
    "Crypto": (1.16896, 0.16515, 0.48017),
    "Pooled": (0.43625, 0.05907, 0.09723),
}
_MARKETS = {
    "A shares": r"a[-_ ]?shares?|csi300|a",
    "Hong Kong": r"hk|hong[-_ ]?kong",
    "United States": r"us|united[-_ ]?states",
    "Crypto": r"crypto",
}
_DIMENSIONS = [
    ("Endpoint (10-day return)", "no change", "endpoint_abs_pp", "endpoint_flat_abs_pp"),
    ("Path (rank correlation over the 10 steps)", "constant drift", "path_rank", "path_drift_rank"),
    ("Volatility (realised)", "trailing 20-session", "rv_abs_pp", "rv_trailing_abs_pp"),
]


def _read_market(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    metrics = [key for _, _, model, baseline in _DIMENSIONS for key in (model, baseline)]
    missing = {"date", "symbol", *metrics} - set(frame)
    if missing:
        raise ValueError(f"missing columns {', '.join(sorted(missing))}")
    if frame.empty or frame.symbol.str.strip().eq("").any() or frame.date.eq("").any():
        raise ValueError("expected nonempty date and symbol keys")
    frame["date"] = pd.to_datetime(frame.date, format="%Y-%m-%d", errors="raise")
    if frame.date.isna().any() or frame.duplicated(["date", "symbol"]).any():
        raise ValueError("invalid or duplicate date and symbol keys")
    for key in metrics:
        values = pd.to_numeric(frame[key], errors="coerce")
        valid = np.isfinite(values)
        if key.endswith("_rank"):
            valid &= values.abs() <= 1 + 1e-12
            # A flat drift path has no ranks. Keep its endpoint and RV scores.
            if key == "path_drift_rank" and "endpoint_drift_pct" in frame:
                valid |= frame[key].eq("") & pd.to_numeric(frame.endpoint_drift_pct, errors="coerce").eq(0)
        else:
            valid &= values >= 0
        if not valid.all() or values.isna().all():
            raise ValueError(f"invalid or missing {key}")
        frame[key] = values
    return frame[["date", *metrics]]


def _cell(frame: pd.DataFrame, model: str, baseline: str, floor: float) -> str:
    paired = frame.dropna(subset=[baseline])
    rank = model == "path_rank"
    gain = paired[model] - paired[baseline] if rank else paired[baseline] - paired[model]
    mean = gain.mean()
    se = _monthly_se(gain, paired.date)
    verdict = "inside floor"
    if mean >= floor:
        verdict = "clears floor"
    elif mean <= -floor:
        verdict = "worse than baseline"
    stat = "RankIC" if rank else "MAE (pp)"
    uncertainty = f"{se:.5f}" if np.isfinite(se) else "unavailable (one month)"
    return (f"{stat} {paired[model].mean():.5f}, gain {mean:+.5f}, "
            f"monthly cluster SE {uncertainty}, {verdict}")


def scorecard(inputs: list[Path]) -> str:
    """Compare matched pairs using the fixed registration floors in market order."""
    sources = {}
    frames = {}
    for path in inputs:
        matches = [name for name, pattern in _MARKETS.items()
                   if re.search(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", path.stem.lower())]
        if len(matches) != 1:
            raise ValueError(f"{path}: expected one market label (a-share, hk, us, crypto)")
        market = matches[0]
        if market in frames:
            raise ValueError(f"Duplicate {market} inputs {sources[market]} and {path}")
        sources[market] = path
        try:
            frames[market] = _read_market(path)
        except (ValueError, OSError) as exc:
            raise ValueError(f"{path}: {exc}") from exc

    missing = [name for name in _MARKETS if name not in frames]
    if missing:
        raise ValueError(f"Missing market input for {', '.join(missing)}")
    frames["Pooled"] = pd.concat([frames[name] for name in _MARKETS], ignore_index=True)
    lines = [
        "| Dimension | Baseline it must beat | " + " | ".join(_FLOORS) + " |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for i, (title, baseline, model, reference) in enumerate(_DIMENSIONS):
        cells = [_cell(frames[name], model, reference, floors[i]) for name, floors in _FLOORS.items()]
        lines.append("| " + " | ".join([title, baseline, *cells]) + " |")
    lines.extend(["", "Positive gain favours the model. Floor labels describe effect size only.", ""])
    lines.extend(f"- {name} from `{sources[name]}`" for name in _MARKETS)
    return "\n".join(lines) + "\n"
