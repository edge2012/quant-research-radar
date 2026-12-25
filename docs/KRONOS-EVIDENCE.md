# Kronos evidence from the paper and local runs

[简体中文](KRONOS-EVIDENCE.zh-CN.md)

The paper and our CSI 300 evaluation share an A-share index and a ten-day forecast horizon. **They rank different returns.** The paper also uses a separate price-series benchmark for its headline RankIC claims. Paper line numbers below refer to `grep -an` on the local extraction `.internal/paper/kronos-paper.txt` (arXiv:2508.02739v1).

## 1. What the model is

- **Tokenizer.** Each bar contains open, high, low, close, volume and traded amount (OHLCVA). The tokenizer quantises the record into a coarse subtoken for the broad pattern and a fine one for detail (Fig. 2, L252–257).
- **Pre-training.** A decoder-only Transformer predicts the next bar's subtokens in sequence from past bars. The paper describes over 12 billion records from 45 exchanges at 7 frequencies spanning one minute to one week (L648–650, L1530–1535).
- **Inference.** Repeated sampling generates several possible future paths. Averaging them at each step yields one forecast path (Fig. 7 discussion, L1165–1174). Averaging prices across future days is a separate operation in the investment signal.

## 2. What the paper claims

| Claim | Number as written | Where it is measured | Setting stated in the paper |
|---|---|---|---|
| Pre-training corpus | “over 12 billion” records, “45 global exchanges”, “7 sampling frequencies”, approximate total “12.11B” | Abstract L20–22, dataset L648–650, Table 13 L3597–3602 | Multi-asset K-lines through June 2024 (L2121–2124) |
| Price-series RankIC gain over leading time-series foundation model | “93%” | Main Results → Prediction Tasks L951–959, Abstract L26–27 | Zero-shot, predicted vs true time series within each sample, averaged across OHLC channels (L2159–2164) |
| Price-series RankIC gain over best non-pre-trained model | “87%” | Main Results → Prediction Tasks L951–959 | Same benchmark across equities, crypto and FX, multiple frequencies (L2127–2158, L2860–2863) |
| Lower volatility MAE | “9%” | Abstract L28, Metric Calculation Details L2209–2223 | Realised volatility from high-frequency closes, Tables 18–19 (L2864–2865) |
| Higher generative fidelity | “22%” | Abstract L29–30, Synthetic K-line Generation Setup L2224–2249 | LSTM real/synthetic classification error on 15-minute and daily sequences, Table 20 (L2868–2869) |
| Investment simulation, annualized excess return (AER) and information ratio (IR), respectively | Small “0.1805”, “1.2394” and Large “0.2193”, “1.4177” on CSI 300. Large “0.1974”, “1.8805” on CSI 800, average “0.2084”, “1.6491” | Main Results L987–995, Full Experiment Results Table 10 L2746–2755, L2835–2859 | Daily long-only Qlib simulation against other model signals (L2266–2292, L2450–2466) |

## 3. What our harness measures

[Batch guide](BATCH.md) and [src/radar/batch.py](../src/radar/batch.py) define the following measures.

