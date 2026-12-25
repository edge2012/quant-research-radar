# Why test a panel when the portfolio has only 30 months?

[简体中文](POWER.zh-CN.md) · [Verdicts](FINDINGS.md)

The [A-share trial](trials/a-share-ranking-results.md) gives one net excess return per month. With 2.48 years after the [June 2024 pre-training cutoff](trials/panel-4market-forecast.md), an annualised information ratio (IR) of **1.27** just reaches the detection floor. Rebalancing more often cannot lower it under the assumptions below.

## Where frequency cancels

Let m and S be the sample mean and standard deviation of paired excess returns. With f independent periods per year and square-root annualisation,

```text
n = f · Y
IR = m · √f / S
t = m · √n / S = (m · √f / S) · √Y = IR · √Y
|t| = 2  ⇒  |IR| = 2 / √Y  ⇒  Y = (2 / IR)²
```

At IR 0.5 that takes about **16 years**, and at IR 0.3 about **44 years**. Overlapping holdings or serial dependence require a different standard error. [Planning assumptions](MODEL-INTAKE.md)

## What the floor buys

At a true effect of 2 standard errors (SE), detection odds are about even. For roughly 80% power, the normal approximation puts the effect about 0.8 SE beyond the threshold, or **2.8 × SE**. The table uses **Y ≈ (2.8 / IR)²**. A registered floor based on planning noise gives no power guarantee if actual noise differs. [Ranking trial power calculation](trials/a-share-ranking-results.md)

| Annualised IR | Approximate out-of-sample years for 80% power |
|---:|---:|
| 0.3 | 87.1 |
| 0.5 | 31.4 |
| 0.75 | 13.9 |
| 1.0 | 7.8 |

## Verify by simulation

Run the [intake simulation](MODEL-INTAKE.md) in the project environment. Rounding to whole periods makes the exact span n/f. The identity holds in every draw. Monthly, weekly and daily samples cross either boundary in 50.51%, 50.49% and 50.52% of draws respectively.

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

## Change the question

Did the forecast beat a simple alternative for this security on this date? The [four-market panel](trials/panel-4market-forecast-results.md) gives 1,875 paired comparisons for the same weights in place of 30 portfolio returns. Each pair counts equally. Forecasts can share shocks, so the test clusters uncertainty by signal month across markets. Those pairs measure forecast accuracy. A claim about money still needs a trading rule, costs and a return series.
