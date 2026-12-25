# What Kronos sets out to do

This intake summary draws on the authors’ own material and was written before any local measurement.

## 1. Positioning in one sentence

“Kronos is a family of decoder-only foundation models, pre-trained specifically for the "language" of financial markets—K-line sequences.” [README · Introduction]

In other words, Kronos is a family of decoder-only foundation models pre-trained specifically on K-line sequences, the “language” of financial markets. [README · Introduction]

## 2. How it represents the market

The authors treat each K-line bar as a “word.” They standardize open, high, low, close, volume and traded amount column by column, clip the values to [−5, 5], then encode them jointly. Binary spherical quantization (BSQ) maps continuous vectors to a learnable discrete codebook. The paper uses 20 bits per bar. A 10-bit coarse code reconstructs the main structure and a further 10-bit fine code captures the residual. This splits one choice among 2²⁰ entries into two successive choices among 1,024 entries each. [paper §3, Table 1, Table 11, Appendix C]

The Transformer uses the history to predict coarse-code probabilities for the next bar, then conditions on the coarse code as well to predict fine-code probabilities. The generated codes become part of the history as generation advances one bar at a time. [paper §3 Eqs. 3–7]

The authors argue that K-lines have a low signal-to-noise ratio, strong nonstationarity and complex higher-order dependencies between price and volume fields. The assumptions of general time-series models often fit these properties poorly. Financial data account for a small share of those models’ pre-training data, and they rarely cover tasks such as volatility estimation and synthetic sequence generation. The authors use joint encoding to preserve price–volume relationships and quantization to discard some fine-scale noise. [paper §1, Appendix H Q2]

## 3. What shape the output takes

- The model gives conditional probabilities for the next step. Sampling H successive steps yields one path. Repeating this N times yields a set of possible futures. The tokenizer’s decoder converts codes back to continuous values, and the predictor reverses standardization to restore the original units. [paper §3 Fig. 3, Inference, README · Making Forecasts]
- `predict` returns an H-row, six-column table indexed by future timestamps, with open, high, low, close, volume and traded amount. With `sample_count` set to 1 it returns one path. With multiple paths it returns their mean. The example uses temperature T=1, nucleus sampling top_p=0.9 and N=1. [README · Generate Forecasts]
- The paper sets (T, top-p, N) to (0.6, 0.90, 10) for price, return and investment simulation, (0.9, 0.90, 1) for realized volatility and (1, 0.95, 1) for synthesis. [paper Table 6]
- The demo forms an empirical distribution from 30 paths. The orange line shows the mean and the shading spans the full forecast range. The page also reports the probability that the price in 24 hours will exceed the latest price and the probability that volatility over the next 24 hours will exceed its recent historical level. [demo page · Methodology Overview, Dashboard]

## 4. Uses listed by the authors

The “forecasting set” below covers stocks in nine markets, all Binance spot trading pairs and over a thousand foreign exchange pairs. [paper Appendix D · Assets]

