# Trial registration — a-share-ranking

## Use and rationale

**Chosen use** — [Kronos stock ranking and portfolio selection](../KRONOS-SCOPE.md#4-uses-listed-by-the-authors), paper Appendix D, Eq. 13. The product selects long-only A-shares. Only this use produces the ordering it consumes. Monthly equal-weight top 20 is our portfolio design.

## Operating point and baselines

Use the existing `as_of_list` in each preset at repository revision `07b0080f70b6542544ed4fb1b92f78bf75a4119a`. Run Kronos small, seed 42, 50 samples, `signal: mean`. Record the local model and tokenizer hashes before inference.

| Universe | Monthly preset | Lookback | Earlier / out of sample |
|---|---|---:|---:|
| 50 · `configs/universes/a_share_50.yaml` | `configs/batch-a-share-monthly.yaml` | 90 | 10 / 30 |
| 100 · `configs/universes/a_share_wide.yaml` | `configs/batch-a-share-wide-sweep.yaml` | 128 | 0 / 6 |

- Signal on the first session of each listed month. The wide list says 2026-05-04, absent from the snapshot. Resolve it to 2026-05-06 in the run input and log both dates. An unchanged batch call would anchor on the preceding close. All other entries match. Minimum spacing within each list is 14 sessions, so ten-session holdings do not overlap.
- Require a signal-day close and the configured valid OHLC history through that close. Use the entire eligible universe for all options. Log exclusions before ranking. Out-of-sample counts range from 48 to 50 in the smaller pool and equal 100 in the wider pool. Never drop a name based on future availability. A missing required score or exit invalidates the pair.
- Rank descending by ten-trading-day forecast return `mean(F[1..10])/P − 1` with signal close P. Use `signal_model_pct` from [batch](../BATCH.md). Hold the top 20 equally. Break all ties by ascending symbol.
- **Baselines** — Equal-weight the entire eligible universe (primary). Also equal-weight the top 20 by trailing 20-close drift, using `drift_signal_pct` from the same formula with path `P × (P/P[-19])^(h/19)` for steps h = 1…10.
- Gross CNY return is the holdings’ mean `close[t+10]/P − 1` on common sessions. This close-to-close proxy assumes signal-close execution. Charge each portfolio 0.2% round trip once per period. Equal charges cancel in paired differences. Never book the realised path average as profit.

## Sample split

[Appendix D, Forecasting Task Setup](../KRONOS-SCOPE.md#5-what-the-authors-do-not-claim) puts pre-training through June 2024. Only signal dates strictly after 2024-06-30 enter the decision. Report earlier dates separately. Never pool splits or universes, fit or tune on test dates, or count shared months twice. Prior inspection of model outcomes would make those results exploratory. No model outcomes were used for this gate.

## Power gate estimates

Source — local `data/raw/csi300.parquet`, SHA-256 `89a253b1181e7394f462ae5a4d841b8d7bb5caa33f1301340f59fdf5fa19deb6`. From cutoff through 2026-12-24 the elapsed span is about 2.48 years, implying an annual IR floor of 1.27. Below we use the actual scheduled counts at f = 12 periods/year, so 30 monthly observations represent 2.5 nominal years.

Estimate noise using every first session with enough market history and an exit by the cutoff. For each date compute sample variance V of ten-session stock returns across N eligible names. A uniform random 20 without replacement has excess variance `V × (1/20 − 1/N)` relative to the full mean. Take the square root of the average variance. Compare with the sample SD across dates of drift minus full-universe returns. Use the smaller proxy s, an optimistic estimate of model dispersion.

| Pool | Calibration months | Random SD | Drift SD | Test n | F = 2s/√n per period | Annual 12F | Annual IR |
|---|---|---:|---:|---:|---:|---:|---:|
| 50 | 2023-06…2024-06 | 1.1165% | 1.2047% | 30 | 0.4077% | 4.8921% | 1.2649 |
| 100 | 2023-08…2024-06 | 1.0444% | 1.2570% | 6 | 0.8528% | 10.2334% | 2.8284 |

**Limited resolution** — No independent estimate of plausible model uplift is established. Proceed only to assess large effects. Only effects larger in magnitude than F and outside the observed interval can be ruled out. Recompute from source at full precision. Annual returns here use arithmetic scaling.

## Measurement and decision

For each universe separately, compute one model-minus-equal-weight net difference d per test date. Report mean m, sample SD S, signed paired t = m√n/S, interval m ± 2S/√n, share with d > 0 and mean model-minus-drift net difference g. The batch IC verdict cannot decide this trial.

Apply [intake defaults](../MODEL-INTAKE.md) independently to each pool. No combined verdict or selection of the better pool.

1. **Cannot be determined from the available sample** if any pair is invalid, t is undefined, independence is untenable or abs(m) < F.
2. **Adopt** if m > 0, paired t ≥ 2 on the two-sided test and g > 0.
3. **Reject** otherwise for that pool and use. The positive share is descriptive.

## Freeze and audit trail

Commit this plan before scoring. Separately preserve its revision, run IDs, hashes, resolved dates, replay commands, scores, skips, holdings, paired ledger, gross/cost/net table and dated decision. No result is registered here.

After the run forbid changing the universe, signal, horizon, top-k, costs, baselines, split or thresholds, adding a market or reporting a post-hoc composite as a result. Preserve failures. Changes require a linked new registration and fresh holdout.
