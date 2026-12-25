# Model intake procedure

**Chosen use** — [Kronos ranks A-shares for an equal-weight, long-only top 20 portfolio](trials/a-share-ranking.md) using ten trading days of forecast closes.

## Step 1 — Record the authors’ scope

- **Input** — Authors’ paper, repository README, official demo or model card, before measurement.
- **Artifact** — A dated, one-page [scope summary](KRONOS-SCOPE.md) covering positioning in the authors’ words, input representation, output shape, all uses and evidence, nonclaims, source conflicts, user responsibilities and located quotations.
- **Pass** — A reviewer can trace every claim to a bracketed primary source and exact location. Exclude local results and judgments.
- **Blocks** — Rewriting the claim to fit local results.

## Step 2 — Freeze one use

- **Input** — Scope summary and the product decision that consumes the output.
- **Artifact** — A [trial registration](TRIAL-TEMPLATE.md) naming the use, rationale, model, universe, signal, schedule, horizon, holdings, execution, costs and missing-data rules.
- **Pass** — Before computing trial results, commit the operating point, baseline list, split, decision metrics and thresholds. Record the revision in the run manifest.
  For stock selection require whole-universe equal weight (no model) and equal-weight top-k by trailing 20-close drift. For other uses name both the no-model policy and a simple competitor.
  Only the decision-maker may override defaults, in writing before the freeze. Disclose prior looks. Previously inspected results remain exploratory.
- **Blocks** — Choosing the use, comparator or hurdle after seeing returns.

## Step 3a — Check power before running

- **Input** — Frozen design, planned independent paired periods n, periods per year f and historical estimates of the SD of net excess.
- **Artifact** — Commit sources, candidate SDs, smallest comparable SD s, plausible effect and detection floors before scoring.
  At absolute t = 2, period floor F = 2s/√n, arithmetic annual floor fF and annual information ratio floor √f F/s. Use the frozen cutoff if overridden.
- **Pass** — If the plausible effect is smaller or unknown, redesign before scoring or explicitly limit exclusions to effects larger than F, subject to the observed interval. Missing advance calculation makes results inadmissible.
- **Blocks** — Treating a noisy null as proof of no benefit.

## Step 3b — Measure paired outcomes

- **Input** — Committed registration and gate, versioned data, weights and code. Only signals strictly after the verified pre-training cutoff qualify. Never fit or tune on them.
- **Artifact** — Save replay command, hashes, seed, raw scores, skips and a ledger of dates, eligible names, weights, exits, gross, cost and net for each option. Report earlier dates separately.
- **Pass** — Reconcile every planned date. Match investable sets, windows and currency. Check overlap using actual sessions. An unknown cutoff leaves the split unverified and blocks adoption.
  For each date subtract each baseline net from model net. For primary differences d report n, mean m, sample SD S, paired t = m√n/S and share with d > 0. Count dates once.
- **Blocks** — Pooling training dates, counting stocks as trials or substituting rank IC for profit.

## Step 3c — Score the dimensions separately

- **Input** — The same held-out pairs, and one declared dimension per row: endpoint accuracy, path accuracy, volatility accuracy, cross-sectional ranking, or any other the registration named.
- **Artifact** — **One scorecard table.** One row per dimension, one column per market, each cell carrying that dimension’s statistic, the naive baseline it must beat, and a verdict of *clears its floor / inside its floor / worse than its baseline*. Every cell names the registration that fixed it.
- **Pass** — Each dimension carries **its own** baseline (no change for endpoint, constant drift for path, trailing realised volatility for volatility, equal weight for ranking) and **its own** floor. A dimension passes only against its own baseline. Dimensions are never pooled and never stand in for one another — a return-mirrored path has rank correlation −1 and identical realised volatility.
- **Blocks** — Turning one weak dimension into a verdict on the model, and letting one strong dimension launder a weak one.

## Step 4 — Decide on net returns

- **Input** — Paired out-of-sample ledger, frozen thresholds and F.
- **Artifact** — Decision-maker’s dated verdict with run ID, gross/cost/net table by option, paired statistics, interval m ± 2S/√n and the decisive comparison.
- **Pass** — Read the [scorecard](#step-3c--score-the-dimensions-separately) first and **adopt per dimension, never per model**: keep the dimensions that clear their floors, leave the others unused, and record which are unused. Only dimensions with a named trading or risk rule proceed to a cost-adjusted decision. Then apply these defaults in order to admissible evidence, using unrounded values.
  1. **Cannot be determined from the available sample** if pairing is incomplete, inference invalid or abs(m) < F. Benefit remains unproven.
  2. **Adopt** if m > 0, signed t ≥ 2 on the two-sided test and mean net excess over every other required baseline > 0.
  3. **Reject** otherwise for this use. A missed hurdle alone cannot disprove a benefit. Identify only effects excluded by the interval and gate.
- **Blocks** — Selecting the largest gross return or calling every failed test a refutation.

## Step 5 — Preserve the verdict before tuning

- **Input** — Original registration, artifacts and verdict, including failures and uncertainty.
- **Artifact** — Append a change log and linked new registration comparing changed and original versions on the same product metric, or record closure.
- **Pass** — Only exact verification replays may reuse the test. Any changed setting requires a new trial and fresh holdout. Keep every verdict.
- **Blocks** — Rerunning a failure until a preferred variant wins.

## Review of the previous procedure

Reviewed against [Kronos scope](KRONOS-SCOPE.md), [batch guidance](BATCH.md), [implementation](../src/radar/batch.py) and [tests](../tests/test_batch.py). **All six risks were open.**

| Risk left open | Why the original passed it through |
|---|---|
| Power | Step 3 required a holdout comparison without estimating detectable excess. More symbols cannot supply more months. |
| Decision | Step 4 ended at a cost table. Nobody owned a threshold. The tested batch sign test concerns daily rank IC. |
| Timing | Step 2 required a specification but no evidence that it preceded scoring. |
| Interpretation | No label separated insufficient precision from evidence against a specified effect. |
| Repeated attempts | Step 5 protected tuning on fresh data but left changed reruns of step 3 unrestricted. |
| Baselines | An unnamed competitor could fill the table while a stronger simple policy disappeared. |

Three further gaps remained open. A flagged but unverified cutoff could reach decision, skipped symbols lacked a required eligibility reconciliation, and no replay manifest was mandatory despite batch replay support.

### Recomputing the detection threshold

With n = fY independent periods over Y years and square-root annualisation, IR = m√f/S and t = m√n/S = IR√Y. Hence at absolute t = 2 the annual IR magnitude is 2/√Y regardless of frequency. At 2.48 years this is 1.2700. Shorter intervals cannot resolve a smaller annual IR by themselves. Overlap or serial dependence requires a revised standard error.

Simulation recipe — initialise NumPy `default_rng(42)` once. For f = 12, 52, 252 in order, set n = round(2.48f) and draw `normal(2/sqrt(n), 1, (10000, n))`. Compute each row’s t and IR with sample SD. Maximum absolute difference between t and IR√(n/f) was below 2×10⁻¹⁵. The rounded counts 30, 129, 625 give IR boundaries 1.2649, 1.2698, 1.2700. Respectively 50.51%, 50.49%, 50.52% crossed either boundary. This is an observed-statistic threshold with roughly even detection odds at that true effect, not guaranteed power.
