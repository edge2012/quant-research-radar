# quant-research-radar

我们记录[模型作者的主张](docs/KRONOS-SCOPE.zh-CN.md)，按[具体配置](docs/trials/panel-4market-forecast.zh-CN.md)逐项检验用途，与最简单的可用基准比较，并公布[决定结论的数字](docs/FINDINGS.zh-CN.md)。[English](README.md)

## 结果

**预测终点收益时，假设价格不变，平均绝对误差比 `kronos@small` 低 4.65 个百分点。** [1,875 次预测](docs/trials/panel-4market-forecast-results.zh-CN.md)中，预测收益与实际收益几乎没有线性关系（合并 r = −0.019）。

我们在平均路径上计算波动率和路径秩相关，两项结果均无法与作者逐条采样路径的评分直接比较。

| 用途 | 基准 | 合并增益（t） | 门槛 F | 状态 |
|---|---|---:|---:|---|
| 终点收益 | 价格不变 | −4.65pp (−9.35) | 0.43625pp | worse than baseline |
| 平均路径的波动率 | 过去 20 期估计 | −1.56pp (−9.49) | 0.09723pp | not comparable |
| 平均路径的秩相关 | 恒定漂移 | −0.025 RankIC (−0.67) | 0.05907 | not comparable |

*`not comparable` 表示数字只反映本流程的表现，两行均未检验作者的主张。*

![各市场预测收益与实际收益。散点集中在零附近，鲜有沿对角线分布的趋势。](figures/panel-endpoint.svg)

*[探索性面板](docs/trials/panel-4market-forecast-results.zh-CN.md) · `kronos@small` · 回看 90 根日线，预测 10 期 · 取 50 条采样路径的均值 · 样本外信号日为 2024-07-01 至 2026-12-08。每点代表某只证券在某日的一次预测。对角线表示预测与实际相等。*

*[波动率散点图](figures/panel-volatility.svg) · 本图按平均路径计算。作者逐条采样路径评分，因此图中波动率与作者的指标不同。*

## 如何读结论

- **增益**按基准误差减本流程误差计算，单位为百分点（pp）。路径 RankIC 和净收益按本流程得分减基准计算。[定义](docs/trials/panel-4market-forecast.zh-CN.md)
- **F** 是登记的最小效应幅度。用未舍入的增益与 ±F 比较。[门槛与功效](docs/POWER.zh-CN.md)
- **状态**对可比的预测按增益划分，≥ F 为 `clears floor`，≤ −F 为 `worse than baseline`，两者之间为 `inside floor`。[组合规则](docs/trials/a-share-ranking-results.zh-CN.md)下证据不足时为 `cannot determine`。

## 方法

1. 记录作者的主张及适用范围。
2. 固定一项用途及其配置、基准和门槛。
3. 检查检验功效，按相同日期配对比较。
4. 各预测维度分别评分。组合决策使用净收益。
5. 调参前保留原结论。[完整准入流程](docs/MODEL-INTAKE.zh-CN.md)

## 结论

[复制凭据](docs/FINDINGS.zh-CN.md) · [四市场预测](docs/trials/panel-4market-forecast-results.zh-CN.md) · [A 股月度选股](docs/trials/a-share-ranking-results.zh-CN.md)

