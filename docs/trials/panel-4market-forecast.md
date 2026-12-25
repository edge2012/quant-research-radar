# Trial registration — panel-4market-forecast

[简体中文](panel-4market-forecast.zh-CN.md) · Before inference · Reduced laptop run approved

## Use and rationale

Decide separately whether to advance daily endpoint, OHLC trajectory or volatility forecasting to fresh validation. The [ranking trial](a-share-ranking-results.md) addressed portfolio selection. This test consumes one forecast per security and date. There are no holdings, fills, fees, currency conversions or annualised returns. Use snapshot prices in native units and dimensionless comparisons.

[Scope §4](../KRONOS-SCOPE.md#4-uses-listed-by-the-authors) lists “Zero-shot price series forecasting”, “Forecasting period returns” and “Estimating realized volatility”. [Kronos v1, Appendix D, Metric Calculation Details](https://arxiv.org/pdf/2508.02739v1) says “For each sample, the IC and RankIC are calculated between the predicted and true series” for each price channel. **Path RankIC** here is the arithmetic mean over open, high, low and close of Pearson correlation between the two vectors of midranks **over steps 1…10 within the same pair**. Then average pairs. The anchor is excluded. A cross-sectional rank IC answers a different question.

## Operating point and baselines

Freeze the commit containing this registration and implementation on base `7f9b82ed0ad83dddc3bd0ca4e67cb6456eb67c72`. Pin vendor, small weights and base tokenizer to the exact revisions in [MacBook setup](../../scripts/macbook_setup.sh) at that base. Keep pinned predictor sampling defaults, seed 42 reset per forecast, auto device, 50 draws averaged in price space, 90 daily OHLCVA bars through signal close and H=10. Use one call for all targets to match the earlier local sampling budget. [Scope §§3,6](../KRONOS-SCOPE.md) and paper Tables 6, 8 give task-specific settings, daily 40→12 and OHLC-only crypto inputs. Here even volatility uses the mean path, which can smooth away variation.

Let P be signal close, C the actual close and F the forecast. Use 21 closes through P for 20 log changes, μ = log(P/C[t−20])/20. Set D[h] = P exp(hμ). This fixes the return count explicitly. The older 20-close convention has only 19 changes. Set `trailing: 21` for consistent legacy columns.

* **Endpoint** (Eq. 11) uses R(X) = 100(X[10]/P−1). Report Pearson r across pairs, mean absolute error (MAE) in percentage points (pp), exact three-way sign agreement including zero, and strict smaller-error shares against zero return and R(D). Ties do not win. Gain E is flat absolute error minus model absolute error. Also compute the same gain against drift.
* **Path** uses the definition above. Compare to D in each channel because a flat path has no ranks with positive variance. Gain Pth is model RankIC minus drift RankIC. A constant channel makes the four-channel score undefined. Show the model mean on all defined paths and both means on matched pairs. Exclude zero-μ comparisons only here.
* **Volatility** uses V(X) = 100√Σₕ log²(X[h]/X[h−1]), h=1…10, X[0]=P. Hold trailing daily mean square fixed, giving B = 100√((10/20)Σlast20 log²(C[i]/C[i−1])). Report Pearson r of V(F) and V(C), both MAEs and gain Vg = |B−V(C)| − |V(F)−V(C)| in pp. Paper Eq. 12 sums squares within the forecast. We add the anchor and take the square root.

**Fixtures** — For positive varying channel levels X, use the same transform per channel. Mirroring log returns gives `P*(X/P)**(-1)`, rank −1 and unchanged V. Scaling gives `P*(X/P)**0.3`, rank +1 and 0.3V. Monotonicity fixes ranks while the log-return norm scales by the absolute multiplier. Neither score determines the other.

## Sample split and laptop budget

Pre-training ends June 2024 (Appendix D, Forecasting Task Setup). Use earlier history for context and calibration only. From the registered symbols take sorted unique snapshot dates after 2024-06-30 through 2026-12-24. Choose every tenth session from the first with ten subsequent sessions available. This maximises disjoint windows, including weekends in crypto and excluding exchange closures for equities. Labels (t,t+10] can touch the next signal. Require all 90 consecutive OHLC bars at signal time. Never shift a date or replace a missing outcome. Use CSI 300 volume for A-shares.

| Market | Sessions | Signal range | Dates × names | Forecasts | Matched paths | Hours |
|---|---:|---|---:|---:|---:|---:|
| A | 605 | 2024-07-01…2026-12-04 | 60 × 50 | 2,899 | 2,889 | 5.959 |
| HK | 614 | 2024-07-02…2026-12-07 | 61 × 5 | 305 | 305 | 0.627 |
| US | 625 | 2024-07-01…2026-12-04 | 62 × 5 | 310 | 310 | 0.637 |
| Crypto | 907 | 2024-07-01…2026-12-08 | 90 × 4 | 360 | 360 | 0.740 |
| Pool | | | | 3,874 | 3,864 | 7.963 |

A eligibility is 44×48 + 13×49 + 3×50 because 001280.SZ and 001399.SZ have short histories. Ten eligible A pairs have μ=0. Counts assume complete model outputs with varying channels. Prior A-share sweeps exposed overlapping outcomes. Treat the panel as exploratory even after the training cutoff. Fixed membership also limits generalisation.

**Planning assumption** — propose one eight-hour laptop night. Round 8×3600/3874 down to **7.4 seconds per forecast** including amortised overhead. This is the required pace, unverified on the laptop. [Local throughput record](../KRONOS-EVIDENCE.md) lacks Kronos elapsed time. At measured all-in pace c the serial cost is 3874c/3600 hours. Approve this budget before starting. If exhausted, stop with no partial verdict.

## Smoke test

The approved configs use 15 A shares for 1,875 forecasts in about four hours. The 50-name budget above records the original plan. From the repository root, first switch only the model in temporary copies.

```sh
set -e
tmp=$(mktemp -d)
for market in a-share hk us crypto; do
  sed 's/^model: kronos$/model: mock/' "configs/panel-$market.yaml" > "$tmp/$market.yaml"
  id=$(uv run radar batch --config "$tmp/$market.yaml")
  run="${RADAR_RESULTS_DIR:-results}/$id"
  echo "$market $(($(wc -l < "$run/batch.csv") - 1))"
  sed -n '/^## Endpoint accuracy/,$p' "$run/batch.md"
done
```

**Start real inference only after all four pass.** Expect 900 A-share, 305 Hong Kong, 310 US and 360 crypto rows excluding headers. Each report must print `Endpoint accuracy`, `Path accuracy` and `Volatility accuracy`. Check pair counts and finite statistics in all three sections.

## Real run and scorecard

Run the original configs and label each CSV copy by market. Ignore the legacy ranking verdict and price-unit MAE.

```sh
set -e
for market in a-share hk us crypto; do
  id=$(uv run radar batch --config "configs/panel-$market.yaml")
  cp "${RADAR_RESULTS_DIR:-results}/$id/batch.csv" "panel-$market.csv"
done
uv run radar panel --inputs panel-a-share.csv panel-hk.csv panel-us.csv panel-crypto.csv --out scorecard.md
```

The table retains the registered F values below without recalibration for the smaller sample. A gain ≥ F `clears floor`, a gain ≤ −F is `worse than baseline`, and the rest are `inside floor`. These labels describe effect size only. Apply the decision rules below separately.

### Original 50-name configuration generation

This code preserves the original plan for audit. Use the checked-in configs for the approved run.

```python
from pathlib import Path
import yaml
from radar.data import read_data
for market in ("csi300", "hk", "us", "crypto"):
    name = "a_share_50" if market == "csi300" else market
    u = Path(f"configs/universes/{name}.yaml")
    path = f"data/raw/{market}.parquet"
    symbols = [s["symbol"] for s in yaml.safe_load(u.read_text())["symbols"]]
    days = read_data(path, symbols).timestamp.drop_duplicates()
    grid = days[days.between("2024-07-01", "2026-12-24")].iloc[:-10:10]
    cfg = dict(universe=str(u), dataset_path=path, model="kronos", version="small",
               panel_metrics=True, horizon=10, lookback=90, trailing=21, signal="endpoint",
               device="auto", sample_count=50, as_of_list=grid.dt.strftime("%Y-%m-%d").tolist())
    Path(f"panel-{market}.yaml").write_text(yaml.safe_dump(cfg))
```

Snapshot SHA-256 in generation order

```
csi300 89a253b1181e7394f462ae5a4d841b8d7bb5caa33f1301340f59fdf5fa19deb6
hk     e1ccf571f8ce317205cc9e321c996c256558359720db457f509525abde7903ba
us     62ac64eac39a7ee2addbd8ea5ca3b79863a4b72b3a34790e8e4c3a7977d003f1
crypto 816cf097e6bd8b143462b1dc67d3884d94c179fdff179d4ce7f096b28e959c44
```

## Power gate estimates

Estimate dispersion without model outputs. On each full local calendar begin at session 90, stride ten, require exits by June 2024 end and keep signal months June 2023 through May 2024 common to all. Apply identical eligibility. Substitute drift for the model in E, opposite drift for Pth (gain −2 times drift RankIC), and the preceding disjoint 20 returns (lags 39…20) for the model in Vg. These measurable alternatives approximate disagreement. For endpoint versus drift swap flat and drift, preserving SD. Pool rows before all calculations.

Take sample SD s of the 12 monthly mean gains. With planned matched count nⱼ per signal month, M = (Σnⱼ)²/Σnⱼ². Assume independent months with stable monthly variance. SE ≈ s/√M. Each cell gives **F = 2 SE / 80% effect = 2.842 SE**, since Φ(0.842) ≈ 0.80 above the positive boundary and the opposite tail is negligible. F alone gives about even detection odds. No annual IR applies.

| Market | M (E,Vg / Pth) | s (E, Pth, Vg) | E pp | Pth | Vg pp |
|---|---:|---|---:|---:|---:|
| A | 29.53101 / 29.53624 | 1.52105, .22510, .40703 | .55980/.79548 | .08284/.11771 | .14980/.21287 |
| HK | 28.40458 | 2.63304, .36280, .51966 | .98808/1.40406 | .13615/.19346 | .19501/.27711 |
| US | 29.12121 | 1.73026, .54909, 1.00165 | .64127/.91124 | .20350/.28918 | .37123/.52751 |
| Crypto | 29.34783 | 3.16633, .44733, 1.30062 | 1.16896/1.66109 | .16515/.23468 | .48017/.68232 |
| Pool | 29.51506 / 29.51834 | 1.18502, .16046, .26412 | .43625/.61991 | .05907/.08394 | .09723/.13817 |

Diagnostic floors use the same multipliers and full M. Use monthly means of drift RankIC on defined rows, drift and trailing absolute errors, and for Pearson r the first-order contribution xy−r(x²+y²)/2 for population-standardised proxy and actual levels across calibration pairs (drift return or trailing RV versus actual). For sign and win shares bound monthly SD by 0.5 since values lie in [0,1].

| Market | Endpoint r | RV r | Mean path | Endpoint MAE pp | RV MAE pp | Share |
|---|---:|---:|---:|---:|---:|---:|
| A | .0529/.0752 | .0475/.0676 | .0414/.0589 | .6388/.9077 | .2212/.3143 | .1840/.2615 |
| HK | .1302/.1851 | .0951/.1352 | .0681/.0967 | .9762/1.3871 | .3015/.4284 | .1876/.2666 |
| US | .1871/.2659 | .0920/.1308 | .1018/.1446 | .6422/.9126 | .2894/.4112 | .1853/.2633 |
| Crypto | .1207/.1714 | .0804/.1142 | .0826/.1173 | 1.8504/2.6294 | .5574/.7921 | .1846/.2623 |
| Pool | .0465/.0661 | .0391/.0555 | .0295/.0420 | .5797/.8238 | .1976/.2808 | .1841/.2616 |

These are planning sensitivities. RankIC is discrete in [−1,1], differences in [−2,2]. Absolute RV error has a zero floor and no universal upper cap. Its gain is bounded above by baseline error for each pair. Skew, boundaries, short calibration, shared histories and persistent regimes can invalidate normal approximations. No defensible prior model effect is available. Only exclude effect sizes larger in magnitude than F and outside the observed interval.

## Measurement and decision

Use equal pair weights. The pooled comparison targets this A-heavy mix. Show every market separately. For the pool call `radar.panel.panel_report(pd.concat(frames, ignore_index=True))` with the four batch CSV frames after checking market, date and symbol keys. Cluster all markets jointly by signal year-month. For N gains with mean m in G months compute Uⱼ = Σmonth j(gain−m), SE = √[G/(G−1) ΣUⱼ²]/N. Report positive share, t=m/SE and m±2 SE.

Apply [intake](../MODEL-INTAKE.md) in order separately to E, Pth and Vg, using unrounded calculations. Only the pool decides advancement. Market results describe transfer and cannot rescue a failed pool.

1. **Cannot determine** for missing required pairs beyond registered exclusions, invalid inference including material dependence across months, undefined t or |m| below F.
2. **Advance** if t≥2 and every market has positive mean gain. Endpoint must also beat drift on average pooled and in each market.
3. **Reject advancement** otherwise. A local benefit is falsified when its upper interval limit is ≤0 for flat-minus-model endpoint error, model-minus-drift path rank or trailing-minus-model volatility error respectively. Endpoint superiority over both also fails if the drift comparison excludes positive gain. Other missed hurdles leave benefit unresolved. These are separate nominal tests with no joint success claim. This cannot refute paper-wide relative improvements against different competitors.

## Freeze and audit trail

Commit before scoring. Preserve configs, universe and input hashes, vendor revision, weights and tokenizer hashes, environment, device changes, timings, run IDs, skips, scalar ledgers, replay check, comparison table and dated verdict separately. No changing dates, symbols, sampling, baselines, exclusions or thresholds after inspection. Only exact verification may reuse these data. Register any revision on a fresh holdout.
