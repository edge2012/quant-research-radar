# Four-market forecast results

[简体中文](panel-4market-forecast-results.zh-CN.md) · [Frozen registration](panel-4market-forecast.md)

## Correction (2026-12-26)

We computed realised volatility and path rank correlation on the single price path returned by `predict_ohlc`, the mean of 50 sampled paths. The authors score individual samples, computing IC and RankIC against the true series for each sample. **The volatility and path cells measure our pipeline. Neither tests the authors’ claims.**

Realised volatility (RV) is the L2 norm of step log-returns. By convexity, the norm of the mean return vector cannot exceed the mean of the norms. We averaged prices before taking logs, so the inequality alone gives no bound for this pipeline. In a separate mechanism check with 50 independent noisy paths, mean per-path RV was 4.78% and RV of the averaged path was 0.85% (−82%). Averaging can also straighten the path, leaving overall drift to dominate the ranks.

**The endpoint verdict is unaffected.** The H-step return of the mean predicted path is the authors’ [investment signal](../KRONOS-SCOPE.md) and exactly what the [ranking trial](a-share-ranking-results.md) used.

## 1. Registered outcome per dimension

**Registered outcome: reject advancement for endpoint.** The pooled endpoint loss exceeds its floor and the upper interval limit is negative. Volatility and path were scored on the averaged path, so neither yields a verdict on the authors’ per-sample claims. Only the pool decides advancement.

Each cell gives **mean gain / registered floor F · effect-size verdict**. Positive gain favours the pipeline. The approved smaller panel retained the original floors. A gain ≥ F clears floor, a gain ≤ −F is worse than baseline, and all other gains are inside floor. Decisions use unrounded gains.

| Market | Endpoint | Path† | Volatility† |
| --- | ---: | ---: | ---: |
| A shares | -2.782 / 0.55980 · worse than baseline | +0.011 / 0.08284 · inside floor† | -1.468 / 0.14980 · pipeline worse than baseline† |
| Hong Kong | -3.860 / 0.98808 · worse than baseline | -0.008 / 0.13615 · inside floor† | -1.840 / 0.19501 · pipeline worse than baseline† |
| United States | -6.556 / 0.64127 · worse than baseline | -0.012 / 0.20350 · inside floor† | -1.324 / 0.37123 · pipeline worse than baseline† |
| Crypto | -8.369 / 1.16896 · worse than baseline | -0.140 / 0.16515 · inside floor† | -1.770 / 0.48017 · pipeline worse than baseline† |
| Pooled | -4.654 / 0.43625 · worse than baseline | -0.025 / 0.05907 · inside floor† | -1.562 / 0.09723 · pipeline worse than baseline† |

† Path and volatility are **not comparable to the authors' metric**. In these two columns, `inside floor` and `pipeline worse than baseline` describe only the averaged-path pipeline.

The registration first returns *cannot determine* for unexpected missing pairs, invalid inference, undefined t or |gain| < F. Otherwise advancement requires pooled t ≥ 2 and positive gains in every market. Endpoint must also beat drift in the pool and each market. Other outcomes reject advancement.

The upper limit is below zero in every market for endpoint against both baselines and for averaged-path volatility against trailing. This rules out a positive mean gain under the registered interval criterion. Crypto path also has a negative upper limit, but its loss stays inside F. The other market path intervals include zero. An inside-floor result does not establish equivalence.

The tables show mean absolute error (MAE) in percentage points (pp) for endpoint and volatility, and mean RankIC for path. Error gains subtract pipeline error from baseline error. For each pair, RankIC averages the correlations of averaged-path and actual step ranks across open, high, low and close. Path gain subtracts drift RankIC from averaged-path RankIC. All paths are matched. Wins count strictly positive gains.

### Endpoint vs zero return

