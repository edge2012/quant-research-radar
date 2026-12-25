# quant-research-radar

[English](README.md) | [简体中文](README.zh-CN.md)

> A quantitative research tracker that scans new papers, models, and widely read articles. Models earn a leaderboard entry through evaluation.

This repository evaluates advances in quantitative models under a common protocol to identify which models are usable. Every listed model is run and evaluated with transaction costs. The evaluations are for research and do not constitute investment advice.

## Why this repository exists

Papers often report RankIC without transaction costs, and demo performance may differ from live performance.

> **Does the model still make money in walk-forward evaluation after transaction costs?**

## Leaderboard

| Model | Version | Paper | Dataset | IC | RankIC | Net Sharpe | Maximum drawdown | Turnover | Finding | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| [Kronos](https://github.com/shiyu-coder/Kronos) | small 24.7M | [arXiv](https://arxiv.org/abs/2508.02739) | CSI 300 daily data | Pending | Pending | Pending | Pending | Pending | — | Pending |

State the finding in plain language, for example, “The paper reports +93% RankIC. After costs, net Sharpe is −0.3, so the model is unsuitable.”

## Inclusion criteria

Models must meet all of the following criteria.

| Dimension | Criteria |
|---|---|
| Task | Financial time-series forecasting from historical prices to future prices, returns, or direction |
| Availability | Source code and public weights |
| License | MIT, Apache-2.0, BSD, or GPL (research track for GPL) |
| Local execution | ≤ 2B parameters and able to run inference or LoRA fine-tuning on Apple Silicon with 48 GB of memory |
| Publication | Public paper or technical report covering the method, data, and quantitative results |
| Data | Available evaluation dataset with no obvious look-ahead |
| Activity | Commit count over the last 90 days. Inactivity is flagged and does not affect eligibility. |

Models without weights, closed API-only models, models that require a cluster, and marketing claims without implementations are excluded.

## Evaluation methodology

See [METHODOLOGY.md](METHODOLOGY.md) for the walk-forward protocol, transaction costs, suspension and price-limit constraints, and comparison against two baselines.

## Candidate maintenance

An internal process screens candidates. Models must meet the inclusion criteria and complete evaluation to appear on the leaderboard and in `registry/`.

## Repository layout

- `docs/` includes the [model intake procedure](docs/MODEL-INTAKE.md), the [Kronos scope summary](docs/KRONOS-SCOPE.md), the [A-share ranking trial results](docs/trials/a-share-ranking-results.md), and the [four-market forecast results](docs/trials/panel-4market-forecast-results.md).
- `registry/` holds admission records and evidence for each weights version.
- `models/` documents the shared input and output contract for model adapters.
- `eval/` covers windows, order execution, costs, and metrics.
- `data/` holds data snapshots and checksums.
- `configs/` holds frozen experiment configurations.
- `results/` holds predictions, orders, net asset values, and reports by run ID.
- `tests/` covers leakage, delistings, and order execution regressions.

## Disclaimer

For research and evaluation only. The results do not constitute investment advice. Verify permissions separately before redistributing data.

## Running the service

Create a Python 3.11 environment in the project root and install the core dependencies.

```sh
uv venv
. .venv/bin/activate
uv pip install -e .
radar serve
```

The service listens on `127.0.0.1:8000` by default. Agents can call the following endpoints. The API definitions are available at `/docs`.

```sh
curl http://127.0.0.1:8000/v1/models
curl -X POST http://127.0.0.1:8000/v1/predict \
  -H 'Content-Type: application/json' \
  -d '{"model":"mock","version":"v1","symbols":["600000.SH","000001.SZ"],"timeframe":"1d","lookback":128,"horizon":6}'
```

`GET /v1/health` reports service liveness and the number of registered model versions. `POST /v1/predict` returns a `run_id`, future price paths, and input hashes, and writes artifacts to the results directory. Mock uses fixed-seed synthetic daily bars by default. Set `RADAR_DATASET_PATH` to a server-side market data snapshot. Use `RADAR_PROJECT_ROOT` and `RADAR_RESULTS_DIR` to set the project and results directories.

Deploy one service process per results directory for the asynchronous fine-tuning queue. For access from another host, run `radar serve --host 0.0.0.0` and provide access through a controlled network. `radar scan` checks the local registry, published fine-tuned versions, and weight files.

Kronos small uses local upstream source code and frozen model and tokenizer snapshots. See the [MacBook guide](docs/MACBOOK.md) for setup, sample data, evaluation, and result transfer.

## See a forecast

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
```

Open `results/<run_id>/forecast.svg` to see the model forecast, realized closes, and flat random-walk baseline alongside the price history. `forecast.md` shows daily closes and deviations. `run.json` records the inputs for `reproduce.sh`.

Use the comparison to see how a model behaved on one selected path. [Forecast guide and base preset](docs/FORECAST.md)

## Reproduction

```sh
radar eval --config configs/mock.yaml
./results/<run_id>/reproduce.sh
```

Run these commands from the project root in the activated environment. Replace `<run_id>` with the ID printed by the first command. The script reads `run.json` from the same directory, validates the source, data, and input weights, and writes a new run directory. Use the original source code, local market data, and weights, and restore dependency versions from `env.txt`. The manifest records the Git commit, the hash of the source used for the run, the environment file hash, the device, and timings. Keep a copy of the source for runs made with uncommitted changes. Walk-forward evaluation uses frozen weights, and training and validation keep samples whose labels settle within their respective windows. Predictions, orders, and daily net asset values are stored in Parquet. The `report.md` file summarizes the leaderboard, baselines, stress scenarios, and sample sizes.

Market data snapshots use daily Parquet. Each row is uniquely identified by `symbol` and `timestamp` and contains unadjusted `open`, `high`, `low`, and `close` prices. Evaluation also requires daily traded value in `amount` and boolean fields `in_universe`, `suspended`, `limit_up`, and `limit_down`. Record membership and trading status as known on each date. Cash dividends (`dividend`) and delisting settlements (`settlement`) are per-share amounts. The `delisted` flag marks the settlement date. Omitted dividends default to zero. Missing delisting settlements are booked at zero and counted. The trading calendar is the union of market data dates for the requested symbols. The snapshot must cover the target market's trading dates and delisting events. The portfolio only covers configured symbols. The sample YAML uses ten stocks for a pipeline check, with Mock selecting the top three each time.

## Fine-tuning

Prepare local daily market data in Parquet and the following YAML, then run `radar finetune --config finetune.yaml`. Mock fits drift and volatility from historical log returns computed per symbol.

```yaml
model: mock
version: v1
dataset_path: data/raw/training.parquet
config:
  device: cpu
  seed: 42
  min_volatility: 0.0001
```

Send the same fields as JSON to `POST /v1/finetune` to use the HTTP API. The server resolves the data path, which must be under `RADAR_DATA_ROOT`. It defaults to the project's `data/` directory. The service returns a `job_id`. Poll `GET /v1/jobs/{job_id}` for the status (`queued`, `running`, `succeeded`, or `failed`), progress, run ID, and error details. A service restart marks unfinished jobs as failed. These jobs can be resubmitted.

After completion, `results/<run_id>/` contains the seven standard files and `weights/mock.json`. Fine-tuning results record the training sample count, parameters, and weights checksum. The predictions, trades, and net asset value tables are empty for training runs. The new weights appear as `mock@<run_id>` in `/v1/models`. Use the run ID as the `version` in a prediction request. Any evaluation of that version must start testing after the last date in its training data.