- **Ranking and level** (L85–99, L121–143, L335–339). Each date gets a Spearman correlation between predicted and realised signals across symbols. Batch supports endpoint returns and path-mean returns. Model and drift use the same complete triples. Level bias is median predicted minus median realised return in percentage points (pp).
- **Path errors** (L66–118). MAE averages absolute close errors over observed steps. A win requires strictly lower MAE. ΔMAE is `100 × (model MAE − baseline MAE) / baseline MAE`, undefined at zero baseline MAE. Flat repeats the reference close. Median-constant compounds to the date's median predicted endpoint return. Trailing drift compounds the geometric daily return from the last 20 closes (19 intervals).
- **Across dates** (L266–270, L292–300, L357–375). Dates have equal weight. The exact two-sided binomial sign test assumes independent dates with success probability 0.5. It counts positive ICs or paired model ICs strictly above drift IC. Zeros and paired ties remain in the denominator. The drift verdict reports the number of dates with higher model IC out of the paired dates and the sign-test p-value.
- **Portfolio.** `radar eval` rolls through test windows, ranks stocks, targets equal weights at the next open and deducts costs. It compares with momentum and equal-weight hold ([runner](../src/radar/eval/runner.py#L127-L193), [execution](../src/radar/eval/backtest.py#L70), [costs](../src/radar/eval/costs.py)).

## 4. Setting-by-setting comparison

The paper column follows **Investment Simulation Setup**. Local sources include [configs/batch-a-share-sweep.yaml](../configs/batch-a-share-sweep.yaml), [basket](../configs/universes/a_share.yaml), [eval config](../configs/kronos-csi300.yaml) and [recorded walk-forward run](FINDINGS-kronos-csi300.md). Let P be the reference close and F the forecast close path.

| Setting | Paper | Measured locally or specified in code |
|---|---|---|
| Market | Daily Chinese A-shares (L2273–2283) | Both A-shares |
| Universe | CSI 300 and CSI 800 constituents (L2450–2457) | Sweep `universe: configs/universes/a_share.yaml`, 15 selected stocks. Eval uses 300 current CSI 300 constituents |
| Horizon | H = 10 (L2443) | Both `horizon: 10` |
| Lookback | 90 daily bars (L2444–2445) | Both `lookback: 128` |
| Signal construction | `mean(F[1…10])/P − 1` (Eq. 13, L2293–2316, L2446–2449) | Batch defaults to `signal: endpoint` (`F[10]/P − 1`). The wide and monthly sweeps use `signal: mean` (`mean(F[1…10])/P − 1`). Eval `path.iloc[-1] / path.iloc[0] - 1` vs realised open-to-open (runner L127–142, L177–178) |
| Cross-sections | Every trading day from July 2024 (L2121–2124, L2285–2288). Count (unverified), requires Qlib signal calendar | Sweep 6 monthly dates in `as_of_list`. Eval 27 signals, every 10 trading days |
| Ranking metric | Sort by expected return, report AER and IR (L2286–2289, L2856–2859) | Per-date Spearman rank IC. Eval also reports Pearson IC and net portfolio metrics |
| Sampling | 10 paths, T = 0.6, top-p = 0.90 (Table 6 L1929–1935) | Sweep `sample_count: 50`. Eval measured with 1, current config 10 |
| Portfolio construction | CSI 300 equal-weight top-k/drop-n, k = 50, n = 5 daily, minimum 5-day hold (L2284–2292, L2458–2461) | Batch has no portfolio. Eval targets top 25 every 10 days |
| Transaction cost | 0.15% each trade (L2464–2466) | Batch incurs none. Eval 3 bp commission + 5 bp slippage + 5 bp sell-side stamp tax |
| Adjustment method | Qlib as supplied, no extra processing (L2273–2280). Adjustment basis (unverified), requires source metadata | Baostock forward-adjusted, [fetcher](../scripts/fetch_universe.py#L109) `adjustflag="2"` |

The separate **Return Forecasting** benchmark uses the endpoint formula but pools samples by asset class and frequency (L2165–2173, L2206–2208). Its daily lookback/horizon is 40/12 (Table 8 L2201–2205).

## 5. Comparable and not comparable

| Claim | What our harness can test |
|---|---|
| Corpus | Cannot audit pre-training coverage from forecasts. Would require the training inventory. |
| RankIC vs foundation model | Cannot test as implemented. Would require per-channel path ranks and the leading comparator on matched samples. |
| RankIC vs non-pre-trained model | Cannot test as implemented. Would require the same OHLC benchmark and trained comparison models. Flat and drift are different controls. |
| Volatility MAE | Cannot test with close-price MAE. Would require high-frequency realised volatility labels and forecasts. |
| Fidelity | Cannot test from averaged paths. Would require individual synthetic sequences and the held-out discriminator test. |
| Investment simulation | Eval has tested a related portfolio. Batch measures ordering only and cannot simulate top-k/drop-n. Matching Table 10 would require §4's daily signal, holdings, costs, index benchmarks and excess-return metrics in eval or Qlib. |

## 6. Our measurements so far

Sources under `.internal/paper/` are `ours-sweep-15x6.md`, `ours-sweep-15x6.csv` and `ours-single-15.md`. Both batch runs used kronos@small, 50 paths per forecast and 10 steps. Every row covers 15 symbols. September is separate from the sweep.

| Signal date | Model rank IC | Drift IC | Bias (pp) | Wins vs flat | vs constant | vs drift |
|---|---:|---:|---:|---:|---:|---:|
| 2026-02-02 | -0.15 | +0.22 | +1.2 | 6/15 | 5/15 | 9/15 |
| 2026-03-02 | +0.44 | +0.54 | +0.5 | 5/15 | 3/15 | 6/15 |
| 2026-04-01 | -0.33 | +0.02 | -1.6 | 3/15 | 5/15 | 7/15 |
| 2026-05-04 | -0.32 | +0.79 | +3.0 | 4/15 | 3/15 | 6/15 |
| 2026-06-01 | +0.18 | +0.03 | +2.2 | 5/15 | 5/15 | 5/15 |
| 2026-07-01 | +0.05 | -0.16 | -5.4 | 5/15 | 6/15 | 9/15 |
| 2026-09-01 | +0.38 | — | +4.1 | 5/15 | 5/15 | — |

- **Sweep, 6 dates × 15 symbols.** Mean IC **-0.02**, sample SD 0.30, positive 3/6 (p = 1.000). Approximate 95% t interval **[-0.34, +0.30]**, calculated here from CSV ranks assuming independent, approximately normal date ICs (`-0.01964 ± 2.571 × 0.30419/√6`, 5 df). Drift mean +0.24, SD 0.36, positive 5/6 (p = 0.219). Model above drift 2/6 (p = 0.688). Median bias +0.9 pp across 6 dates.
- **90 symbol-date pairs.** Wins and median ΔMAE by baseline from CSV are flat 28/90 (31.1%), +25.3%, constant 27/90 (30.0%), median (unverified), and drift 42/90 (46.7%), +4.2%. Constant has only a win flag. Its median would require the underlying paths and reference closes.
- **September, 15 symbols.** IC p = 0.16. Median predicted -0.4%, realised -4.4%. Wins and median ΔMAE are flat 5/15 (33%), +11.3% and constant 5/15 (33%), +11.2%. Drift (unverified) would require rescoring with trailing closes.
- **Separate CSI 300 eval**, 27 signals, 7,993 paired observations. [Findings §§2–3](FINDINGS-kronos-csi300.md) report IC 0.014, RankIC 0.033 and, for that walk-forward portfolio, annualized net return +15.0%, net Sharpe 0.631 and maximum drawdown 24.7%.

**Pending.** The [wide sweep](../configs/batch-a-share-wide-sweep.yaml) spans 100 symbols × 6 dates. The [monthly sweep](../configs/batch-a-share-monthly.yaml) spans 50 symbols × 40 dates and uses `lookback: 90`. Both use `signal: mean`. Add their ICs, intervals and baseline comparisons here in §6.

## 7. Statistical power

Under independent random ranks, single-date SE ≈ `1/√(n−1)`. For D independent dates, a rough two-sided 95% threshold for absolute mean IC is `1.96/√((n−1)D)`.

| Symbols | Single-date SE | Six-date threshold |
|---:|---:|---:|
| 15 | 1/√14 ≈ 0.267 | 1.96/√84 ≈ 0.21 |
| 100 | 1/√99 ≈ 0.101 | 1.96/√594 ≈ 0.08 |
| 300 | 1/√299 ≈ 0.058 | 1.96/√1794 ≈ 0.05 |

These are planning thresholds. Power at a specific effect size needs a separate calculation. Overlapping ten-day windows reduce the effective date count. Use time blocks for uncertainty on daily grids.

## 8. What it would take to test the paper's claim

A CSI 300 test would require the paper's Qlib calendar and membership history, 90 bars of history, 10 forecast days, Table 6 sampling and Eq. 13 on every trading day. Apply §4's trading rules and compute AER and IR against the index for Small and matched competitors. Testing the Large row would also require Large weights.

**Machine throughput (unverified).** Neither report records elapsed time. For 90 sweep forecasts taking W seconds, cost would be W/90 seconds each. Time the target settings separately on the same machine because lookback and sampling change. Let c be those measured seconds per forecast and D the eligible trading-day count. Wall times below assume constant throughput. IC thresholds concern a supplementary ranking check only.

| Proposed grid | Forecasts | Wall time in seconds | Approximate absolute IC threshold |
|---|---:|---:|---:|
| 100 × 6 spaced dates | 600 | 600c | 0.08 |
| 300 × 6 spaced dates | 1,800 | 1,800c | 0.05 |
| 300 × D daily | 300D | 300Dc | 1.96/√(299D) under independence, use effective D with overlap |

I would choose the daily grid for the portfolio claim. Only consecutive sessions let the drop limit and holding rule operate as specified. An actual runtime requires a timed pilot and the exact calendar.

## 9. Limits of this evidence

The sweep covers one model size, one selected universe, one horizon and one adjustment convention. The separate eval uses current constituents, exposing it to survivorship bias. Forward-adjusted histories can change on refresh. Outside A-shares, the HK, US and crypto feeds lack suspension and price-limit flags ([fetcher L7–22](../scripts/fetch_universe.py#L7-L22)). No run fine-tuned the model. Zero-shot measurements say nothing about fine-tuned performance.