| Market | Model | Baseline | Gain | SE | t | Gain ± 2 SE | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A shares | 7.84827 | 5.06595 | -2.782 | 0.41225 | -6.75 | [-3.607, -1.958] | 35.2% |
| Hong Kong | 9.95154 | 6.09119 | -3.860 | 0.76954 | -5.02 | [-5.399, -2.321] | 33.8% |
| United States | 11.71970 | 5.16386 | -6.556 | 2.42645 | -2.70 | [-11.409, -1.703] | 31.9% |
| Crypto | 15.57628 | 7.20746 | -8.369 | 1.51980 | -5.51 | [-11.408, -5.329] | 26.4% |
| Pooled | 10.31426 | 5.66008 | -4.654 | 0.49755 | -9.35 | [-5.649, -3.659] | 32.7% |

### Path vs constant drift

| Market | Averaged path | Baseline | Gain | SE | t | Gain ± 2 SE | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A shares | -0.00949 | -0.02084 | +0.011 | 0.04949 | +0.23 | [-0.088, +0.110] | 50.1% |
| Hong Kong | -0.00686 | 0.00142 | -0.008 | 0.09400 | -0.09 | [-0.196, +0.180] | 50.2% |
| United States | 0.00050 | 0.01239 | -0.012 | 0.09140 | -0.13 | [-0.195, +0.171] | 49.4% |
| Crypto | -0.08954 | 0.05068 | -0.140 | 0.06691 | -2.10 | [-0.274, -0.006] | 43.9% |
| Pooled | -0.02278 | 0.00201 | -0.025 | 0.03709 | -0.67 | [-0.099, +0.049] | 48.8% |

### Volatility vs trailing 20

| Market | Averaged path | Baseline | Gain | SE | t | Gain ± 2 SE | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A shares | 3.81471 | 2.34701 | -1.468 | 0.24370 | -6.02 | [-1.955, -0.980] | 24.9% |
| Hong Kong | 4.22655 | 2.38687 | -1.840 | 0.23509 | -7.83 | [-2.310, -1.369] | 23.6% |
| United States | 4.30535 | 2.98166 | -1.324 | 0.24546 | -5.39 | [-1.815, -0.833] | 26.1% |
| Crypto | 5.25727 | 3.48750 | -1.770 | 0.30036 | -5.89 | [-2.370, -1.169] | 31.1% |
| Pooled | 4.23979 | 2.67739 | -1.562 | 0.16463 | -9.49 | [-1.892, -1.233] | 26.1% |

### Endpoint vs constant drift

| Market | Model | Baseline | Gain | SE | t | Gain ± 2 SE | Wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A shares | 7.84827 | 6.32910 | -1.519 | 0.43928 | -3.46 | [-2.398, -0.641] | 47.2% |
| Hong Kong | 9.95154 | 7.53355 | -2.418 | 0.99316 | -2.43 | [-4.404, -0.432] | 43.9% |
| United States | 11.71970 | 6.73826 | -4.981 | 2.26578 | -2.20 | [-9.513, -0.450] | 40.0% |
| Crypto | 15.57628 | 8.27352 | -7.303 | 1.66623 | -4.38 | [-10.635, -3.970] | 31.7% |
| Pooled | 10.31426 | 6.96600 | -3.348 | 0.52708 | -6.35 | [-4.402, -2.294] | 42.5% |

## 2. Endpoint direction and the limits of volatility rescaling

Median RV of the averaged path falls below both observed and trailing volatility in every market. We multiplied each averaged-path RV by the market’s sample SD(actual) / SD(averaged-path RV), using the test outcomes themselves. This matches dispersion and leaves the mean unconstrained. Even with that information, scaled MAE exceeds trailing MAE everywhere. Medians are percentages and MAEs are in pp. Each Spearman ρ compares the indicated series with actual volatility.

| Market | Averaged-path median | Actual median | Trailing median | Multiplier | Scaled MAE | Trailing MAE | Averaged-path ρ | Trailing ρ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A shares | 1.89 | 5.22 | 5.43 | 1.400 | 3.37 | 2.35 | 0.56 | 0.67 |
| Hong Kong | 2.38 | 6.44 | 6.69 | 0.941 | 4.28 | 2.39 | 0.47 | 0.66 |
| United States | 2.61 | 5.54 | 5.78 | 0.651 | 4.47 | 2.98 | 0.20 | 0.44 |
| Crypto | 3.89 | 8.44 | 8.63 | 0.949 | 5.31 | 3.49 | 0.29 | 0.47 |

