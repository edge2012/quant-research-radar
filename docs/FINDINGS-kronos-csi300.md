# Kronos on CSI 300: first evaluation report

[简体中文](FINDINGS-kronos-csi300.zh-CN.md)

## What this is

An **evaluation report**: the criteria, the observed numbers, and how to read them.
It does **not** decide whether the model should be adopted anywhere. Adoption and
fine-tuning belong to a later phase and are out of scope for this repository.

## 1. How to see one stock (perception)

Portfolio metrics hide what a model actually does. `radar forecast` shows one symbol:

```bash
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

For a signal date it plots three paths and reports the deviation:

| Path | Meaning |
|---|---|
| Model forecast | The model's predicted closes for the next N trading days |
| Random walk (flat) | The reference close held flat — the "do nothing" baseline |
| Actual | Observed closes, once available |

Metrics: MAE, MAPE, daily direction hit rate (non-flat forecasts only), endpoint
cumulative return, endpoint return error, and the worst deviation day. A flat forecast
has no direction, so its hit rate shows `—`.

Outputs in `results/<run_id>/`: `forecast.md`, `forecast.svg`, `run.json`, `reproduce.sh`.
Open the SVG in a browser to see the chart.

## 2. Portfolio evaluation: configuration

| Item | Value |
|---|---|
| Model | `kronos small` (24.7M); `kronos base` (102.3M) available as a reference |
| Data | `data/raw/csi300.parquet`, 300 **current** constituents (baostock, forward-adjusted) |
| Range | 2023-01-03 → 2026-12-24; test windows from **2025-11-14** (after the 2025-09-09 weight release) |
| Config | `configs/kronos-csi300.yaml`: horizon 10, rebalance 10, lookback 128, top_n 25, sample_count 1 |
| Cross-sections | 27 signals × 300 symbols = 7,993 paired samples |
| Costs | 3 bp commission + 5 bp slippage + 5 bp stamp tax, plus a double-cost stress run |

## 3. Portfolio evaluation: observed results

| Strategy | Annualized net return | Net Sharpe | Max drawdown | Turnover | Net P&L |
|---|---:|---:|---:|---:|---:|
| model | +15.0% | 0.631 | 24.7% | 7.6% | +162,403 |
| momentum20 | −11.3% | −0.215 | 48.5% | 5.5% | −121,464 |
| equal_weight_hold | −1.4% | −0.156 | 8.1% | 0.08% | −14,929 |
| model (double costs) | +10.3% | 0.487 | 25.8% | 7.5% | +111,632 |

Cross-sectional skill was weak: **IC 0.014, RankIC 0.033** over 27 cross-sections.
A +15% return with near-zero IC is a **concentration signature**, not broad ranking skill.

**Measurement caveat:** these IC/RankIC values come from `sample_count=1`, i.e. one random draw
per (date, symbol). The ranking estimate carries sampling noise and should be re-measured with
`sample_count >= 10` before it is read as skill. The config now uses 10; numbers from the
single-sample run are not directly comparable.

Per-window RankIC: −0.033, 0.011, 0.022, 0.099, 0.232.

## 4. Calibration: what does Sharpe 0.63 mean on this data?

Fifty-two runs of the same pipeline with **random** predictions (`model: mock`, zero drift),
forced to the same window via `test_start`:

- Sharpe mean **−0.229**, standard deviation **0.441**, range −1.55 to +0.68.
- Kronos at 0.631 sits at **z = +1.95**, rank 3 of 53, empirical **p = 0.057** (one-sided).
- 5% threshold ≈ Sharpe 0.50; 1% threshold ≈ Sharpe 0.80.

Reading: on one year of post-release data the Sharpe standard error is about 0.44.
A strategy needs roughly Sharpe **> 0.8** before this data can separate it from noise.

## 5. Known limits

1. **Survivorship bias** — the universe is the *current* 300 constituents. Absolute
   returns are inflated; cross-sectional ranks are affected less but not zero.
2. **One year of post-release data** — at most ~27 rebalances, so the Sharpe standard
   error is ~0.44. This is a property of the data, not of any model.
3. **Benchmark mismatch** — `equal_weight_hold` is buy-and-hold while `model` and
   `momentum20` rebalance every 10 days. On a dispersed, survivorship-biased universe,
   rebalancing itself earns part of the gap. A rebalanced equal-weight baseline is
   still to be added.
4. **Forward-adjusted prices drift** — a later download of the same data differs after
   corporate actions. Runs record `data_hash`; compare it before claiming reproduction.
5. **Single-sample scoring (first run)** — each (date, symbol) was scored from one sampled
   path, so the reported IC/RankIC are single-draw estimates. The config now uses
   `sample_count: 10`; re-run before comparing numbers.

## 6. Reproduce

```bash
bash scripts/macbook_setup.sh --model all
uv run radar eval --config configs/kronos-csi300.yaml
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```