| Use | Evidence the authors provide | Location |
|---|---|---|
| Zero-shot price series forecasting | On the forecasting set, forecasts for each of the open, high, low and close columns, compared with iTransformer trained from scratch, zero-shot TimeMOE and others | [paper Abstract, Appendix D, Tables 14–15] |
| Forecasting volume and displaying price and volume paths | Plots of closing price and volume for China Film, Pop Mart, NVIDIA, BTC/USDT perpetuals and BMW alongside DLinear and others | [paper Appendix G Figs. 15–19] |
| Forecasting period returns | On the forecasting set, the predicted closing price at the end of the horizon divided by the last historical close, minus one, compared with iTransformer, TimeMOE and others | [paper Appendix D Eq. 11, Tables 16–17] |
| Estimating realized volatility | On the forecasting set, the sum of squared log returns between consecutive closes within the forecast horizon, with additional comparisons against ARCH and GARCH | [paper Appendix D Eq. 12, Tables 18–19] |
| Synthesizing K-lines and training downstream forecasters | For Shanghai stocks, Taiwan stocks, crypto and foreign exchange, 6,000 sequences per group per frequency. Distribution comparisons, LSTM discrimination between real and synthetic data, and training on synthetic data with testing on real data. Comparators include DiffusionTS, TimeVAE and TimeGAN | [paper §4, Appendix D, Tables 20–21] |
| Ranking stocks and backtesting portfolios | Qlib CSI 300 / CSI 800. The signal is the return of the mean predicted close over the next ten days relative to today’s close. Each day the strategy goes long the top 50 / 200 stocks at equal weights, replacing at most 5 / 10 stocks per day with a minimum holding period of five days. Comparators include TimeXer and Chronos | [paper Appendix D Eq. 13, Table 10] |
| Analyzing typical and extreme patterns | Reconstruction of CATL five-minute bars, replacing the final code to compare patterns decoded from frequently used, rarely used and unused codes | [paper Appendix H Q2, Figs. 11–12] |
| Probability dashboard | BTC/USDT mean, range and two probabilities. No baseline listed | [demo page] |
| Fine-tuning for custom tasks and batch forecasting across assets or time periods | A-share daily fine-tuning and Top-K example, plus examples of batch calls and six-column output. No batch comparison listed | [README · News, Making Forecasts, Finetuning] |
| Portfolio optimization, factor neutralization, dynamic position sizing and risk control | The README lists these as production steps and gives stop-loss and take-profit examples. The paper mentions risk management as background on financial tasks | [README · From Demo to Production, paper §1] |
| Mentioned only in the demo or README, with no corresponding paper experiment | The 30-path dashboard and its two probabilities, fine-tuning workflow for custom data, batch interface, traded amount output, factor neutralization, dynamic position sizing, stop-loss and take-profit rules | [demo page, README · Making Forecasts, Finetuning, paper §4, Appendices D, G] |

## 5. What the authors do not claim

- **Markets and frequencies** Pre-training covers over 12 billion bars across stocks, futures, crypto, foreign exchange and other markets at 1, 5, 15 and 30 minutes, hourly, daily and weekly frequencies. The authors give examples of using daily bars to forecast weeks and months ahead. The material gives no guarantee of applicability to arbitrary markets or frequencies. [paper §3, Appendix C, Table 13]
- **Out of sample** Pre-training runs through June 2024. Testing for each task starts in July. For stocks, the authors classify Indonesia, Malaysia and Taiwan as out of distribution and the other six markets as in distribution. The material gives no guarantee of continued effectiveness thereafter. [paper Appendix D · Forecasting Task Setup]
- **Costs and execution** The paper’s simulation charges 0.15% per trade. The README mentions slippage and market impact. The material gives no detailed breakdown or rules for live order placement and fills. The authors explicitly limit the fine-tuning workflow to a simplified example. [paper Appendix D · Parameters and Costs, README · Disclaimer, From Demo to Production]
- **Failure conditions** Pre-training data cleaning splits sequences at price jumps and filters out periods of persistently low liquidity and stagnant prices. The material does not specify when the model fails or when to stop using it. [paper Appendix B Algorithm 1, §5]

## 6. Where the three sources agree and disagree

**Specifications** (parameter count / context in bars) [README · Model Zoo, paper Table 1, §3 Model Training, demo page]

| Model | README | Paper |
|---|---|---|
| mini | 4.1M / 2048 | Unlisted, demo says 4M |
| small | 24.7M / 512 | 24.7M / 512 |
| base | 102.3M / 512 | 102.3M / 512 |
| large | 499.2M / 512 | 499.2M / 512 |

The README says all models are available from the Hub, but its table marks large ❌ in the open-source column and gives no weights link. The README and demo say “over 45” exchanges. The paper’s abstract and §3 say “45.” [README · Model Zoo, opening, demo page · About, paper Abstract, §3]

**Out-of-distribution definition** The exchanges in all three markets classified as out of distribution in Appendix D also appear in the pre-training data statistics table cited in Appendix B. The material does not say whether entire exchanges were excluded during pre-training. [paper Appendix B, Table 13, Appendix D · Assets]

**Windows** The notation below gives historical bars → future bars. The demo uses mini on Binance BTC/USDT hourly bars at 360→24. The README example uses small on Shanghai five-minute bars at 400→120. [demo page, README · Making Forecasts]

