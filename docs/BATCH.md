# Compare forecasts across a market universe

[English](BATCH.md) | [简体中文](BATCH.zh-CN.md)

Run from the project root with the local Parquet snapshots and Kronos weights in place. Each preset uses September 1, 2026 as the signal date, a 10-step horizon, and 50 samples.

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
uv run radar batch --config configs/batch-hk.yaml
uv run radar batch --config configs/batch-us.yaml
uv run radar batch --config configs/batch-crypto.yaml
```

Copy a preset to change the signal date or model settings. The `universe` path selects the market and the ordered list of symbols in `configs/universes/`. Each entry supplies its symbol, display name, and type. Types define the groups in the aggregate table. The universe and dataset paths are relative to the project root. Set `model: mock` to try a run without Torch.

The command prints a run ID. Open `results/<run_id>/batch.md` for the per-symbol table, cross-section, aggregates, verdict, and skip reasons. `batch.csv` contains the scored rows, and `charts/` contains an SVG for each scored symbol. Use `bash results/<run_id>/reproduce.sh` to verify the recorded inputs and rerun the batch.

A symbol needs `lookback` valid OHLC bars through the signal date, at least two observed closes after it, and an observed close within the forecast horizon. The same [single-symbol forecast](FORECAST.md) aligns steps to each symbol’s snapshot dates. MAE uses available closes. A negative ΔMAE means the model had lower MAE than the flat baseline. ΔMAE is unavailable when the flat MAE is zero. The endpoint uses the final forecast step, so its actual return and error are unavailable if that close is missing.

The cross-section reports Spearman rank IC and its approximate p-value using symbols with both endpoint returns. It also reports median predicted and realised returns, their difference in percentage points, and MAE performance against a constant drift ending at the median predicted return. Beating a flat baseline can be produced by a single tilt shared across symbols. Rank IC and the constant-drift comparison test whether the model's forecasts contain cross-sectional information. Repeat across several signal dates before citing the result.
