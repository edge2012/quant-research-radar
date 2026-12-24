# results/

[English](README.md) | [简体中文](README.zh-CN.md)

Each run gets a directory at `results/<run_id>/` with seven required files.

| File | Contents |
|---|---|
| `run.json` | code_sha / weights_hash / data_hash / config / env_lock_hash / hardware / timings |
| `predictions.parquet` | Raw predictions (symbol, timestamp, score) |
| `trades.parquet` | Individual fills |
| `nav.parquet` | Daily net asset value |
| `report.md` | Leaderboard row, metrics table, and sample size warning |
| `reproduce.sh` | One command to reproduce the run |
| `env.txt` | Snapshot of dependency versions |

## Commit policy

The `.gitignore` file excludes `results/*/` by default. To publish a specific run, use the following command.

```bash
git add -f results/<run_id>/
```

## Reproduction

```bash
sh results/<run_id>/reproduce.sh
```
