# Kronos 想做什么

这份引入摘要依据作者自己的材料撰写，成文于任何本地测量之前。

## 1. 一句话定位

“Kronos is a family of decoder-only foundation models, pre-trained specifically for the "language" of financial markets—K-line sequences.” [README · Introduction]

直译：Kronos 是一系列仅含解码器的基础模型，专门针对金融市场的“语言”——K 线序列进行预训练。[README · Introduction]

## 2. 它把市场当成什么

作者把每根 K 线当作一个“词”。开、高、低、收、成交量、成交额逐列标准化，截到 [−5, 5]，再一起编码。二值球面量化（BSQ）把连续向量映射到可学习的离散码本。论文用 20 位表示一根，粗码用 10 位还原主要结构，细码用另 10 位补足残差，等于把从 2²⁰ 项中选一次拆成从 1,024 项中依次选两次。[论文 §3、表1、表11、附录C]

Transformer 根据历史预测下一根的粗码概率，再结合粗码预测细码概率。生成的码进入后续历史，逐根往前推。[论文 §3 式3–7]

作者认为，K 线信噪比低、非平稳性强，价量字段间有复杂的高阶依赖，通用时序模型的假设常与之不合。其预训练中金融数据占比小，波动率和合成序列等任务也少有覆盖。作者用联合编码保留价量关系，用量化舍去部分细微噪声。[论文 §1、附录H Q2]

## 3. 输出是什么形状

- 模型给出下一步的条件概率。连续抽样 H 步得一条路径，重复 N 次得一组可能的未来。分词器的解码器把码还原为连续值，预测器反标准化回原单位。[论文 §3 图3、Inference；README · Making Forecasts]
- `predict` 返回以未来时间戳为索引的 H 行六列表，列为开、高、低、收、量、额。`sample_count` 为 1 时是一条路径，多条时取均值。示例用温度 T=1、核采样 top_p=0.9、N=1。[README · Generate Forecasts]
- 论文按（T，top-p，N）设置：价格、收益、投资模拟均为（0.6，0.90，10），已实现波动率为（0.9，0.90，1），合成为（1，0.95，1）。[论文 表6]
- demo 用 30 条路径形成经验分布，橙线是均值，阴影是全部预测范围。页面另报 24 小时后价格高于最近价格的概率，以及未来 24 小时波动率超过近期历史水平的概率。[demo 页面 · Methodology Overview、Dashboard]

## 4. 作者列出的用途清单

下表“预测集”含九地股票、币安全部现货交易对和逾千外汇对。[论文 附录D · Assets]

| 用途 | 作者给的证据 | 证据在材料里的位置 |
|---|---|---|
| 零样本预测价格序列 | 预测集逐列预测开高低收，对照从头训练的 iTransformer、零样本 TimeMOE 等 | [论文 摘要、附录D、表14–15] |
| 预测成交量、展示价量路径 | 中国电影、泡泡玛特、英伟达、BTC/USDT 永续、宝马的收盘价和量，与 DLinear 等并图 | [论文 附录G 图15–19] |
| 预测区间收益 | 预测集用预测期末收盘价除以历史末收盘价再减一，对照 iTransformer、TimeMOE 等 | [论文 附录D 式11、表16–17] |
| 估计已实现波动率 | 预测集对预测期内相邻收盘价的对数收益求平方和，另对照 ARCH、GARCH | [论文 附录D 式12、表18–19] |
| 合成 K 线、训练下游预测器 | 上海、台湾股票及加密、外汇，每组每频率生成 6,000 条。比较分布、用 LSTM 辨真假及合成训练、真实测试，对照 DiffusionTS、TimeVAE、TimeGAN | [论文 §4、附录D、表20–21] |
| 股票排序、组合回测 | Qlib 沪深300／中证800，未来十日预测收盘价均值相对当日收盘价的收益作信号。每日等权做多前 50／200 只，日换股上限 5／10 只，至少持有五天。对照 TimeXer、Chronos 等 | [论文 附录D 式13、表10] |
| 分析典型与极端形态 | 宁德时代五分钟线重建，替换末码比较常用、少用、未用码解出的形态 | [论文 附录H Q2、图11–12] |
| 概率看板 | BTC/USDT 均值、范围和两项概率，未列基线 | [demo 页面] |
| 自有任务微调、多资产或多时段批预测 | A 股日线微调和 Top-K 示例，另给批调用和六列输出示例。未列批处理对照 | [README · News、Making Forecasts、Finetuning] |
| 组合优化、因子中性化、动态仓位和风控 | README 列为生产环节，举例止损止盈。论文将风险管理列为金融任务背景 | [README · From Demo to Production；论文 §1] |
| 仅 demo／README 提到且论文无对应实验 | 30 条路径的看板及两项概率、自有数据微调流程、批接口、成交额输出、因子中性化与动态仓位及止损止盈 | [demo 页面；README · Making Forecasts、Finetuning；论文 §4、附录D、G] |

