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

Always start these with `uv run` (or `.venv/bin/python`): a bare `python` is missing on many macOS setups. A successful fetch writes `data/raw/<universe>.parquet` plus a manifest with the source, row counts, failures, and a SHA-256. Matching SHA-256 across machines means the same bytes were fetched.
Each snapshot carries daily OHLCVA bars (open, high, low, close, volume, and amount).
If the `volume` column is missing or contains zero finite values, the fetcher reports the market and source and exits before writing the snapshot or manifest. Any existing files are preserved. On success, the fetcher reports the count of non-finite volume values and preserves individual missing volumes as `NaN`.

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

With `signal: endpoint` (the default), rank by `100 * (F[H] / P - 1)`, where `P` is the reference close and `F[H]` is the final forecast close. This is the paper's return forecasting formula. The actual signal uses the final observed close. This mode keeps the existing CSV and Markdown formats.

With `signal: mean`, rank by `100 * (mean(F[1..H]) / P - 1)`. This is the formula the paper's investment simulation ranks by. The actual signal applies the same formula to the observed closes and is blank unless all `H` closes are available. The symbol can still contribute to path MAE. The CSV includes configured signal returns and error alongside endpoint diagnostics. The single-date report compares both signals for the model and trailing drift. The daily and pooled sweep statistics use the configured signal.

A symbol needs `lookback` valid OHLC bars through the signal date, at least two observed closes after it, and an observed close within the forecast horizon. The same [single-symbol forecast](FORECAST.md) aligns steps to each symbol’s snapshot dates. MAE uses available closes. A negative ΔMAE means the model had lower MAE than the flat baseline. ΔMAE is unavailable when the flat MAE is zero. The endpoint uses the final forecast step, so its actual return and error are unavailable if that close is missing.

The trailing-drift baseline uses the last `trailing` available closes at or before each signal date for each symbol. The default is 20 and the minimum is 2. With `n` closes the daily drift is `r = (last_close / first_close) ** (1 / (n - 1)) - 1`. At forecast step `s` the baseline price is `anchor * (1 + r) ** s`, using the model's reference close as the anchor. Fewer than `trailing` closes leave the drift fields blank while the symbol can still be scored against the other baselines.

The CSV includes the trailing-drift MAE, the model's percentage MAE difference relative to drift, whether the model had strictly lower MAE, and the drift path's cumulative endpoint return in percent. In mean mode the CSV also includes `drift_signal_pct`, computed from the average of the drift path. The percentage MAE difference is blank when drift MAE is zero or unavailable.

The cross-section uses Spearman rank IC and approximate Fisher-z p-values. For each signal, model and drift IC use the same symbols with model, drift, and observed signals available. The report also gives median predicted and realised signals, their difference in percentage points, and MAE performance against a constant drift ending at that date's median predicted endpoint return. The sweep's **Per date** table shows the number of scored symbols and the count and share beating each baseline. The drift share uses the symbols with a drift MAE comparison.

The **Pooled** tables report the mean and sample standard deviation of daily ICs and the share of positive dates for each source. The exact two-sided binomial sign test uses a 50% null probability of a positive IC on independent dates. An IC of zero counts as nonpositive. The paired comparison uses dates with both ICs defined and counts the dates when model IC is strictly higher. Ties stay in the denominator and count against a model win. The verdict requires at least three defined model ICs before interpreting the model's sign test and summarizes level bias and baseline win shares across dates where those measures are available.

`min_ic` is the minimum absolute average rank IC for the sweep report to call an ordering signal material. It defaults to `0.02` and must be nonnegative. The verdict calls the ordering positive or inverted when the sign test gives `p < 0.05` and the absolute mean IC strictly exceeds `min_ic`. Set `min_ic: 0` to apply the sign-test verdict to any nonzero mean IC. The materiality line counts the dates whose absolute IC exceeds the threshold, out of all dates with a defined model IC. The verdict's symbol count includes distinct symbols used to compute those ICs.

The sweep verdict reports how many paired dates had a higher model rank IC than the trailing drift rank IC, along with the sign-test p-value. A single signal date shows how the orderings compare in one market window. Several well-spaced dates are needed to assess how consistently one ordering has a higher rank IC.
