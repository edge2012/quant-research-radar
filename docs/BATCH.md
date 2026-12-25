# Compare forecasts across a market universe

[English](BATCH.md) | [简体中文](BATCH.zh-CN.md)

Run from the project root with the local Parquet snapshots and Kronos weights in place. The single-date presets use September 1, 2026. The A-share sweep covers six monthly signal dates from February through July 2026. All presets use a 10-step horizon and 50 samples.

Snapshots are not committed. Fetch them once with `scripts/fetch_universe.py`; each source is reachable without a proxy except OKX:

```sh
uv run --with baostock python scripts/fetch_universe.py --universe configs/universes/a_share.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/hk.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/us.yaml
HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890 \
  uv run python scripts/fetch_universe.py --universe configs/universes/crypto.yaml
```

Always start these with `uv run` (or `.venv/bin/python`): a bare `python` is missing on many macOS setups. Every run writes `data/raw/<universe>.parquet` plus a manifest with the source, row counts, failures, and a SHA-256. Matching SHA-256 across machines means the same bytes were fetched.

```sh
uv run radar batch --config configs/batch-a-share.yaml
uv run radar batch --config configs/batch-a-share-sweep.yaml
uv run radar batch --config configs/batch-hk.yaml
uv run radar batch --config configs/batch-us.yaml
uv run radar batch --config configs/batch-crypto.yaml
```

Copy a preset to change the signal date or model settings. The `universe` path selects the market and the ordered list of symbols in `configs/universes/`. Each entry supplies its symbol, display name, and type. Types define the groups in the aggregate table. The universe and dataset paths are relative to the project root. Set `model: mock` to try a run without Torch.

Set exactly one of `as_of` for a single signal date or `as_of_list` for a sweep of at least two distinct signal dates. Use ISO dates, quoted or unquoted. The sweep uses the list order and reads the snapshot and loads the adapter once. Consecutive list entries fewer than 20 calendar days apart trigger a warning because overlapping outcome windows can inflate agreement across dates.

The command prints a run ID. Open `results/<run_id>/batch.md` for the tables, verdict, and skip reasons. A single-date report shows the per-symbol and cross-section tables. A sweep shows **Per date** and **Pooled** tables and combines all scored date-symbol pairs in the group aggregates. Both modes write one row per scored date and symbol in `batch.csv`, with `date` as the first column. Single-date charts use `charts/<symbol>.svg`. Sweep charts use `charts/<date>/<symbol>.svg`. Use `bash results/<run_id>/reproduce.sh` to verify the recorded inputs and rerun the batch.

A symbol needs `lookback` valid OHLC bars through the signal date, at least two observed closes after it, and an observed close within the forecast horizon. The same [single-symbol forecast](FORECAST.md) aligns steps to each symbol’s snapshot dates. MAE uses available closes. A negative ΔMAE means the model had lower MAE than the flat baseline. ΔMAE is unavailable when the flat MAE is zero. The endpoint uses the final forecast step, so its actual return and error are unavailable if that close is missing.

Each cross-section reports Spearman rank IC and its approximate Fisher-z p-value using symbols with both endpoint returns. It also reports median predicted and realised returns, their difference in percentage points, and MAE performance against a constant drift ending at that date's median predicted return. The sweep's **Per date** table shows the number of scored symbols and the count and share beating each baseline.

The **Pooled** table reports the mean and sample standard deviation of the daily ICs, the number of positive dates, and the median daily level bias for dates with a defined IC. The exact two-sided binomial sign test compares the count of dates with IC above zero with what would be expected if independent dates each had a 50% chance of a positive IC. An IC of zero counts as nonpositive. The notes list dates with undefined ICs. The verdict requires at least three defined ICs before interpreting the sign test and summarizes level bias and baseline win shares across dates where those measures are available.

A single signal date can show how the model ranked symbols for one market window. It cannot establish that the ranking holds across dates, and a shared forecast tilt can beat the flat baseline without ranking the symbols. Use several well-spaced dates and the constant-drift comparison before drawing a conclusion.