| 日期 | 模型与权重 | 用途与基准 | 增益 / 门槛 F | 状态 | 凭据 |
|---|---|---|---|---|---|
| 2026-12-26 | `kronos@small` | 终点收益与价格不变 | −4.65 / 0.43625 pp · t −9.35 | worse than baseline | [终点](docs/FINDINGS.zh-CN.md#endpoint) |
| 2026-12-26 | `kronos@small` | 波动率与过去 20 期估计 | −1.56 / 0.09723 pp · t −9.49 | not comparable | [波动率](docs/FINDINGS.zh-CN.md#volatility) |
| 2026-12-26 | `kronos@small` | 路径与恒定漂移 | −0.025 / 0.05907 RankIC · t −0.67 | not comparable | [路径](docs/FINDINGS.zh-CN.md#path) |
| 2026-12-25 | `kronos@small` | A 股前 20 名与全池等权 | 净超额 −0.36 / 0.4077 pp · t −0.66 · 11/30 为正 | cannot determine | [排名](docs/FINDINGS.zh-CN.md#ranking) |

## 复算面板

在仓库根目录使用[固定版本的 Kronos 环境](docs/MACBOOK.zh-CN.md)和本地 [Parquet 快照](docs/BATCH.zh-CN.md)。[A 股配置](configs/panel-a-share.yaml)需要 `data/raw/csi300.parquet`。Git 不包含权重和行情快照。以下命令使用默认结果目录。

```sh
. .venv/bin/activate
set -e
mkdir -p results/panel
a=$(radar batch --config configs/panel-a-share.yaml)
cp "results/$a/batch.csv" results/panel/a-share.csv
hk=$(radar batch --config configs/panel-hk.yaml)
cp "results/$hk/batch.csv" results/panel/hk.csv
us=$(radar batch --config configs/panel-us.yaml)
cp "results/$us/batch.csv" results/panel/us.csv
crypto=$(radar batch --config configs/panel-crypto.yaml)
cp "results/$crypto/batch.csv" results/panel/crypto.csv
radar panel --inputs results/panel/a-share.csv results/panel/hk.csv \
  results/panel/us.csv results/panel/crypto.csv --out results/panel/scorecard.md
python scripts/plot_panel_scatter.py results/panel
```

[评分表](src/radar/panel.py)和[图表](scripts/plot_panel_scatter.py)读取相同的 CSV。[结果文档](docs/trials/panel-4market-forecast-results.zh-CN.md)说明了按月聚类的 t 值算法及采样路径的复现限制。

## 我们不做什么

- 不跨用途排名。
- 不对模型整体作取舍。
- 不看完结果再改门槛。
- 不用预测指标代替扣费后的实际收益。

## 目录

- [FINDINGS](docs/FINDINGS.zh-CN.md) 汇总结论与凭据。
- [POWER](docs/POWER.zh-CN.md) 推导检测门槛并用模拟验证。
- [MODEL-INTAKE](docs/MODEL-INTAKE.zh-CN.md) 说明准入流程。
- [METHODOLOGY](METHODOLOGY.zh-CN.md) 说明滚动评测与成本。
- [docs/trials/](docs/trials/) 存放登记文件及对应结果。
- [figures/](figures/) 存放面板图。
- [scripts/](scripts/) 包含数据准备与绘图脚本。
- [configs/](configs/) 固定参数和标的池。
- [registry/](registry/) 标识模型版本。
- [models/](models/README.zh-CN.md) 定义适配器接口。
- [src/radar/](src/radar/) 实现评分、评测与服务。
- `data/raw/` 存放本地快照。
- `results/` 存放运行产物。
- [tests/](tests/) 验证评测流程。

## 为什么会有这个仓库

[路径得分](docs/trials/panel-4market-forecast.zh-CN.md)衡量各期价格的排序是否符合预测。[组合试验](docs/trials/a-share-ranking.zh-CN.md)检验持有所选股票扣费后能否多赚钱。两者各有比较基准。

## 纳入标准

筛选基于历史价格的预测模型，要求公开代码和权重、许可允许研究、有论文或技术报告、可在 Apple Silicon 本地运行，且有无明显前视偏差的可用数据。[许可、硬件和活跃度标准](https://github.com/edge2012/quant-research-radar/blob/f3b7786b9cc80544d02d648f364fd5e22bbddf40/README.zh-CN.md#收录标准) · [证据示例](docs/KRONOS-EVIDENCE.zh-CN.md)

## 候选维护

在[注册表](registry/models.yaml)中跟踪权重，按[模型准入流程](docs/MODEL-INTAKE.zh-CN.md)逐项检验用途。

## 免责声明

仅供研究，不构成投资建议。分享数据前请核对再分发权限。

## 启动服务

```sh
uv venv
. .venv/bin/activate
uv pip install -e .
radar serve
```

在[本地 API 文档](http://127.0.0.1:8000/docs)查看[接口与请求格式](src/radar/serving/api.py)。

## 查看单次预测

```sh
uv run radar forecast --config configs/forecast-600519-small.yaml
```

打开 `results/<run_id>/forecast.svg`。[预测指南](docs/FORECAST.zh-CN.md)

## 复现单次运行

```sh
run_id=$(radar eval --config configs/mock.yaml)
bash "results/$run_id/reproduce.sh"
```

保留[运行记录](src/radar/artifacts.py)所对应的源码、本地数据、权重和环境。

## 微调

使用本地[训练配置](src/radar/config.py)运行 `radar finetune --config finetune.yaml`。新版本仅在训练窗口结束后评测。[新试验规则](docs/MODEL-INTAKE.zh-CN.md)
