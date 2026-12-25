# 在 MacBook Pro 上运行 Kronos small

[English](MACBOOK.md) | [简体中文](MACBOOK.zh-CN.md)

## 1. 前置条件

使用搭载 M5 Pro、48 GB 统一内存的 MacBook Pro，运行支持 PyTorch MPS 的 macOS。在本机终端确认 `uname -m` 输出 `arm64`。建议预留至少 10 GB 磁盘空间给 Python 环境、下载缓存、权重和产物，真实行情另计。首次安装需要能访问 GitHub、Python 包仓库和 Hugging Face。

需要 Git、uv 和 Python 3.11 或更新版本。可通过 Xcode 命令行工具安装 Git。有 Homebrew 时可执行 `brew install uv python@3.11`。确认 `git --version`、`uv --version` 和 `python3.11 --version` 能正常输出。

## 2. 拉取代码

仓库公开，克隆时无需 GitHub 密钥。

```bash
git clone https://github.com/edge2012/quant-research-radar
cd quant-research-radar
```

后续命令均在项目根目录运行。

## 3. 安装源码、依赖和权重

```bash
bash scripts/macbook_setup.sh
```

> **隔离性**：安装只写项目内 `.venv/`、`vendor/kronos/`、`weights/`、`.hf_home/`（HF 缓存已限制在项目内），**不动系统 Python 和全局 site-packages**。不想留痕迹就删掉这几个目录；uv 的共享包缓存可用 `uv cache clean` 清。

脚本在 `vendor/kronos/` 准备上游源码，运行 `uv sync --extra model` 安装依赖，并把模型的固定快照下载到 `weights/Kronos-small/` 和 `weights/Kronos-base/`，将共享分词器下载到 `weights/Kronos-Tokenizer-base/`。每个快照含 `config.json` 和 `model.safetensors`。之后的评测从本地加载。脚本会检查默认行情文件并提示如何准备数据。

## 4. 准备数据

### 使用系统导出的真实行情

把日频 Parquet 放在 `data/raw/csi300.parquet`，保证覆盖 `configs/kronos-small.yaml` 的标的和滚动窗口。只评测部分标的时，按导出内容调整 YAML 的 `symbols`，如 `600000.SH` 或 `000001.SZ`。

| 字段 | 要求 |
| --- | --- |
| `timestamp`, `symbol` | 日期或可解析为日期的时间戳、证券代码字符串。每天每标的一行，保留代码的前导零和交易所后缀。 |
| `open`, `high`, `low`, `close` | 未复权日线价格。有效值为有限正数，缺失行情可留空。 |
| `amount` | 日成交额，评测要求此列，有效值为有限非负数。 |
| `in_universe`, `suspended`, `limit_up`, `limit_down` | 非空布尔值，记录当日可知的成分归属、停牌及涨跌停状态。 |
| `volume`, `delisted`, `dividend`, `settlement` | 可选。依次为成交量、退市结算标记、每股现金分红和每股清偿额。 |

默认滚动窗口先取 504 个交易日作训练段和 63 个交易日作验证段，再进入测试。冻结快照的日期界线登记为 2025-09-09，测试首日须晚于该日。默认窗口和 6 期预测至少需要 574 个交易日才能形成一个可结算的测试信号。导出时保留足够的历史、实际交易日和退市事件。

### 先使用样例数据跑通链路

样例包含配置中的 10 个标的，每个 850 个模拟交易日，共 8,500 行。样例只用于 smoke test，不能据此得出模型或投资结论。下面创建单独的样例配置，并每隔 63 个交易日生成一次信号以缩短运行时间。

```bash
uv run python scripts/make_sample_data.py
sed 's|^dataset_path:.*|dataset_path: data/raw/csi300_sample.parquet|' \
  configs/kronos-small.yaml > data/raw/kronos-smoke.yaml
printf '\nrebalance_every: 63\n' >> data/raw/kronos-smoke.yaml
uv run radar eval --config data/raw/kronos-smoke.yaml
```

