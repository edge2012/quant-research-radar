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

这些命令必须以 `uv run`（或 `.venv/bin/python`）开头：不少 macOS 环境没有裸 `python`。每次采集会写出 `data/raw/<universe>.parquet`，并附带一份记录数据源、行数、失败标的和 SHA-256 的清单。两台机器得到相同的 SHA-256，说明采到的是同一份字节。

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

每个标的需要截至信号日（含当天）的 `lookback` 根有效 OHLC 日线，信号日之后至少要有两个实际收盘价，且预测范围内至少要有一个实际收盘价。[单标的预测](FORECAST.zh-CN.md)使用同样的逻辑，按快照中各标的的日期对齐预测步。MAE 只使用有实际收盘价的预测步。ΔMAE 为负表示模型的 MAE 低于持平基准。基准 MAE 为零时，ΔMAE 无法计算。期末指标使用最后一个预测步，缺少该日收盘价时，实际期末收益率和期末误差无法计算。

每天的横截面分析使用同时具有预测和实际期末收益率的标的，计算 Spearman 秩相关系数（Rank IC）及 Fisher-z 近似 p 值。分析还报告预测与实际期末收益率的中位数、两者的差值（百分点），以及模型相对于恒定漂移基准的 MAE 表现。恒定漂移基准的期末收益率等于当天预测收益率的中位数。逐日期表列出每个信号日已评分的标的数量，以及击败各基准的标的数量和比例。

合并统计表汇总 Rank IC 有定义的日期，列出日度 IC 的均值、样本标准差、IC 为正的日期数，以及日度水平偏差的中位数。精确双侧二项符号检验比较观测到的正 IC 日期数与零假设下的分布，零假设是各日期相互独立且每天出现正 IC 的概率均为 50%。IC 等于零计为非正，IC 未定义的日期列在备注中。至少有三个日期得到有效 IC 时，结论才解读符号检验结果。结论中的水平偏差和基准胜率分别根据能计算相应指标的日期汇总。

单个信号日只能说明模型在一个市场窗口中如何给标的排序，无法判断排序能否在不同日期重复出现。所有标的采用同一个预测偏移，也可能击败持平基准。请使用多个间隔充分的信号日，并结合恒定漂移对照评估结果。