## 5. 作者没有声称的

- **市场与频率**　预训练逾 120 亿根，覆盖股票、期货、加密、外汇等，频率为 1、5、15、30 分钟、小时、日、周。作者举过用日线预测周、月的例子。对任意市场、频率的适用保证，材料未提及。[论文 §3、附录C、表13]
- **样本外**　预训练截至 2024 年 6 月，各任务测试从 7 月开始。股票中印尼、马来西亚、台湾列为分布外，其余六地列为分布内。此后持续有效的保证，材料未提及。[论文 附录D · Forecasting Task Setup]
- **成本与执行**　论文模拟每笔计 0.15% 成本。README 提及滑点和市场冲击，具体拆算、实盘下单及成交规则材料未提及。作者明确将微调流程限定为简化示例。[论文 附录D · Parameters and Costs；README · Disclaimer、From Demo to Production]
- **失效条件**　预训练清洗会按跳价切段，过滤持续低流动性和价格停滞片段。模型何时失效、何时停用，材料未提及。[论文 附录B 算法1、§5]

## 6. 三份材料之间的一致与矛盾

**规格**（参数量／上下文根数）[README · Model Zoo；论文 表1、§3 Model Training；demo 页面]

| 型号 | README | 论文 |
|---|---|---|
| mini | 4.1M／2048 | 未列，demo 写 4M |
| small | 24.7M／512 | 24.7M／512 |
| base | 102.3M／512 | 102.3M／512 |
| large | 499.2M／512 | 499.2M／512 |

README 称全部可从 Hub 获取，但表中 large 开源栏为 ❌，未给权重链接。交易所数在 README 和 demo 写“超过 45”，论文摘要及 §3 写“45”。[README · Model Zoo、开篇；demo 页面 · About；论文 摘要、§3]

**分布外口径**　附录D 列为分布外的三地交易所也都出现在附录B 引用的预训练数据统计表中。预训练时是否整所剔除，材料未提及。[论文 附录B、表13、附录D · Assets]

**窗口**　以下为历史根数→未来根数。demo 用 mini、币安 BTC/USDT 小时线 360→24。README 示例用 small、上海五分钟线 400→120。[demo 页面；README · Making Forecasts]

论文五项主实验均列 small、base、large。三项预测的 5／10／15／20／40 分钟线依次为 480→96、240→48、160→32、120→24、90→24，1／2／4 小时线为 80→12、60→12、90→18，日线 40→12。合成用十五分钟线 120→96、日线 96→35，投资模拟用日线 90→10。另有 BTC/USDT 永续十五分钟线 360→120 的展示图。[论文 表8、10、14–21、附录D、图18]

**输入**　README 简介写 OHLCV，接口必填 OHLC，量额可选，批接口缺项补零。论文按六字段建模，量额缺失补零，训练还随机把 5% 样本的量额同时置零，加密和外汇预测实验只给 OHLC。六字段表示与允许缺量额相容。[README · Introduction、Prepare Input Data、Generate Forecasts；论文 附录B–D]

