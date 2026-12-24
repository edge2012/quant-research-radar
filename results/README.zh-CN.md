# results/

[English](README.md) | [简体中文](README.zh-CN.md)

每次运行一个目录 `results/<run_id>/`，必须包含 7 个文件：

| 文件 | 内容 |
|---|---|
| `run.json` | code_sha / weights_hash / data_hash / config / env_lock_hash / hardware / timings |
| `predictions.parquet` | 原始预测（symbol, timestamp, score） |
| `trades.parquet` | 逐笔成交 |
| `nav.parquet` | 每日净值 |
| `report.md` | 榜单行 + 指标表 + 样本量警示 |
| `reproduce.sh` | 一条命令复现本次运行 |
| `env.txt` | 环境冻结（依赖版本） |

## 提交策略

默认不提交单次运行（`.gitignore` 已忽略 `results/*/`）。要发布某次结果：

```bash
git add -f results/<run_id>/
```

## 复现

```bash
sh results/<run_id>/reproduce.sh
```
