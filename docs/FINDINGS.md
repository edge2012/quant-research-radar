# Verdicts

[简体中文](FINDINGS.zh-CN.md) · [Why panels?](POWER.md)

Both trials are exploratory. Dates refer to the [panel results commit](https://github.com/edge2012/quant-research-radar/commit/f3b7786b9cc80544d02d648f364fd5e22bbddf40) and the [dated ranking report](trials/a-share-ranking-results.md). pp means percentage points.

| Date | Model & weights | Use vs baseline | Gain / floor F | Status | Receipt |
|---|---|---|---|---|---|
| 2026-12-26 | `kronos@small` | Endpoint vs no change | −4.65 / 0.43625 pp · t −9.35 | worse than baseline | [Endpoint](#endpoint) |
| 2026-12-26 | `kronos@small` | Volatility vs trailing 20 | −1.56 / 0.09723 pp · t −9.49 | not comparable | [Volatility](#volatility) |
| 2026-12-26 | `kronos@small` | Path vs constant drift | −0.025 / 0.05907 RankIC · t −0.67 | not comparable | [Path](#path) |
| 2026-12-25 | `kronos@small` | A-share top 20 vs full pool | −0.36 / 0.4077 pp net · t −0.66 · 11/30 positive | cannot determine | [Ranking](#ranking) |

`not comparable` means we measured the registered quantity on the averaged path while the authors score each sample separately, so the number describes our pipeline and cannot establish model performance.

The [panel](trials/panel-4market-forecast-results.md) reports pooled effects. The [portfolio rule](trials/a-share-ranking-results.md) stops at `cannot determine` when absolute mean net excess falls below F. The [power note](POWER.md) explains the difference between a threshold and detection odds.

## Receipts

<a id="endpoint"></a>

[Endpoint results](trials/panel-4market-forecast-results.md) · [Scatter](../figures/panel-endpoint.svg)

> kronos@small · daily, lookback 90, horizon 10 · 4 markets · 1,875 pairs · endpoint −4.65pp vs no change (t −9.35, F 0.43625pp) · worse than baseline

<a id="volatility"></a>

[Volatility results](trials/panel-4market-forecast-results.md) · [Scatter](../figures/panel-volatility.svg)

> kronos@small · daily, lookback 90, horizon 10 · 4 markets · 1,875 pairs · volatility −1.56pp vs trailing 20 (t −9.49, F 0.09723pp) · not comparable · measured on the averaged path, not the authors' per-sample quantity

<a id="path"></a>

[Path results](trials/panel-4market-forecast-results.md)

> kronos@small · daily, lookback 90, horizon 10 · 4 markets · 1,875 pairs · path RankIC −0.025 vs constant drift (t −0.67, F 0.05907) · not comparable · measured on the averaged path, not the authors' per-sample quantity

<a id="ranking"></a>

[Ranking results](trials/a-share-ranking-results.md) · [Configuration](trials/a-share-ranking.md)

> kronos@small · A shares, monthly, top 20 of 50 equal weight, 0.2% round trip · 30 out-of-sample periods · mean net excess −0.36pp vs full-pool equal weight (t −0.66, F 0.4077pp, 11/30 positive) · cannot determine

## How to add a verdict

Follow [MODEL-INTAKE](MODEL-INTAKE.md). Prepend one row per weights version, configuration and use. Link a copyable receipt to the registration and recomputable results. Preserve earlier rows.
