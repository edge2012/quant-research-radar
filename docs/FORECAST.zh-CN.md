# 查看单只股票的预测

[English](FORECAST.md) | [简体中文](FORECAST.zh-CN.md)

准备好日线 Parquet 快照并安装 Kronos 本地权重后，在项目根目录运行。两个预设的标的均为 `600519.SH`，信号日均为 2026 年 9 月 1 日。[MacBook 安装指南](MACBOOK.zh-CN.md)

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

复制任一预设，即可更改标的、信号日或预测期数。`lookback` 指定模型使用的有效 OHLC 日线根数，数据截至 `as_of`（含当天）。`history` 指定基准收盘价之前在图上展示的日线根数。如果信号日没有收盘价，就使用截至该日最近一次有记录的收盘价作为基准。报告会列出基准日期。

图中的三条未来路径都从基准收盘价出发。预测按步长对齐到快照中该标的后续日期，超出该标的快照范围的日期按工作日估算。缺失的实际收盘价在图中留断点，在表中显示为横线。随机游走基线始终保持基准收盘价。

- MAE 是有实际收盘价的各步的平均绝对误差。MAPE 用 MAE 除以基准收盘价，以百分比表示。
- 逐日方向命中率比较各路径和实际走势的每日涨跌方向。第一天相对基准收盘价计算，持平也算一种方向。计算日涨跌需要前后两个收盘价。
- 终点累计收益取预测期最后一步。终点收益偏差是路径累计收益减去实际累计收益，以百分点表示。若最后一步缺少实际收盘价，实际终点收益及终点偏差均留空。
- 最大偏差日为收盘绝对误差达到最大值的首个日期。

命令会打印运行 ID。打开 `results/<run_id>/forecast.svg` 查看图表，在 `forecast.md` 中查看指标和逐日价格。同目录还包含 `run.json`、`env.txt` 和 `reproduce.sh`。在项目根目录运行 `bash results/<run_id>/reproduce.sh`，脚本会校验源码、行情和权重，再生成一次新的运行。

无需安装 Torch 即可用 `model: mock` 和 `version: v1` 跑通流程。若只把预设中的 `model` 改成 `mock`，命令也会解析为 `mock@v1`。

单次预测用来直观感知模型在所选路径上的表现，仅供观察。
