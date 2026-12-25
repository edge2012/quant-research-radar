# Running Kronos small on a MacBook Pro

[English](MACBOOK.md) | [简体中文](MACBOOK.zh-CN.md)

## 1. Prerequisites

Use a MacBook Pro with an M5 Pro and 48 GB of unified memory, running a version of macOS that supports PyTorch MPS. In the local terminal, check that `uname -m` returns `arm64`. Allow at least 10 GB of disk space for the Python environment, download caches, weights, and artifacts, plus space for real market data. The initial setup requires access to GitHub, Python package repositories, and Hugging Face.

You need Git, uv, and Python 3.11 or later. Install Git with the Xcode Command Line Tools. With Homebrew, run `brew install uv python@3.11`. Confirm that `git --version`, `uv --version`, and `python3.11 --version` return version information.

## 2. Clone the repository

The repository is public and requires no GitHub key to clone.

```bash
git clone https://github.com/edge2012/quant-research-radar
cd quant-research-radar
```

Run the remaining commands from the project root.

## 3. Install the source, dependencies, and weights

```bash
bash scripts/macbook_setup.sh
```

> **Installation paths.** The setup writes environment files, upstream source, weights, and the Hugging Face cache under the project in `.venv/`, `vendor/kronos/`, `weights/`, and `.hf_home/`, respectively. The system Python and global site-packages stay untouched. Remove these directories to remove the project-local installation. Use `uv cache clean` to clear uv's shared package cache.

The script prepares the upstream source in `vendor/kronos/`, installs dependencies with `uv sync --extra model`, and downloads the pinned model snapshots into `weights/Kronos-small/` and `weights/Kronos-base/` and the shared tokenizer into `weights/Kronos-Tokenizer-base/`. Each snapshot contains `config.json` and `model.safetensors`. Evaluation loads these files locally. The script checks for the default market data file and prints data preparation instructions.

## 4. Prepare data

### Use real market data from your system

Place the daily Parquet file at `data/raw/csi300.parquet`. Cover the symbols and walk-forward windows in `configs/kronos-small.yaml`. To evaluate a subset of symbols, edit `symbols` in the YAML to match the export, for example `600000.SH` or `000001.SZ`.

| Field | Requirement |
| --- | --- |
| `timestamp`, `symbol` | A date or a timestamp that can be parsed as a date, and a security code string. Use one row per symbol per day and keep leading zeroes and exchange suffixes. |
| `open`, `high`, `low`, `close` | Unadjusted daily prices. Use finite positive values and leave missing bars blank. |
| `amount` | Daily traded value. Evaluation requires this column and valid values are finite and nonnegative. |
| `in_universe`, `suspended`, `limit_up`, `limit_down` | Non-null booleans for membership, suspensions, and upper and lower price limits as known on that date. |
| `volume`, `delisted`, `dividend`, `settlement` | Optional. Trade volume, delisting settlement flag, cash dividend per share, and settlement amount per share, respectively. |

The default walk-forward window uses 504 trading days for training and 63 for validation before testing. The registered cutoff for the frozen snapshot is 2025-09-09, and testing must start after that date. The default windows and 6-period forecast require at least 574 trading days to produce a test signal that can settle. Keep enough history and include actual trading days and delisting events in the export.

### Run a smoke test with sample data

The sample contains the 10 configured symbols, each with 850 simulated trading days, for a total of 8,500 rows. Use this sample only for smoke tests. It cannot support model or investment conclusions. The commands below create a separate sample configuration and issue a signal every 63 trading days to shorten the run.

```bash
uv run python scripts/make_sample_data.py
sed 's|^dataset_path:.*|dataset_path: data/raw/csi300_sample.parquet|' \
  configs/kronos-small.yaml > data/raw/kronos-smoke.yaml
printf '\nrebalance_every: 63\n' >> data/raw/kronos-smoke.yaml
uv run radar eval --config data/raw/kronos-smoke.yaml
```

## 5. Evaluate with real market data

```bash
uv run radar eval --config configs/kronos-small.yaml
```

The command prints a `run_id` on success. With `device: auto`, the adapter uses MPS when available and CPU otherwise. Kronos uses the latest `lookback` valid daily bars to predict close prices for the next `horizon` periods. The adapter generates forecast timestamps on weekdays, and evaluation maps forecast steps to trading days in the market data. Model scores use the predicted close-price path. Realized return labels and order execution use open prices.

## 6. Inspect the seven artifacts

Open `results/<run_id>/report.md` and check window coverage, signals, and sample sizes before comparing the model, baselines, and cost stress scenarios.

| File | Contents |
| --- | --- |
| `report.md` | Evaluation report and metrics |
| `run.json` | Parameters, source and input hashes, environment information, and timings |
| `predictions.parquet` | Predicted price paths by symbol, signal date, and forecast step |
| `trades.parquet` | Fills and transaction costs |
| `nav.parquet` | Daily net asset value for the strategy and baselines |
| `env.txt` | Dependency versions for the run environment |
| `reproduce.sh` | Reruns the experiment using `run.json` from the same directory |

On a machine with the model environment and the same source, data, and weights, rerun with `bash results/<run_id>/reproduce.sh`. Keep the `vendor/kronos/` checkout used for the run.

## 7. Transfer results from the Mac to the server

Replace only `<run_id>` on the first line with the actual run ID. The commands create the server directory and upload all seven files.

```bash
run_id='<run_id>'
key="$HOME/Workspace/agent/server/agent.pem"
local_run="$PWD/results/$run_id"
remote_run="/home/ubuntu/quant-research-radar/results/$run_id"

ssh -i "$key" ubuntu@124.223.83.236 "mkdir -p '$remote_run'"
scp -i "$key" "$local_run/"* "ubuntu@124.223.83.236:$remote_run/"
```

Use absolute paths for SCP arguments. The shell leaves `~` unexpanded inside quoted local paths. Use `"$HOME/…"` for the key and `"$PWD/…"` for the artifact directory. Keep double quotes around paths containing spaces and place the `*` wildcard outside the quotes.

## 8. MPS behavior

- Some PyTorch operations may lack MPS support. If device initialization or inference fails, the adapter prints one warning, moves the model and tokenizer to CPU, and continues predicting on CPU.
- The first run includes MPS compilation and warm-up. Run the sample once, then measure again with the same configuration.
- Larger `sample_count` values typically slow sampling and increase memory use. Start with the YAML default of `sample_count: 1` and compare with `8` once the pipeline is stable.
- 48 GB of unified memory is sufficient for the default serial Kronos small evaluation. If you add parallelism, increase the batch size or `lookback` gradually and avoid maximizing `lookback × batch size` at once. The current evaluation processes one symbol per call, with a batch size of 1.

## 9. When to stop a run

Stop the evaluation if it runs out of memory (OOM), produces NaN, or yields no valid predictions. Reduce the batch size to 1 (the current evaluation default), restore `sample_count` to 1, and shorten `lookback` if needed. You can also set `device: cpu` in the YAML and retry with the sample data. If predictions are still empty, check symbol coverage, data length, suspension flags, and valid OHLC values before rerunning the evaluation. Confirm that the run produces finite positive prices and a nonempty predictions file before examining strategy metrics.

## 10. Inspect a single-stock forecast

With `data/raw/csi300.parquet` in place, run either preset. Each uses the same symbol, signal date, and horizon.

```bash
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

Open `results/<run_id>/forecast.svg` and `forecast.md` to view the forecast, observed closes, and flat random-walk baseline. The run directory includes the manifest and replay script. [Forecast guide](FORECAST.md)
