# See a single-stock forecast

[English](FORECAST.md) | [简体中文](FORECAST.zh-CN.md)

Run from the project root after preparing the daily Parquet snapshot and installing local Kronos weights. The presets use `600519.SH` and the September 1, 2026 signal date. [MacBook setup](MACBOOK.md)

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

Copy either preset to select a symbol, signal date, or horizon. `lookback` sets the number of valid OHLC bars through `as_of` that the model receives. `history` sets the number of earlier bars displayed before the reference close. If the snapshot has no close on the signal date, the latest observed close through that date anchors the comparison. The report includes the reference date.

`sample_count` sets how many paths the model samples; Kronos returns their mean, so a larger value shows the model's expected path rather than one random draw. The presets use 50. With 1 the line is a single sample and looks jagged; the command prints a warning in that case.

The chart begins each future path at the reference close and aligns the model's forecast steps with the symbol's subsequent dates in the snapshot. Dates extending beyond the symbol's snapshot use weekday estimates. Missing actual closes appear as gaps in the chart and dashes in the table. The random-walk baseline holds the reference close constant.

- MAE averages absolute close-price errors over steps with observations. MAPE divides that MAE by the reference close and expresses it as a percentage.
- Direction hit rate compares each path's daily move with the actual move. The first move starts at the reference close. A forecast step that does not move has no direction and is skipped; steps with a missing close are also skipped.
- Endpoint cumulative return uses the final forecast step. Endpoint error subtracts the actual cumulative return from the path return in percentage points. The actual endpoint return and endpoint errors are blank if the final actual close is missing.
- Maximum deviation shows the first date with the largest absolute close-price error.

The command prints a run ID. Open `results/<run_id>/forecast.svg` for the chart and `forecast.md` for the metrics and daily prices. The same directory holds `run.json`, `env.txt`, and `reproduce.sh`. From the project root, run `bash results/<run_id>/reproduce.sh` to verify the source, data, and input weights and generate a new run.

To exercise the same CLI without Torch, use `model: mock` and `version: v1`. A preset with only `model` changed to `mock` also resolves to `mock@v1`.

A single forecast shows how the model behaved on the selected path. Use it for visual inspection only.
