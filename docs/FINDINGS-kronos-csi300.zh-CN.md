# Kronos 在沪深 300 上的第一份评测报告

[English](FINDINGS-kronos-csi300.md)

## 这是什么

一份**评测报告**：判据、观测到的数字、以及怎么读它们。
它**不判断**这个模型该不该被哪套系统采用——采用与微调属于后续阶段，不在这个 repo 的范围内。

## 1. 怎么看一只票（感知）

组合指标会掩盖模型到底干了什么。`radar forecast` 只看一只：

```bash
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```

给定信号日，画出三条路径并量化偏差：

| 路径 | 含义 |
|---|---|
| 模型预测 | 模型预测的未来 N 个交易日收盘价 |
| 随机游走（不动） | 把信号日收盘持平——「什么都不做」的基线 |
| 实际 | 事后观测到的收盘价 |

指标：MAE、MAPE、逐日方向命中率（仅统计有方向预测的步）、终点累计收益、终点收益误差、单日最大偏差。
不动基线没有方向，它的命中率显示 `—`。

产物在 `results/<run_id>/`：`forecast.md`、`forecast.svg`、`run.json`、`reproduce.sh`。
用浏览器打开 SVG 就能看图。

## 2. 组合评测：口径

| 项 | 值 |
|---|---|
| 模型 | `kronos small`（24.7M）；`kronos base`（102.3M）作参考 |
| 数据 | `data/raw/csi300.parquet`，**当前** 300 只成分（baostock，前复权） |
| 区间 | 2023-01-03 → 2026-12-24；测试窗从 **2025-11-14** 起（权重公开日 2025-09-09 之后） |
| 配置 | `configs/kronos-csi300.yaml`：horizon 10、rebalance 10、lookback 128、top_n 25、sample_count 1 |
| 截面数 | 27 个信号 × 300 只 = 7,993 配对样本 |
| 成本 | 3bp 佣金 + 5bp 滑点 + 5bp 印花税，另跑双倍成本压力 |

## 3. 组合评测：观测结果

| 策略 | 年化净收益 | 净 Sharpe | 最大回撤 | 换手 | 净利 |
|---|---:|---:|---:|---:|---:|
| model | +15.0% | 0.631 | 24.7% | 7.6% | +162,403 |
| momentum20 | −11.3% | −0.215 | 48.5% | 5.5% | −121,464 |
| equal_weight_hold | −1.4% | −0.156 | 8.1% | 0.08% | −14,929 |
| model（双倍成本） | +10.3% | 0.487 | 25.8% | 7.5% | +111,632 |

截面技能很弱：**IC 0.014、RankIC 0.033**（27 个截面）。
+15% 的收益配接近 0 的 IC，是**集中持仓**的指纹，不是广泛排序能力。

**测量口径警告：** 这些 IC/RankIC 来自 `sample_count=1`，即每个（日期、标的）只用了**一条随机抽样**。
排序估计带有采样噪声，读到「技能」之前应当用 `sample_count >= 10` 重测。配置已改为 10；
单抽样那次跑出来的数字不能直接对比。

逐窗 RankIC：−0.033、0.011、0.022、0.099、0.232。

## 4. 定标：在这份数据上 Sharpe 0.63 意味着什么

用同一管线跑 **52 次随机预测**（`model: mock`，零漂移），通过 `test_start` 强制同一窗口：

- Sharpe 均值 **−0.229**，标准差 **0.441**，范围 −1.55 ~ +0.68。
- Kronos 的 0.631 落在 **z = +1.95**，53 个策略里排第 3，经验 **p = 0.057**（单侧）。
- 5% 门槛 ≈ Sharpe 0.50；1% 门槛 ≈ Sharpe 0.80。

读法：在只有一年的样本外数据上，Sharpe 的标准误约 0.44。一个策略大约要 Sharpe **> 0.8**，这份数据才能把它和噪声分开。

## 5. 已知限制

1. **幸存者偏差**——池子是**当前** 300 只成分。绝对收益被高估；截面排序受影响较小，但不为零。
2. **只有一年样本外数据**——最多约 27 次再平衡，Sharpe 标准误约 0.44。这是数据属性，不是模型问题。
3. **基准不对等**——`equal_weight_hold` 是买入持有，而 `model` 和 `momentum20` 每 10 天再平衡。在分散且带幸存者偏差的池子上，再平衡本身就赚走一部分差距。**「等权再平衡」基线仍待补。**
4. **前复权价格会漂移**——同一份数据晚些下载，除权后数字会变。每次运行都记 `data_hash`，声称复现前先比对。
5. **单抽样评分（第一轮）**——每个（日期、标的）只用一条采样路径评分，所以报告的 IC/RankIC 是单次抽样估计。配置已改为 `sample_count: 10`，比较数字前先重跑。

## 6. 复现

```bash
bash scripts/macbook_setup.sh --model all
uv run radar eval --config configs/kronos-csi300.yaml
uv run radar forecast --config configs/forecast-600519-small.yaml
uv run radar forecast --config configs/forecast-600519-base.yaml
```
