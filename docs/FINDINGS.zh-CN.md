# 结论索引

[English](FINDINGS.md) · [为何用面板？](POWER.zh-CN.md)

两项试验均为探索性试验。日期分别取自[面板结果提交记录](https://github.com/edge2012/quant-research-radar/commit/f3b7786b9cc80544d02d648f364fd5e22bbddf40)和[排名报告](trials/a-share-ranking-results.zh-CN.md)。pp 表示百分点。

| 日期 | 模型与权重 | 用途与基准 | 增益 / 门槛 F | 状态 | 凭据 |
|---|---|---|---|---|---|
| 2026-12-26 | `kronos@small` | 终点收益与价格不变 | −4.65 / 0.43625 pp · t −9.35 | worse than baseline | [终点](#endpoint) |
| 2026-12-26 | `kronos@small` | 波动率与过去 20 期估计 | −1.56 / 0.09723 pp · t −9.49 | not comparable | [波动率](#volatility) |
| 2026-12-26 | `kronos@small` | 路径与恒定漂移 | −0.025 / 0.05907 RankIC · t −0.67 | not comparable | [路径](#path) |
| 2026-12-25 | `kronos@small` | A 股前 20 名与全池等权 | 净超额 −0.36 / 0.4077 pp · t −0.66 · 11/30 为正 | cannot determine | [排名](#ranking) |

`not comparable` 表示我们在平均路径上计算登记指标，而作者逐条采样路径评分，因此数字只反映本流程的表现，无法据此判断模型表现。

[面板](trials/panel-4market-forecast-results.zh-CN.md)报告合并效应。[组合规则](trials/a-share-ranking-results.zh-CN.md)规定，平均净超额收益的绝对值低于 F 时，判为 `cannot determine`。[功效说明](POWER.zh-CN.md)解释了门槛与检出概率的区别。

## 可复制凭据

<a id="endpoint"></a>

[终点结果](trials/panel-4market-forecast-results.zh-CN.md) · [散点图](../figures/panel-endpoint.svg)

> kronos@small · 日频，回看 90 期，预测 10 期 · 4 个市场 · 1,875 对 · 终点相对价格不变基准的增益 −4.65pp（t −9.35，F 0.43625pp）· worse than baseline

<a id="volatility"></a>

[波动率结果](trials/panel-4market-forecast-results.zh-CN.md) · [散点图](../figures/panel-volatility.svg)

> kronos@small · 日频，回看 90 期，预测 10 期 · 4 个市场 · 1,875 对 · 波动率相对过去 20 期估计的增益 −1.56pp（t −9.49，F 0.09723pp） · not comparable · 按平均路径计算，与作者逐条采样路径计算的指标不同

<a id="path"></a>

[路径结果](trials/panel-4market-forecast-results.zh-CN.md)

> kronos@small · 日频，回看 90 期，预测 10 期 · 4 个市场 · 1,875 对 · 路径 RankIC 相对恒定漂移的增益 −0.025（t −0.67，F 0.05907） · not comparable · 按平均路径计算，与作者逐条采样路径计算的指标不同

<a id="ranking"></a>

[排名结果](trials/a-share-ranking-results.zh-CN.md) · [配置](trials/a-share-ranking.zh-CN.md)

> kronos@small · A 股，月频，50 只中选前 20 只等权，双边成本合计 0.2% · 样本外 30 期 · 相对全池等权的平均净超额 −0.36pp（t −0.66，F 0.4077pp，11/30 为正）· cannot determine

## 如何添加结论

按[模型准入流程](MODEL-INTAKE.zh-CN.md)操作。每组权重版本、配置和用途在表首新增一行，附上可复制的凭据、登记文件和可复算结果，保留旧行。