## 5. 跑真实行情评测

```bash
uv run radar eval --config configs/kronos-small.yaml
```

命令成功后会打印 `run_id`。`device: auto` 优先使用 MPS，MPS 不可用时使用 CPU。Kronos 以最近 `lookback` 根有效日线预测未来 `horizon` 期收盘价。适配器以工作日生成预测时间戳，评测按预测步长映射到行情交易日。模型分数使用预测收盘价路径，实际收益标签和撮合沿用开盘价口径。

## 6. 查看七个产物

打开 `results/<run_id>/report.md`，先看窗口覆盖、信号和样本量，再看模型、基线及成本压力情景。

| 文件 | 内容 |
| --- | --- |
| `report.md` | 评测报告与指标 |
| `run.json` | 参数、源码和输入摘要、环境信息、耗时 |
| `predictions.parquet` | 分标的、信号日和预测步长的价格路径 |
| `trades.parquet` | 成交及成本记录 |
| `nav.parquet` | 策略和基线的日净值 |
| `env.txt` | 运行环境依赖版本 |
| `reproduce.sh` | 从同目录的 `run.json` 复跑 |

在模型环境及同一份源码、数据、权重就绪的机器上，可用 `bash results/<run_id>/reproduce.sh` 复跑。保留本次运行使用的 `vendor/kronos/` checkout。

## 7. 从 Mac 回传结果到服务器

仅替换第一行的 `<run_id>` 为实际运行 ID。执行后先在服务器建目录，再上传七个文件。

```bash
run_id='<run_id>'
key="$HOME/Workspace/agent/server/agent.pem"
local_run="$PWD/results/$run_id"
remote_run="/home/ubuntu/quant-research-radar/results/$run_id"

ssh -i "$key" ubuntu@124.223.83.236 "mkdir -p '$remote_run'"
scp -i "$key" "$local_run/"* "ubuntu@124.223.83.236:$remote_run/"
```

SCP 参数使用绝对路径。带引号的本地路径中的 `~` 不会由 shell 展开，用 `"$HOME/…"` 指定密钥、用 `"$PWD/…"` 指定产物目录。路径含空格时保留双引号，通配符 `*` 放在引号之外。

## 8. MPS 的坑

- PyTorch 的个别 MPS 算子可能不受支持。遇到设备初始化或推理错误，适配器打印一次警告，把模型及分词器移到 CPU，并用 CPU 继续预测。
- 首次跑会遇到 MPS 编译和预热。先跑一次样例，再用同一份配置复测耗时。
- `sample_count` 越大，采样通常越慢、占用内存越高。先用 YAML 默认的 `sample_count: 1`，链路稳定后再用 `8` 对比。
- 48 GB 统一内存足够用于 Kronos small 的默认串行评测。若自行并行，逐步增加批量或 `lookback`，避免一次把 `lookback × 批量` 拉满。当前评测逐标的调用，单次标的批量为 1。

## 9. 停止条件

出现 OOM（内存不足）、NaN 或没有有效预测时，停止当前评测。先把批量降到 1（当前评测默认如此），将 `sample_count` 恢复为 1，必要时缩短 `lookback`。也可在 YAML 中设置 `device: cpu`，用样例数据复测。若预测仍为空，检查标的覆盖、行情长度、停牌标志和有效 OHLC，再重新评测。确认能够生成有限正价格和非空预测文件后再查看策略指标。

## 10. 查看单只股票预测

准备好 `data/raw/csi300.parquet` 后，运行任一预设。两者使用相同的标的、信号日和预测期数。

```bash
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

打开 `results/<run_id>/forecast.svg` 和 `forecast.md`，查看模型预测、实际收盘和持平的随机游走基线。运行目录还包含清单和复现脚本。[预测指南](FORECAST.zh-CN.md)
