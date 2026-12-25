# A-share ranking trial results — 50-symbol pool

2026-12-25 · `batch6-monthly-50x40` · [Registration](a-share-ranking.md) · [简体中文](a-share-ranking-results.zh-CN.md)

## Registered outcome

**Cannot be determined from the available sample.** For monthly long-only selection of the top 20 A-shares from this pool, the magnitude of the model’s mean net excess over equal weight was 0.3622 percentage points (pp), below the registered floor F of 0.4077% per period. The first rule applies using unrounded returns. The decision stops before the adoption and rejection rules.

## Product decision

**Do not adopt Kronos for this use on this evidence.** Adoption requires positive evidence of benefit. The model trailed both baselines on average, and the interval includes both gains and losses. Keeping equal weight as the default is supported. The trial neither establishes that the model causes harm nor rules out a useful gain.

## Evidentiary status

**Exploratory.** The registration was committed after the deciding run. The decision-maker had already seen model outcomes from two smaller sweeps. The registration states, “Prior inspection of model outcomes would make those results exploratory.” A confirmatory trial requires committing the full protocol and decision rules before scoring a fresh holdout whose outcomes nobody involved in the decision has inspected.

No tuning was attempted. [Step 5](../MODEL-INTAKE.md#step-5--preserve-the-verdict-before-tuning) is not triggered.

## Out-of-sample results

Only the 30 signal dates strictly after 2024-06-30 qualify, from 2024-07-01 through 2026-12-01. Returns are arithmetic means per period. Net excess, signed paired t and positive share compare each option with full-pool equal weight on the same dates. Positive share counts strictly positive differences.

| Option | Gross | Cost | Net | Net excess (pp) | Paired t | Positive share |
|---|---:|---:|---:|---:|---:|---:|
| Full-pool equal weight | +0.19% | 0.20% | −0.01% | — | — | — |
| Kronos top 20 | −0.17% | 0.20% | −0.37% | −0.36 | −0.66 | 11/30 |
| Drift top 20 | +0.14% | 0.20% | −0.06% | −0.05 | −0.08 | 16/30 |

For model minus equal weight, mean m = −0.36 pp, sample SD S = 3.01 pp and the registered interval m ± 2S/√n is **[−1.46, +0.74] pp**. For model minus drift, mean g = −0.32 pp and paired t = −0.29. Compounding each option’s unrounded net returns gives **−3.33%** for equal weight, **−14.53%** for Kronos and **−6.21%** for drift.

**Power.** At the registered floor, detection odds are about even under the planning noise assumption. A bound based on F gives no power guarantee. With the observed S, 2S/√n is 1.10 pp. Roughly 80% power (a 1-in-5 miss) requires an effect near 2.8 × S/√n, or **1.54 pp per period**.

## In-sample results

The earlier dates, 2023-09-01 through 2024-06-03, are excluded from the decision.

| Comparison | Dates | Mean net excess (pp) | Paired t | Positive share |
|---|---:|---:|---:|---:|
| Kronos minus equal weight | 10 | +0.15 | +0.31 | 4/10 |

## Reproduction checks

The CSV contains 1,929 unique date-symbol pairs across 40 signal dates from 2023-09-01 to 2026-12-01, with 48–50 symbols per date. No row lacks a required score or endpoint return. All claimed sample counts and performance statistics reproduced at the stated precision.

On each date, rank `signal_model_pct` and `drift_signal_pct` separately in descending order, breaking ties by ascending symbol. Average `endpoint_actual_pct` over each top 20 and over all eligible symbols for the full-pool baseline. Deduct the registered 0.20% round trip once per portfolio per period. Costs cancel in paired differences. Compute t as the mean difference times √n divided by its sample SD, counting each date once. The floor is a fixed registration input. Its original calibration is **not reproducible from the provided outputs**.

For the batch report check alone, the mean of daily cross-sectional Spearman correlations between `signal_model_pct` and `signal_actual_pct` across all signal dates was +0.02, positive on 18/40 dates. This pooled rank IC measures path ranking and plays no role in the decision. Portfolio returns and paired tests use separate samples throughout.
