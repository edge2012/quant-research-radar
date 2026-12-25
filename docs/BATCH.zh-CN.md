# 比较同一市场中多个标的的预测

[English](BATCH.md) | [简体中文](BATCH.zh-CN.md)

准备好本地 Parquet 快照和 Kronos 权重后，在项目根目录运行。每个预设的信号日均为 2026 年 9 月 1 日，预测 10 步，采样 50 条路径。

快照不入库，首次使用时用 `scripts/fetch_universe.py` 采集。除 OKX 外，各数据源都可直连：

```sh
uv run --with baostock python scripts/fetch_universe.py --universe configs/universes/a_share.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/hk.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/us.yaml
HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890 \
  uv run python scripts/fetch_universe.py --universe configs/universes/crypto.yaml
```

这些命令必须以 `uv run`（或 `.venv/bin/python`）开头：不少 macOS 环境没有裸 `python`。每次采集会写出 `data/raw/<universe>.parquet`，并附带一份记录数据源、行数、失败标的和 SHA-256 的清单。两台机器得到相同的 SHA-256，说明采到的是同一份字节。

```sh
uv run radar batch --config configs/batch-a-share.yaml
uv run radar batch --config configs/batch-hk.yaml
uv run radar batch --config configs/batch-us.yaml
uv run radar batch --config configs/batch-crypto.yaml
```

复制预设即可修改信号日或模型设置。`universe` 指向 `configs/universes/` 中的标的池文件，其中指定市场和标的顺序。每个条目包含标的代码、显示名称和类型，汇总表按类型分组。标的池和数据集的相对路径均以项目根目录为基准。若要在没有 Torch 的环境中试跑，请设置 `model: mock`。

命令会打印运行 ID。打开 `results/<run_id>/batch.md` 查看逐标的结果、横截面分析、汇总、结论和跳过原因。`batch.csv` 只包含已评分的标的，`charts/` 为每个已评分标的保存一张 SVG。运行 `bash results/<run_id>/reproduce.sh` 可验证记录的输入并重新运行批量预测。

每个标的需要截至信号日（含当天）的 `lookback` 根有效 OHLC 日线，信号日之后至少要有两个实际收盘价，且预测范围内至少要有一个实际收盘价。[单标的预测](FORECAST.zh-CN.md)使用同样的逻辑，按快照中各标的的日期对齐预测步。MAE 只使用有实际收盘价的预测步。ΔMAE 为负表示模型的 MAE 低于持平基准。基准 MAE 为零时，ΔMAE 无法计算。期末指标使用最后一个预测步，缺少该日收盘价时，实际期末收益率和期末误差无法计算。

横截面分析使用同时具有预测和实际期末收益率的标的计算 Spearman 秩相关系数（Rank IC）及其近似 p 值，并报告预测与实际期末收益率的中位数、两者的差值（百分点），以及模型相对于恒定漂移基准的 MAE 表现。恒定漂移基准的期末收益率等于预测收益率的中位数。对所有标的施加同一个方向和幅度的偏移，也可能击败持平基准。Rank IC 和恒定漂移对照用于检验模型预测是否包含横截面信息。引用结果前，请使用多个信号日重复评估。
