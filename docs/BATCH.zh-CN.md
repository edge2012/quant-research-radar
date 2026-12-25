# 比较同一市场中多个标的的预测

[English](BATCH.md) | [简体中文](BATCH.zh-CN.md)

准备好本地 Parquet 快照和 Kronos 权重后，在项目根目录运行。单日预设的信号日为 2026 年 9 月 1 日。A 股多日期预设涵盖 2026 年 2 月至 7 月的六个信号日。所有预设均预测 10 步，采样 50 条路径。

快照不入库，首次使用时用 `scripts/fetch_universe.py` 采集。除 OKX 外，各数据源都可直连：

```sh
uv run --with baostock python scripts/fetch_universe.py --universe configs/universes/a_share.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/hk.yaml
uv run python scripts/fetch_universe.py --universe configs/universes/us.yaml
HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890 \
  uv run python scripts/fetch_universe.py --universe configs/universes/crypto.yaml
```

这些命令必须以 `uv run`（或 `.venv/bin/python`）开头：不少 macOS 环境没有裸 `python`。采集成功后会写出 `data/raw/<universe>.parquet`，并附带一份记录数据源、行数、失败标的和 SHA-256 的清单。两台机器得到相同的 SHA-256，说明采到的是同一份字节。
每份快照包含 OHLCVA 日线数据（开盘价、最高价、最低价、收盘价、成交量和成交额）。
如果缺少 `volume` 列，或该列没有任何有限值，采集脚本会报告市场和数据源，并在写入快照或清单之前退出。已有文件会保留。采集成功时，脚本会报告非有限成交量值的数量，个别缺失的成交量仍保留为 `NaN`。

```sh
uv run radar batch --config configs/batch-a-share.yaml
uv run radar batch --config configs/batch-a-share-sweep.yaml
uv run radar batch --config configs/batch-hk.yaml
uv run radar batch --config configs/batch-us.yaml
uv run radar batch --config configs/batch-crypto.yaml
```

复制预设即可修改信号日或模型设置。`universe` 指向 `configs/universes/` 中的标的池文件，其中指定市场和标的顺序。每个条目包含标的代码、显示名称和类型，汇总表按类型分组。标的池和数据集的相对路径均以项目根目录为基准。若要在没有 Torch 的环境中试跑，请设置 `model: mock`。

单日运行设置 `as_of`，多日期运行设置 `as_of_list`，两者只能选其一。`as_of_list` 至少包含两个不同日期，使用 ISO 日期格式，可以加引号。运行按列表顺序评估各日期，只读取一次快照并加载一次模型适配器。列表中相邻日期间隔少于 20 个日历日时会发出警告，因为结果观测窗口重叠可能夸大不同日期之间的一致性。

命令会打印运行 ID。打开 `results/<run_id>/batch.md` 查看表格、结论和跳过原因。单日运行显示逐标的表和横截面表。多日期运行显示逐日期表（**Per date**）和合并统计表（**Pooled**），分组汇总使用所有已评分的日期与标的组合。两种模式的 `batch.csv` 都以 `date` 为首列，每个已评分的日期与标的组合占一行。单日图表保存在 `charts/<symbol>.svg`，多日期图表保存在 `charts/<date>/<symbol>.svg`。运行 `bash results/<run_id>/reproduce.sh` 可验证记录的输入并重新运行批量预测。

默认的 `signal: endpoint` 按 `100 * (F[H] / P - 1)` 排序，其中 `P` 是参考收盘价，`F[H]` 是最后一步的预测收盘价。这与论文的收益率预测公式一致。实际信号使用最后一步的实际收盘价。此模式保留原有的 CSV 和 Markdown 格式。

`signal: mean` 按 `100 * (mean(F[1..H]) / P - 1)` 排序。这是论文投资模拟用于排序的公式。实际信号对实际收盘价应用同一公式，缺少任意一步的收盘价时留空，该标的仍可参与路径 MAE 统计。CSV 同时记录所选信号的收益率和误差，以及期末指标。单日报告分别对模型和尾随漂移比较两种信号。多日期报告的逐日和合并统计使用所选信号。

每个标的需要截至信号日（含当天）的 `lookback` 根有效 OHLC 日线，信号日之后至少要有两个实际收盘价，且预测范围内至少要有一个实际收盘价。[单标的预测](FORECAST.zh-CN.md)使用同样的逻辑，按快照中各标的的日期对齐预测步。MAE 只使用有实际收盘价的预测步。ΔMAE 为负表示模型的 MAE 低于持平基准。基准 MAE 为零时，ΔMAE 无法计算。期末指标使用最后一个预测步，缺少该日收盘价时，实际期末收益率和期末误差无法计算。

尾随漂移基准对每个标的取截至信号日（含当天）最近的 `trailing` 个有效收盘价，默认 20 个，最少可设为 2 个。若有 `n` 个收盘价，日漂移率为 `r = (last_close / first_close) ** (1 / (n - 1)) - 1`。第 `s` 步的基准价格为 `anchor * (1 + r) ** s`，其中 `anchor` 与模型使用同一个参考收盘价。收盘价不足 `trailing` 个时，尾随漂移字段留空，该标的仍可与其他基准比较。

CSV 记录尾随漂移基准的 MAE、模型相对于该基准的 MAE 百分比差异、模型 MAE 是否严格更低，以及尾随漂移路径的累计期末收益率（百分比）。均值模式下，CSV 还记录用漂移路径均值计算的 `drift_signal_pct`。尾随漂移基准的 MAE 为零或无法计算时，MAE 百分比差异留空。

每天的横截面分析计算 Spearman 秩相关系数（Rank IC）及 Fisher-z 近似 p 值。对每种信号，模型和尾随漂移的 IC 使用同一组标的，要求模型、尾随漂移和实际信号均可用。报告还列出预测与实际信号的中位数、两者的差值（百分点），以及模型相对于恒定漂移基准的 MAE 表现。恒定漂移基准的期末收益率等于当天预测期末收益率的中位数。逐日期表列出已评分的标的数量，以及击败各基准的标的数量和比例。尾随漂移胜率以能够比较 MAE 的标的为分母。

合并统计表列出模型和尾随漂移各自的日度 IC 均值、样本标准差及正 IC 日期占比。精确双侧二项符号检验的零假设是各日期相互独立，且正 IC 出现的概率为 50%。IC 等于零计为非正。配对比较仅使用两种 IC 均有定义的日期，统计模型 IC 严格更高的日期数。平局计入分母，但不计为模型获胜。至少有三个日期得到有效模型 IC 时，结论才解读模型 IC 的符号检验。水平偏差和基准胜率分别根据能计算相应指标的日期汇总。

`min_ic` 是多日期报告用于判断排序信号是否达到实际意义的平均秩 IC 绝对值门槛，默认值为 `0.02`，且必须为非负数。符号检验满足 `p < 0.05` 且平均 IC 的绝对值严格超过门槛时，报告才判定排序有效或反转。设为 `min_ic: 0` 时，任意非零平均 IC 均可按符号检验给出排序结论。实际意义一行以模型 IC 有效的日期为分母，统计日度 IC 的绝对值超过门槛的日期数。结论中的标的数按参与计算这些 IC 的标的去重后统计。

多日期报告的结论列出模型秩 IC 高于尾随漂移秩 IC 的日期数、可配对的总日期数，以及符号检验的 p 值。单个信号日只反映一个市场窗口中的比较结果。需要多个间隔充分的信号日来评估一种排序的秩 IC 在不同日期是否持续较高。
