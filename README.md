# quant-research-radar

We record [what a model’s authors claim](docs/KRONOS-SCOPE.md), test one use at its [specified settings](docs/trials/panel-4market-forecast.md) against the simplest available baselines, and publish [the number that decides](docs/FINDINGS.md). [简体中文](README.zh-CN.md)

## The result

**For endpoint returns, predicting no change beat `kronos@small` by 4.65 percentage points of mean absolute error.** Across [1,875 forecasts](docs/trials/panel-4market-forecast-results.md), predicted and realised returns show little linear relationship (pooled r = −0.019).

We measured volatility and path rank correlation on the averaged path. Neither score is comparable to the authors’ per-sample results.

| Use | Baseline | Pooled gain (t) | Floor F | Status |
|---|---|---:|---:|---|
| Endpoint return | No change | −4.65pp (−9.35) | 0.43625pp | worse than baseline |
| Volatility of the averaged path | Trailing 20 sessions | −1.56pp (−9.49) | 0.09723pp | not comparable |
| Rank correlation of the averaged path | Constant drift | −0.025 RankIC (−0.67) | 0.05907 | not comparable |

*`not comparable` marks measurements of our pipeline. Neither row tests the authors’ claims.*

![Predicted versus realised returns by market. Points cluster around zero with little alignment along the diagonal.](figures/panel-endpoint.svg)

*[Exploratory panel](docs/trials/panel-4market-forecast-results.md) · `kronos@small` · 90 daily bars → 10 sessions · mean of 50 sampled paths · out-of-sample signals 2024-07-01 to 2026-12-08. Each dot is one security on one date. The diagonal marks an exact forecast.*

*[Volatility scatter](figures/panel-volatility.svg) · computed on the averaged path; the authors score per sample, so this is not their volatility metric.*

## How to read a verdict

- **Gain** is baseline error minus pipeline error in percentage points (pp), or pipeline minus baseline for path RankIC and net returns. [Definitions](docs/trials/panel-4market-forecast.md)
- **F** is the registered minimum effect magnitude. Compare unrounded gains with ±F. [Floor and power](docs/POWER.md)
- **Status** for comparable forecasts is `clears floor` at ≥ F, `worse than baseline` at ≤ −F, or `inside floor` between them. Use `cannot determine` for insufficient evidence under the [portfolio rule](docs/trials/a-share-ranking-results.md).

## Method

1. Record the authors’ claims and their limits.
2. Freeze one use, its settings, baselines and thresholds.
3. Check power and pair outcomes on the same dates.
4. Score each forecast separately. Use net returns for portfolio decisions.
5. Preserve the verdict before tuning. [Full intake procedure](docs/MODEL-INTAKE.md)

## Verdicts

[Copy a receipt](docs/FINDINGS.md) · [Four-market forecasts](docs/trials/panel-4market-forecast-results.md) · [Monthly A-share selection](docs/trials/a-share-ranking-results.md)