Trailing volatility ranks actual volatility better than averaged-path RV in every market. Matching dispersion cannot recover the individual moves lost through averaging. A constant multiplier therefore cannot turn our RV into the authors’ per-sample quantity. **The volatility question remains open.**

For endpoint returns, Spearman ρ is near zero in equities and negative in crypto. Sign agreement counts negative, zero and positive separately. Pearson r compares each series with actuals.

| Market | Endpoint ρ | Sign agreement | Endpoint r | Averaged-path RV r |
| --- | ---: | ---: | ---: | ---: |
| A shares | +0.031 | 49.8% | +0.018 | +0.470 |
| Hong Kong | +0.015 | 48.2% | +0.022 | +0.422 |
| United States | +0.033 | 51.9% | +0.002 | +0.263 |
| Crypto | -0.116 | 47.2% | -0.099 | +0.298 |
| Pooled | -0.012 | 49.4% | -0.019 | +0.392 |

A positive multiplier leaves endpoint ranks and signs unchanged. The volatility scale test did not assess other calibration methods.

## 3. Scope of the claim

The [registered configuration](panel-4market-forecast.md) uses `kronos@small`, 90 daily bars of history and a 10-session horizon. All scores use the price-space average of 50 sampled paths, including volatility computed from that average. Averaging can smooth individual moves.

The [pinned predictor defaults](https://github.com/shiyu-coder/Kronos/blob/67b630e67f6a18c9e9be918d9b4337c960db1e9a/model/kronos.py) use temperature 1.0 and top-p 0.90. The [paper’s price setting](../KRONOS-SCOPE.md) uses 0.6 and 0.90. At the same top-p, the higher temperature makes sampling **more dispersed**. The configuration imposes no handicap from tighter sampling. This comparison concerns individual draws and gives no guarantee about the averaged path.

The test excludes mini, base and large weights, intraday bars, the paper’s daily 40→12 and five-minute 480→96 forecasting windows, and every fine-tuned variant.

## 4. Evidentiary status

**Exploratory.** The non-overlapping forward windows are out of sample relative to the 2024-06 pre-training cutoff. Earlier A-share sweeps exposed overlapping outcomes, so the registration explicitly treats this panel as exploratory. Fixed baskets lack point-in-time index membership. Generalisation is limited, and the pair-weighted pool gives A shares the most weight. The tests are separate and nominal. Intervals assume no material dependence across signal months.

## 5. What this does and does not decide

For this configuration and panel, zero return and drift beat the model on endpoint MAE. **The volatility question remains open.** Trailing volatility beat the RV of our averaged path. The panel also leaves the authors’ per-sample path RankIC untested. These comparisons do not decide whether fine-tuning, larger weights or intraday data would help, or how the model fares against the paper’s competitors.

## 6. Reproduction

From the repository root, this command regenerated the scorecard from the four CSVs and compared it byte for byte with the supplied file. The comparison produced no differences. The original shell invocation is not reproducible from the provided outputs.

```sh
. .venv/bin/activate
cd .internal/review
radar panel --inputs panel/a-share.csv panel/hk.csv panel/us.csv panel/crypto.csv | diff -u panel/scorecard.md -
```

The date × symbol grids match the approved configs exactly, with no duplicates. A shares had 60 × 15 = 900 pairs, Hong Kong 61 × 5 = 305, United States 62 × 5 = 310 and crypto 90 × 4 = 360, totalling 1,875. All seven metric columns were complete and finite. All supplied numerical claims reproduced at the stated precision.

We independently recomputed absolute errors from endpoint returns and volatility levels, checked the stored errors, and differenced the two path scores. The secondary endpoint comparison uses `endpoint_drift_pct`. Each pair has equal weight. For the pool, concatenate rows before grouping by signal year-month across markets. Each sample spans G = 30 months. For N gains with mean m, use Uⱼ = Σⱼ(gain − m), SE = √[G/(G−1) × Σⱼ Uⱼ²] / N and t = m / SE. The CSVs contain scalar scores. The underlying sampled paths are not reproducible from the provided outputs.