**时间**　2026-12-25 读取的页面标注 Last Updated (UTC) 为 2026-07-04 11:00:26。前者是读取日期，后者是页面所示更新时间。原因材料未提及。[demo 页面 · Source、Dashboard]

## 7. 一个使用者要自己补什么

- **推理**　准备 Python 3.10+ 和依赖，选配权重与分词器（mini 配 2k，其余配 base），提供历史表及历史、未来时间戳，定回看长度、预测长度和采样参数。超长历史会截断，批内历史长度和预测长度须分别一致。[README · Installation、Model Zoo、Making Forecasts]
- **训练**　论文给清洗、重采样与训练参数，完整预训练语料下载入口和从头预训练脚本材料未提及。[论文 附录B–C；README · Getting Started、Finetuning]
- **微调**　自备本地 Qlib 日线，配置路径、标的、日期和超参数。脚本负责切分数据，支持用 torchrun 多卡依次微调分词器和预测器，再生成信号做简单 Top-K 回测。换数据源或格式须改加载和预处理。[README · Finetuning 步骤1–4、From Demo to Production]
- **产品**　作者称示例信号是原始预测。组合约束、风险暴露处理、仓位规则与交易摩擦建模留给使用者。demo 的“近期”波动率窗口及两项概率的完整计算代码材料未提及。[README · From Demo to Production；demo 页面 · Dashboard]

## 8. 原文摘录

1. “It is designed to serve as a unified model for diverse quantitative finance tasks.”  
   它旨在作为多种量化金融任务的统一模型。[demo 页面 · About The Kronos Project]

2. “Each K-line item (OHLCVA) is treated as an individual instance and quantized into a discrete token.”  
   每根 K 线（OHLCVA）都被视为一个独立实例，并量化成一个离散 token。[论文 §3 · Methodology]

3. “Each token is composed of a coarse-grained subtoken and a fine-grained subtoken.”  
   每个 token 由一个粗粒度子 token 和一个细粒度子 token 组成。[论文 §3 · Methodology]

4. “At inference time, we generate future token sequences autoregressively, analogous to text generation.”  
   推理时，我们以自回归方式生成未来的 token 序列，类似于文本生成。[论文 §3 · Inference]

5. “By leveraging stochastic sampling, Kronos can generate multiple distinct future trajectories from the same context.”  
   借助随机采样，Kronos 可以从同一上下文生成多条不同的未来轨迹。[论文 §4 · Test-Time Scaling]

6. “The orange line is the mean of multiple Monte Carlo simulations, and the shaded area represents the full range of predicted outcomes, indicating forecast uncertainty.”  
   橙线是多次蒙特卡洛模拟的均值，阴影区域表示预测结果的全部范围，体现预测的不确定性。[demo 页面 · 24-Hour Probabilistic Forecast]

7. “For cryptocurrency and forex assets, we intentionally exclude volume and amount fields, providing only the OHLC price series.”  
   对加密货币和外汇资产，我们有意排除成交量和成交额字段，只提供开高低收价格序列。[论文 附录D · Assets]

8. “The experimental tasks span predictive applications (price series, return and realized volatility forecasting), generative capabilities (synthetic K-line generation), and an investment simulation to gauge real-world applicability.”  
   实验任务涵盖预测应用（价格序列、收益和已实现波动率预测）、生成能力（合成 K 线生成），以及用于衡量现实适用性的投资模拟。[论文 §4 · Experimental Setup]

9. “On each trading day, all stocks in the investment universe are ranked based on their predicted return signal.”  
   每个交易日，投资范围内的所有股票都按其预测收益信号排序。[论文 附录D · Strategy]

10. “The signals generated by the model in this demo are raw predictions.”  
    在这个示例中，模型生成的信号是原始预测。[README · Raw Signals vs. Pure Alpha]

11. “It is a simplified example and not a production-ready quantitative trading system.”  
    这是一个简化示例，并非可直接投产的量化交易系统。[README · Finetuning · Disclaimer]
