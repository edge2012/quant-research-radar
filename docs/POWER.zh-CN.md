# 组合只有 30 个月，为什么改测面板？

[English](POWER.md) · [结论索引](FINDINGS.zh-CN.md)

[A 股试验](trials/a-share-ranking-results.zh-CN.md)每月只产生一个净超额收益观测值。从[预训练截止时间 2024 年 6 月](trials/panel-4market-forecast.zh-CN.md)算起，样本外只有 2.48 年，年化信息比率（IR）要达到 **1.27** 才刚好触及检测门槛。在下述假设下，更频繁地调仓也无法降低门槛。

## 调仓频率为何会约掉

设配对超额收益的样本均值为 m，样本标准差为 S。每年有 f 个独立期间，按平方根法年化，则

```text
n = f · Y
IR = m · √f / S
t = m · √n / S = (m · √f / S) · √Y = IR · √Y
|t| = 2  ⇒  |IR| = 2 / √Y  ⇒  Y = (2 / IR)²
```

IR 为 0.5 时约需 **16 年**，为 0.3 时约需 **44 年**。持仓期重叠或收益存在序列相关时，需要重新估计标准误。[规划假设](MODEL-INTAKE.zh-CN.md)

## 门槛与检验功效

真实效应为 2 个标准误（SE）时，检出的机会约为一半。按正态近似，要达到约 80% 的功效，真实效应需高出门槛约 0.8 个标准误，即 **2.8 × SE**。下表按 **Y ≈ (2.8 / IR)²** 计算。实际噪声偏离规划假设时，事先登记的门槛无法保证功效。[排名试验的功效计算](trials/a-share-ranking-results.zh-CN.md)

| 年化 IR | 达到 80% 功效约需的样本外年数 |
|---:|---:|
| 0.3 | 87.1 |
| 0.5 | 31.4 |
| 0.75 | 13.9 |
| 1.0 | 7.8 |

## 模拟验证

在项目环境中运行[准入流程中的模拟](MODEL-INTAKE.zh-CN.md)。期数取整后，实际年数为 n/f。每次抽样均满足恒等式。月、周、日频样本越过任一侧门槛的比例依次为 50.51%、50.49%、50.52%。

```python
import numpy as np

rng = np.random.default_rng(42)
for f in (12, 52, 252):
    n = round(2.48 * f)
    x = rng.normal(2 / np.sqrt(n), 1, (10000, n))
    m, s = x.mean(axis=1), x.std(axis=1, ddof=1)
    t, ir = m * np.sqrt(n) / s, m * np.sqrt(f) / s
    np.testing.assert_allclose(t, ir * np.sqrt(n / f), rtol=1e-12)
    print(f, f"{np.mean(abs(t) >= 2):.2%}")
for ir in (0.3, 0.5, 0.75, 1.0):
    print(ir, round((2.8 / ir) ** 2, 1))
```

## 换一个问题

对某只证券、某个日期，模型预测能否胜过简单基准？[四市场面板](trials/panel-4market-forecast-results.zh-CN.md)让同一套权重得到 1,875 个配对比较，原组合试验只有 30 个期间收益。每对等权。不同预测可能受到共同冲击，因此检验把各市场同一信号月份的观测归为一簇来估计标准误。面板回答预测准确度问题。要判断能否赚钱，仍需交易规则、成本和收益序列。