All five main experiments in the paper list small, base and large. For the three forecasting tasks, 5 / 10 / 15 / 20 / 40-minute bars use 480→96, 240→48, 160→32, 120→24 and 90→24 respectively. The 1 / 2 / 4-hour bars use 80→12, 60→12 and 90→18 respectively, and daily bars use 40→12. Synthesis uses fifteen-minute bars at 120→96 and daily bars at 96→35. The investment simulation uses daily bars at 90→10. A separate figure shows BTC/USDT perpetuals on fifteen-minute bars at 360→120. [paper Tables 8, 10, 14–21, Appendix D, Fig. 18]

**Inputs** The README introduction says OHLCV. The interface requires OHLC, makes volume and traded amount optional and fills missing fields with zeros in batch calls. The paper models six fields, fills missing volume and amount with zeros and randomly sets both to zero in 5% of training samples. The crypto and foreign exchange forecasting experiments supply only OHLC. The six-field representation accommodates missing volume and amount. [README · Introduction, Prepare Input Data, Generate Forecasts, paper Appendices B–D]

**Timing** The page read on 2026-12-25 showed Last Updated (UTC) as 2026-07-04 11:00:26. The former is the access date and the latter the update time displayed on the page. The material gives no reason for the difference. [demo page · Source, Dashboard]

## 7. What users must supply themselves

- **Inference** Set up Python 3.10+ and dependencies, pair weights with a tokenizer (2k for mini, base for the others), supply a historical table and historical and future timestamps, and choose the lookback, forecast length and sampling parameters. Overlong histories are truncated. Within a batch, histories must have equal lengths and forecasts must have equal lengths. [README · Installation, Model Zoo, Making Forecasts]
- **Training** The paper gives cleaning, resampling and training parameters. The material mentions neither a download location for the full pre-training corpus nor a script for pre-training from scratch. [paper Appendices B–C, README · Getting Started, Finetuning]
- **Fine-tuning** Supply local daily Qlib data and configure paths, instruments, dates and hyperparameters. The scripts split the data, support multi-GPU fine-tuning of the tokenizer followed by the predictor with torchrun, then generate signals for a simple Top-K backtest. Changing data sources or formats requires changes to loading and preprocessing. [README · Finetuning steps 1–4, From Demo to Production]
- **Product** The authors describe the example signals as raw predictions. They leave portfolio constraints, risk exposure management, position sizing rules and trading friction modeling to users. The material gives neither the demo’s “recent” volatility window nor the full code for computing the two probabilities. [README · From Demo to Production, demo page · Dashboard]

## 8. Verbatim excerpts

1. “It is designed to serve as a unified model for diverse quantitative finance tasks.” [demo page · About The Kronos Project]
2. “Each K-line item (OHLCVA) is treated as an individual instance and quantized into a discrete token.” [paper §3 · Methodology]
3. “Each token is composed of a coarse-grained subtoken and a fine-grained subtoken.” [paper §3 · Methodology]
4. “At inference time, we generate future token sequences autoregressively, analogous to text generation.” [paper §3 · Inference]
5. “By leveraging stochastic sampling, Kronos can generate multiple distinct future trajectories from the same context.” [paper §4 · Test-Time Scaling]
6. “The orange line is the mean of multiple Monte Carlo simulations, and the shaded area represents the full range of predicted outcomes, indicating forecast uncertainty.” [demo page · 24-Hour Probabilistic Forecast]
7. “For cryptocurrency and forex assets, we intentionally exclude volume and amount fields, providing only the OHLC price series.” [paper Appendix D · Assets]
8. “The experimental tasks span predictive applications (price series, return and realized volatility forecasting), generative capabilities (synthetic K-line generation), and an investment simulation to gauge real-world applicability.” [paper §4 · Experimental Setup]
9. “On each trading day, all stocks in the investment universe are ranked based on their predicted return signal.” [paper Appendix D · Strategy]
10. “The signals generated by the model in this demo are raw predictions.” [README · Raw Signals vs. Pure Alpha]
11. “It is a simplified example and not a production-ready quantitative trading system.” [README · Finetuning · Disclaimer]
