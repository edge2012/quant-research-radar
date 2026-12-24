# Evaluation methodology (v0.1)

[English](METHODOLOGY.md) | [简体中文](METHODOLOGY.zh-CN.md)

> **Does better ranking lead to excess returns after costs?**

## 0. Design principles

The evaluation layer is model-agnostic. Any model that implements the shared adapter contract follows the same protocol.

Adding a twentieth model should require zero changes to `eval/`.

## 1. Walk-forward windows

- Use 504 trading days for training, 63 for validation, and 63 for testing, with a step of 63. Truncate the final window.
- Fit parameters and scalers only on the training period. Select hyperparameters on the validation period and freeze them before testing begins.
- Drop training and validation samples whose labels extend beyond their respective periods.
- Assign each test signal to a window by its signal date t. Leave 6 days at the end for settlement and carry positions across windows.
- **Testing must start after the weights release date** to avoid overlap with dates the model may have seen during training.

## 2. Signals and labels

- Every 5 trading days, record a signal at the close on day t using constituent membership, market data, and corporate actions published by that time.
- Normalize each sample using only history. Verify that rewriting future data leaves historical scores unchanged.
- Score = predicted day 6 open / predicted day 1 open − 1.
- Label = the corresponding realized open-to-open return, including dividends.

## 3. Portfolio construction

- Select that day's top 30 CSI 300 constituents by score and weight them equally.
- Start with CNY 1 million and execute at the next day's open, **selling before buying**.
- Enforce 100-share lots, available cash, and a limit of 1% of the previous 20 days' average daily traded value.
- Reject orders on suspensions, buys at the upper price limit, and sells at the lower price limit. Carry existing positions or cash for unfilled orders and recalculate at the next rebalance.
- Value suspended holdings at the last available price. Apply the settlement amount on delisting and book unknown settlements at zero with disclosure.
- Keep historical delisted stocks in the portfolio records.

## 4. Costs

| Item | Default | Stress test |
|---|---|---|
| Commission | 3 bp per side | ×2 |
| Slippage | 5 bp per side | ×2 |
| Stamp tax (sell) | 5 bp | ×2 |

## 5. Metrics

- **IC** is the equally weighted mean of cross-sectional Pearson correlations between scores and labels for each period. Treat constant cross-sections as missing and report their count.
- **RankIC** is the Pearson correlation of ranks, averaging tied ranks.
- **Net Sharpe** uses a zero risk-free rate and equals √252 × mean(r) / standard deviation(r), where r is the daily return after costs.
- **Maximum drawdown** = max(1 − net asset value / running peak).
- **Turnover** is the mean daily one-way turnover, including days with no trades. Daily one-way turnover = total traded value of buys and sells / (2 × opening net asset value).

## 6. Baselines

- Top 30 by trailing 20-day momentum
- Equal-weight buy-and-hold across the full universe

RankIC measures ranking. Report gross profit, costs, and net profit separately.

## 7. Promotion criteria for GrinderAlpha paper trading

All criteria must be met.

1. At least 50 test periods.
2. Annualized net return and net Sharpe both exceed both baselines.
3. Maximum drawdown is no higher than either baseline.
4. Excess return remains positive at double the transaction costs.

Otherwise, report research results only.

## 8. Elimination threshold

Flag a model as eliminated if RankIC < 0.02 **or** net Sharpe < 0 in two consecutive windows.

## 9. Sample size warning

252 trading days yield about 50 test periods. This sample is small. A Sharpe ratio of 0.5 may occur by chance. Include the following statement in every report.

> This preliminary evaluation (n≈50) does not support statistically significant conclusions.

## 10. Compliance

- Evaluations are for research and do not constitute investment advice.
- Keep restricted data locally and publish only authorized summaries and checksums.