| Date | Model & weights | Use vs baseline | Gain / floor F | Status | Receipt |
|---|---|---|---|---|---|
| 2026-12-26 | `kronos@small` | Endpoint vs no change | −4.65 / 0.43625 pp · t −9.35 | worse than baseline | [Endpoint](docs/FINDINGS.md#endpoint) |
| 2026-12-26 | `kronos@small` | Volatility vs trailing 20 | −1.56 / 0.09723 pp · t −9.49 | not comparable | [Volatility](docs/FINDINGS.md#volatility) |
| 2026-12-26 | `kronos@small` | Path vs constant drift | −0.025 / 0.05907 RankIC · t −0.67 | not comparable | [Path](docs/FINDINGS.md#path) |
| 2026-12-25 | `kronos@small` | A-share top 20 vs full pool | −0.36 / 0.4077 pp net · t −0.66 · 11/30 positive | cannot determine | [Ranking](docs/FINDINGS.md#ranking) |

## Reproduce

From the repository root, use the [pinned Kronos setup](docs/MACBOOK.md) and local [Parquet snapshots](docs/BATCH.md). The [A-share config](configs/panel-a-share.yaml) requires `data/raw/csi300.parquet`. Weights and market snapshots are excluded from Git. These commands assume the default results directory.

```sh
. .venv/bin/activate
set -e
mkdir -p results/panel
a=$(radar batch --config configs/panel-a-share.yaml)
cp "results/$a/batch.csv" results/panel/a-share.csv
hk=$(radar batch --config configs/panel-hk.yaml)
cp "results/$hk/batch.csv" results/panel/hk.csv
us=$(radar batch --config configs/panel-us.yaml)
cp "results/$us/batch.csv" results/panel/us.csv
crypto=$(radar batch --config configs/panel-crypto.yaml)
cp "results/$crypto/batch.csv" results/panel/crypto.csv
radar panel --inputs results/panel/a-share.csv results/panel/hk.csv \
  results/panel/us.csv results/panel/crypto.csv --out results/panel/scorecard.md
python scripts/plot_panel_scatter.py results/panel
```

The [scorecard](src/radar/panel.py) and [figures](scripts/plot_panel_scatter.py) use the same CSVs. See the [results](docs/trials/panel-4market-forecast-results.md) for the month-clustered t calculation and limits on replaying sampled paths.

## What we do not do

- No leaderboard across uses.
- No accepting or rejecting a model as a whole.
- No changing thresholds after seeing a result.
- No substituting a forecast metric for money earned after costs.

## Layout

- [FINDINGS](docs/FINDINGS.md) lists verdicts and receipts.
- [POWER](docs/POWER.md) derives the detection floor and simulates it.
- [MODEL-INTAKE](docs/MODEL-INTAKE.md) describes the procedure.
- [METHODOLOGY](METHODOLOGY.md) covers walk-forward evaluation and costs.
- [docs/trials/](docs/trials/) pairs registrations with results.
- [figures/](figures/) contains the panel plots.
- [scripts/](scripts/) prepares inputs and renders figures.
- [configs/](configs/) fixes settings and universes.
- [registry/](registry/) identifies model versions.
- [models/](models/README.md) defines the adapter contract.
- [src/radar/](src/radar/) implements scoring, evaluation and serving.
- `data/raw/` holds local snapshots.
- `results/` holds run artifacts.
- [tests/](tests/) checks the pipeline.

## Why this repository exists

A [path score](docs/trials/panel-4market-forecast.md) measures whether prices move in the predicted order. A [portfolio trial](docs/trials/a-share-ranking.md) asks whether holding the selected names earns more after costs. Each needs its own comparison.

## Inclusion criteria

Screen historical-price forecasting models for public code, weights, a research-compatible licence, a paper or technical report, local execution on Apple Silicon and usable data without obvious look-ahead. [Licence, hardware and activity criteria](https://github.com/edge2012/quant-research-radar/blob/f3b7786b9cc80544d02d648f364fd5e22bbddf40/README.md#inclusion-criteria) · [Evidence example](docs/KRONOS-EVIDENCE.md)

## Candidate maintenance

Track weights in the [registry](registry/models.yaml) and evaluate each use through [model intake](docs/MODEL-INTAKE.md).

## Disclaimer

For research only. This is not investment advice. Check redistribution rights before sharing data.

## Running the service

```sh
uv venv
. .venv/bin/activate
uv pip install -e .
radar serve
```

Open [local API docs](http://127.0.0.1:8000/docs) for [endpoints and request formats](src/radar/serving/api.py).

## See a forecast

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
```

Open `results/<run_id>/forecast.svg`. [Forecast guide](docs/FORECAST.md)

## Reproduction

```sh
run_id=$(radar eval --config configs/mock.yaml)
bash "results/$run_id/reproduce.sh"
```

Keep the source, local data, weights and environment recorded in [run artifacts](src/radar/artifacts.py).

## Fine-tuning

Run `radar finetune --config finetune.yaml` with a local [training configuration](src/radar/config.py). Evaluate the new version only after its training window. [Rules for fresh trials](docs/MODEL-INTAKE.md)
