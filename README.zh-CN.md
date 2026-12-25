# quant-research-radar

[English](README.md) | [简体中文](README.zh-CN.md)

> 量化研究的雷达：扫描新论文、新模型、高热文章，**实测能用的才上榜**。

这个仓库只做一件事：把「量化模型层面的进展」扫一遍，用同一套口径实测，告诉你哪个真能用。

- **不是**资源大全，**不是**论文推荐——上榜的模型都得跑过、测过、加了交易成本。
- 评测是研究行为，**不构成投资建议**。

## 为什么会有这个仓库

论文报 RankIC，不报交易成本；demo 好看，实盘不一定。这里的判据只有一条：

> **加了成本、滚了 walk-forward 之后，还能不能赚钱。**

## 榜单

| 模型 | 版本 | 论文 | 数据集 | IC | RankIC | 净 Sharpe | 最大回撤 | 换手 | 结论 | 状态 |
|---|---|---|---|---|---|---|---|---|---|---|
| [Kronos](https://github.com/shiyu-coder/Kronos) | small 24.7M | [arXiv](https://arxiv.org/abs/2508.02739) | 沪深300 日频 | 待测 | 待测 | 待测 | 待测 | 待测 | — | 待测 |

「结论」写人话，比如「论文报 +93% RankIC，加成本后净 Sharpe −0.3，不值得」。

## 收录标准

必须**同时**满足：

| 维度 | 判据 |
|---|---|
| 任务 | 金融时序预测（输入历史价格，输出未来价格 / 收益 / 方向） |
| 开放 | 有源码 + 有公开权重（只给 API 的不算） |
| 许可 | MIT / Apache-2.0 / BSD / GPL（GPL 标研究轨） |
| 本地 | 参数 ≤ 2B，48GB Apple Silicon 能跑推理或 LoRA 微调 |
| 文献 | 有公开论文 / 技术报告（方法 + 数据 + 量化结果） |
| 数据 | 评测集可获取，无明显 look-ahead |
| 活跃度 | 近 90 天提交数（停更只标注，不排除） |

**明确排除**：无权重、仅闭源 API、需集群、纯营销无实现。

## 评测方法

见 [METHODOLOGY.md](METHODOLOGY.zh-CN.md)。一句话：walk-forward + 交易成本 + 停牌/涨跌停约束 + 双基线对照。

## 候选维护

候选由内部流程筛选；只有**通过收录标准并完成评测**的模型，才会出现在榜单和 `registry/` 里。

## 目录

- `docs/` — [模型引入流程](docs/MODEL-INTAKE.zh-CN.md)、[Kronos 范围摘要](docs/KRONOS-SCOPE.zh-CN.md)、[A 股排序试验结果](docs/trials/a-share-ranking-results.zh-CN.md)和[四市场预测试验结果](docs/trials/panel-4market-forecast-results.zh-CN.md)
- `registry/` — 每个权重版本的准入记录与证据
- `models/` — 模型 adapter（统一输入输出契约）
- `eval/` — 切窗、撮合、成本、指标
- `data/` — 数据快照与校验
- `configs/` — 冻结的实验配置
- `results/` — 按运行 ID 存预测、订单、净值、报告
- `tests/` — 泄漏 / 退市 / 成交回归测试

## 免责

仅供研究与评测，不构成投资建议。数据再分发需另审授权。

## 服务级

在项目根目录创建 Python 3.11 环境并安装核心依赖。

```sh
uv venv
. .venv/bin/activate
uv pip install -e .
radar serve
```

服务默认监听 `127.0.0.1:8000`。另一个 Agent 可调用以下接口，接口定义见 `/docs`。

```sh
curl http://127.0.0.1:8000/v1/models
curl -X POST http://127.0.0.1:8000/v1/predict \
  -H 'Content-Type: application/json' \
  -d '{"model":"mock","version":"v1","symbols":["600000.SH","000001.SZ"],"timeframe":"1d","lookback":128,"horizon":6}'
```

`GET /v1/health` 返回存活状态和登记的模型版本数。`POST /v1/predict` 返回 `run_id`、未来价格路径和输入摘要，并写入结果目录。Mock 默认使用固定种子的合成日线。通过 `RADAR_DATASET_PATH` 指定服务端行情快照，通过 `RADAR_PROJECT_ROOT` 和 `RADAR_RESULTS_DIR` 指定项目和产物目录。

异步微调队列按每个结果目录一个服务进程部署。需要跨主机调用时，可用 `radar serve --host 0.0.0.0` 并通过受控网络提供访问。`radar scan` 检查本地注册表、已发布的微调版本和权重文件。

Kronos small 使用本地上游源码和冻结的模型、分词器快照。MacBook 安装、样例数据、评测及结果回传见 [MacBook 操作手册](docs/MACBOOK.zh-CN.md)。

## 感知模型能力

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
```

打开 `results/<run_id>/forecast.svg`，并列查看模型预测、实际收盘和恒定的随机游走基线，以及信号日前的价格历史。用 `forecast.md` 查看逐日收盘和偏差。`run.json` 记录了 `reproduce.sh` 所需的运行输入。

这次对照仅用于直观感知模型在所选路径上的表现。[预测指南与 base 预设](docs/FORECAST.zh-CN.md)

## 复现

```sh
radar eval --config configs/mock.yaml
./results/<run_id>/reproduce.sh
```

从项目根目录、在已激活环境中执行，并将 `<run_id>` 换成前一条命令返回的 ID。脚本读取同目录的 `run.json`，校验运行源码、数据和输入权重，再写入新的运行目录。复现时使用原来的源码和本地行情、权重文件，并按 `env.txt` 恢复依赖版本。清单记录 Git 提交、实际运行源码摘要、环境文件摘要、设备和耗时。含未提交改动的实验也需要保留对应源码。滚动评测使用冻结权重，训练与验证切窗保留各自可结算的样本边界。预测、订单、日净值均为 Parquet，`report.md` 汇总榜单、基线、压力情景和样本量。

行情快照使用日频 Parquet，每行以 `symbol` 和 `timestamp` 唯一定位，包含未复权的 `open`、`high`、`low`、`close`。评测额外要求当日成交额 `amount` 和布尔字段 `in_universe`、`suspended`、`limit_up`、`limit_down`。成分和交易状态应按当日可知值记录。现金分红 `dividend` 和清偿额 `settlement` 使用每股金额，`delisted` 标明结算日。缺省分红按零处理，缺失退市清偿按零入账并计数。交易日历取请求标的行情日期并集，快照需覆盖目标市场交易日及退市事件。组合仅覆盖配置内的标的，样例 YAML 中列出的十只股票用于演练，Mock 每次选前三名。

## 微调

准备本地日线 Parquet 和以下 YAML，再执行 `radar finetune --config finetune.yaml`。Mock 从按标的计算的历史对数收益拟合漂移和波动率。

```yaml
model: mock
version: v1
dataset_path: data/raw/training.parquet
config:
  device: cpu
  seed: 42
  min_volatility: 0.0001
```

HTTP 调用可向 `POST /v1/finetune` 发送相同字段的 JSON。数据路径由服务端解析，须位于 `RADAR_DATA_ROOT` 内，默认为项目的 `data/`。服务返回 `job_id`，可轮询 `GET /v1/jobs/{job_id}` 获取 `queued`、`running`、`succeeded` 或 `failed`，以及进度、运行 ID 和错误信息。服务重启后，未完成任务标记为失败，可重新提交。

完成后，`results/<run_id>/` 保存七个标准文件和 `weights/mock.json`。微调结果记录训练样本数、参数和权重校验值。训练操作的预测、成交和净值表为空。新权重以 `mock@<run_id>` 出现在 `/v1/models` 中，可将该运行 ID 作为预测请求的 `version`。评测该版本时，测试起日须晚于训练数据末日。
