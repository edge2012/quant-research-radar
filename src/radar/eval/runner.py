"""在预测、微调和统一评测入口中生成可复现产物。"""

import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from radar.adapters.base import BaseAdapter
from radar.artifacts import Run, fingerprint, frame_hash
from radar.catalog import Catalog, ModelEntry, ModelUnavailable
from radar.config import ExperimentConfig, FineTuneRequest
from radar.data import OHLC, read_data

from .backtest import NAV_COLUMNS, TRADE_COLUMNS, backtest, market_data
from .metrics import correlations, max_drawdown, sharpe, turnover
from .windows import walk_forward

PRED_COLUMNS = ["symbol", "timestamp", "value", "signal_timestamp", "step"]
SCORE_COLUMNS = ["timestamp", "symbol", "score", "label", "window"]
WARNING = "本结果为初步评测（n≈50），不构成统计显著结论。"


def _load(config: ExperimentConfig, catalog: Catalog, run: Run, expected: dict | None):
    """冻结数据及权重来源，校验输入，然后懒加载模型。"""
    entry = catalog.find(config.model, config.version)
    if entry.status != "ready":
        raise ModelUnavailable(f"模型当前不可执行：{entry.name}@{entry.version} ({entry.status})")
    path = config.dataset_path
    if path is None and expected is None:
        path = os.environ.get("RADAR_DATASET_PATH")
    if path is None and config.model != "mock":
        raise ValueError("须提供本地 dataset_path 或 RADAR_DATASET_PATH")
    weights_path = config.weights_path or entry.weights_path
    weights = catalog.path(weights_path) if weights_path else None
    path = catalog.path(path) if path else None
    run.config.update(
        dataset_path=catalog.recorded_path(path) if path else None,
        weights_path=catalog.recorded_path(weights) if weights else None,
    )

    started = perf_counter()
    data = read_data(path, config.symbols, config.seed, trading=run.operation == "eval")
    hashes = {
        "data_hash": fingerprint(path) if path is not None else frame_hash(data),
        "weights_hash": fingerprint(weights) if weights is not None else frame_hash(pd.DataFrame()),
    }
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes)
        if expected.get("model_entry") != entry.model_dump():
            raise ValueError("复现输入校验失败：model_entry")

    started = perf_counter()
    adapter = catalog.adapter(
        entry, weights, config.device, config.seed, config.horizon,
        lookback=config.lookback, sample_count=config.sample_count,
    )
    run.mark("adapter_load", started)
    return data, adapter, entry, hashes


def _history_by_symbol(data: pd.DataFrame, *, include_activity: bool = False) -> dict[str, pd.DataFrame]:
    """准备各标的的有效历史，按模型需要保留成交字段。"""
    if "suspended" in data:
        data = data.loc[~data["suspended"].fillna(False)]
    columns = OHLC + [column for column in ("volume", "amount") if include_activity and column in data]
    return {
        symbol: rows.set_index("timestamp")[columns].dropna(subset=OHLC)
        for symbol, rows in data.groupby("symbol")
    }


def _path(adapter: BaseAdapter, history: pd.DataFrame, date: pd.Timestamp, horizon: int) -> pd.Series:
    """检验 adapter 输出价格路径与时间戳。"""
    result = adapter.predict(history.copy())
    if not isinstance(result, pd.Series) or not isinstance(result.index, pd.DatetimeIndex):
        raise ValueError("adapter 必须返回以未来时间戳为索引的 Series")
    if len(result) != horizon or not np.isfinite(result).all() or (result <= 0).any():
        raise ValueError("adapter 必须返回 horizon 个有限正价格")
    if not result.index.is_unique or not result.index.is_monotonic_increasing or (result.index <= date).any():
        raise ValueError("adapter 返回的时间戳必须唯一、递增且晚于信号日")
    return result


def run_prediction(
    config: ExperimentConfig, catalog: Catalog, expected: dict | None = None,
) -> tuple[str, pd.DataFrame, dict]:
    """对每个标的最新历史生成路径并发布预测产物。"""
    run = Run(catalog, "predict", config.model_dump())
    data, adapter, entry, hashes = _load(config, catalog, run, expected)
    started = perf_counter()
    records = []
    histories = _history_by_symbol(data, include_activity=config.model == "kronos")
    for symbol in config.symbols:
        history = histories.get(symbol, pd.DataFrame()).tail(config.lookback)
        if len(history) < config.lookback:
            raise ValueError(f"{symbol} 的有效历史少于 lookback={config.lookback}")
        date = history.index[-1]
        path = _path(adapter, history, date, config.horizon)
        records.extend((symbol, day, float(value), date, step)
                       for step, (day, value) in enumerate(path.items(), 1))
    predictions = pd.DataFrame(records, columns=PRED_COLUMNS)
    run.mark("predict", started)
    meta = {
        "model": entry.name, "version": entry.version, "timeframe": config.timeframe,
        "lookback": config.lookback, "horizon": config.horizon,
        "dataset": "synthetic" if run.config["dataset_path"] is None else "local",
        "data_hash": hashes["data_hash"], "weights_hash": hashes["weights_hash"],
    }
    run.publish(
        predictions=predictions, trades=pd.DataFrame(columns=TRADE_COLUMNS),
        nav=pd.DataFrame(columns=NAV_COLUMNS),
        report=(f"# 预测 · {entry.name}@{entry.version}\n\n"
                f"标的数 {len(config.symbols)}，预测点数 {len(predictions)}。\n\n{WARNING}\n"),
        extra={"model_entry": entry.model_dump()}, **hashes,
    )
    return run.run_id, predictions, meta


def _label(rows: pd.DataFrame, dates: pd.DatetimeIndex) -> float:
    """求实际开盘间收益，计入持有期间现金分红和退市清偿。"""
    holding = rows.reindex(dates)
    first, last = holding.iloc[0], holding.iloc[-1]
    if pd.isna(first["open"]) or first["suspended"] or first["delisted"]:
        return float("nan")
    proceeds = 0.0
    for row in holding.iloc[1:].itertuples():
        if pd.notna(row.dividend):
            proceeds += row.dividend
        if pd.notna(row.delisted) and row.delisted:
            proceeds += 0.0 if pd.isna(row.settlement) else row.settlement
            return float(proceeds / first["open"] - 1)
    if pd.isna(last["open"]) or last["suspended"]:
        return float("nan")
    return float((last["open"] + proceeds) / first["open"] - 1)


def _evaluation_signals(data, calendar, dates, adapter, config):
    """逐日生成模型分数、标签和两条基线的目标名单。"""
    if config.top_n >= len(config.symbols):
        print(
            f"警告：top_n={config.top_n} ≥ 标的数 {len(config.symbols)}，"
            "model 与 momentum20 都会持有全部标的，两条策略将完全一致（信号无区分度）。",
            file=sys.stderr,
        )
    histories = _history_by_symbol(data, include_activity=config.model == "kronos")
    market = {symbol: rows.set_index("timestamp") for symbol, rows in data.groupby("symbol")}
    as_of = data.loc[data["in_universe"]].groupby("timestamp")["symbol"].agg(list)
    scores, predictions = [], []
    model_targets, momentum_targets, buy_hold_targets = {}, {}, {}
    for date, window_index in dates.items():
        symbols = as_of.get(date, [])
        if symbols and not buy_hold_targets:
            buy_hold_targets[date] = sorted(symbols)
        index = calendar.get_loc(date)
        future = calendar[index + 1:index + config.horizon + 1]
        ranked, momentum = [], []
        for symbol in symbols:
            historical = histories.get(symbol)
            if historical is None:
                continue
            if index >= 20:
                closes = historical["close"].reindex([calendar[index - 20], date])
                if closes.notna().all():
                    momentum.append((symbol, closes.iloc[-1] / closes.iloc[0] - 1))
            history = historical.loc[:date].tail(config.lookback)
            if len(history) < config.lookback or history.index[-1] != date:
                continue
            path = _path(adapter, history, date, config.horizon)
            score = float(path.iloc[-1] / path.iloc[0] - 1)
            label = _label(market[symbol], future)
            scores.append((date, symbol, score, label, window_index))
            predictions.extend(
                (symbol, target, float(value), date, step, score, label, window_index, predicted_date)
                for step, (target, (predicted_date, value)) in enumerate(zip(future, path.items()), 1)
            )
            ranked.append((symbol, score))
        # 无有效信号时延续持仓，避免数据缺口触发清仓。
        for ranking, targets in ((ranked, model_targets), (momentum, momentum_targets)):
            if ranking:
                ranking.sort(key=lambda item: (-item[1], item[0]))
                targets[date] = [symbol for symbol, _ in ranking[:config.top_n]]
    return (
        pd.DataFrame(predictions, columns=[*PRED_COLUMNS, "score", "label", "window", "adapter_timestamp"]),
        pd.DataFrame(scores, columns=SCORE_COLUMNS),
        {"model": model_targets, "momentum20": momentum_targets, "equal_weight_hold": buy_hold_targets},
    )


def _portfolio_metrics(nav: pd.DataFrame, initial_cash: float) -> dict:
    """汇总一条净值曲线的收益、费用、风险和成交指标。"""
    ending = nav["nav"].iloc[-1]
    fees = nav["cost"].sum()
    return {
        "年化净收益": (ending / initial_cash) ** (252 / len(nav)) - 1,
        "净 Sharpe": sharpe(nav["net_return"]),
        "最大回撤": max_drawdown(pd.concat([pd.Series([initial_cash]), nav["nav"]], ignore_index=True)),
        "换手": turnover(nav["amount"], nav["opening_nav"]),
        "毛利": ending - initial_cash + fees,
        "费用": fees,
        "净利": ending - initial_cash,
        "未知退市清偿数": int(nav["unknown_settlements"].sum()),
    }


def _fmt(value) -> str:
    """将缺失指标显示为短横线。"""
    return f"{value:.6g}" if pd.notna(value) else "—"


def _quality(scores, dates, nav, windows, portfolios, primary):
    """计算缺失截面、窗口淘汰线及样本晋升条件。"""
    test_dates = pd.DatetimeIndex(list(dates))
    pearson = correlations(scores, dates=test_dates)
    rank = correlations(scores, rank=True, dates=test_dates)
    diagnostics = []
    consecutive = 0
    eliminated = False
    for index, window in enumerate(windows):
        window_dates = [day for day, slot in dates.items() if slot == index]
        if not window_dates:
            continue
        rank_mean = rank.reindex(window_dates).mean()
        returns = nav.loc[(nav["strategy"] == primary) & nav["timestamp"].isin(window.test), "net_return"]
        window_sharpe = sharpe(returns)
        consecutive = consecutive + 1 if rank_mean < 0.02 or window_sharpe < 0 else 0
        eliminated |= consecutive >= 2
        diagnostics.append((index + 1, window.test[0].date(), len(window_dates), rank_mean, window_sharpe))

    model, stress = portfolios["model"], portfolios["model_stress"]
    promote = len(test_dates) >= 50 and all(
        model["年化净收益"] > portfolios[baseline]["年化净收益"]
        and model["净 Sharpe"] > portfolios[baseline]["净 Sharpe"]
        and model["最大回撤"] <= portfolios[baseline]["最大回撤"]
        and stress["年化净收益"] > portfolios[f"{baseline}_stress"]["年化净收益"]
        for baseline in ("momentum20", "equal_weight_hold")
    )
    status = "淘汰" if eliminated else "符合模拟盘门槛" if promote else "研究"
    return pearson, rank, diagnostics, status


def _report(entry, run, scores, dates, nav, windows, portfolios, primary) -> str:
    """渲染榜单、指标、窗口诊断及实际样本量。"""
    pearson, rank, diagnostics, status = _quality(scores, dates, nav, windows, portfolios, primary)
    metrics = portfolios[primary]
    dataset = "合成日频" if run.config["dataset_path"] is None else "本地日频快照"
    if dataset == "合成日频":
        status = f"合成演练 · {status}"
    paired = scores.dropna(subset=["score", "label"]).groupby("timestamp")
    constant = ((paired.size() >= 2) & (paired[["score", "label"]].nunique().min(axis=1) < 2)).sum()
    lines = [
        f"# 评测 · {entry.name}@{entry.version}", "",
        "| 模型 | 版本 | 论文 | 数据集 | IC | RankIC | 净 Sharpe | 最大回撤 | 换手 | 结论 | 状态 |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---|---|",
        f"| {entry.name} | {entry.version} | {entry.paper or '—'} | {dataset} | {_fmt(pearson.mean())} |"
        f" {_fmt(rank.mean())} | {_fmt(metrics['净 Sharpe'])} | {_fmt(metrics['最大回撤'])} |"
        f" {_fmt(metrics['换手'])} | 净利 {_fmt(metrics['净利'])} | {status} |",
        "", f"测试信号期数 {len(dates)}，有效 IC 截面 {pearson.count()}，"
        f"缺失截面 {pearson.isna().sum()}，其中常数截面 {constant}。",
        f"可配对标的样本 {scores['label'].count()}，缺失标签 {scores['label'].isna().sum()}。",
        "未知退市清偿按零入账，次数按策略列示。毛利按净利加回实际费用计算。",
        "", f"> {WARNING}", "", "## 组合指标", "",
        "| 策略 | " + " | ".join(metrics) + " |",
        "|---|" + "---:|" * len(metrics),
    ]
    lines.extend(f"| {name} | " + " | ".join(map(_fmt, values.values())) + " |"
                 for name, values in portfolios.items())
    lines += [
        "", "## 测试窗", "",
        "| 窗口 | 测试起日 | 信号数 | RankIC | 净 Sharpe |",
        "|---:|---|---:|---:|---:|",
    ]
    lines.extend(f"| {index} | {start} | {count} | {_fmt(ric)} | {_fmt(sr)} |"
                 for index, start, count, ric, sr in diagnostics)
    return "\n".join(lines) + "\n"


def run_evaluation(config: ExperimentConfig, catalog: Catalog, expected: dict | None = None) -> str:
    """运行冻结权重的滚动评测，连续撮合并写入七个结果文件。"""
    run = Run(catalog, "eval", config.model_dump())
    if config.rebalance_every > config.horizon:
        print(
            f"警告：rebalance_every={config.rebalance_every} > horizon={config.horizon}："
            "持仓会超过预测有效期，IC 与组合收益测的不是同一件事。建议两者相等。",
            file=sys.stderr,
        )
    data, adapter, entry, hashes = _load(config, catalog, run, expected)
    calendar = pd.DatetimeIndex(data["timestamp"].unique()).sort_values()
    all_windows = list(walk_forward(calendar, config.windows, config.horizon))
    if not all_windows:
        raise ValueError("行情长度不足以形成可结算的测试窗")
    if config.model != "mock" and not entry.released_at:
        raise ValueError("评测前须在注册表登记模型权重公开日 released_at")
    cutoffs = [
        pd.Timestamp(value).tz_localize(None).normalize()
        for value in (entry.released_at, entry.trained_through)
        if value
    ]
    windows = all_windows
    if cutoffs:
        bound = max(cutoffs)
        windows = [window for window in all_windows if window.test[0] > bound]
        if not windows:
            raise ValueError(
                f"没有测试窗晚于权重公开日/微调末日 {bound.date()}；"
                "请缩短 train/val 或补充更晚的行情"
            )
        if len(windows) < len(all_windows):
            print(
                f"提示：跳过 {len(all_windows) - len(windows)} 个测试期不晚于 {bound.date()} 的窗口"
                "（防止用到模型训练期的数据）",
                file=sys.stderr,
            )
    first_test = windows[0].test[0]
    start_index = calendar.get_loc(first_test)
    dates = {
        day: index for index, window in enumerate(windows) for day in window.test_signals
        if (calendar.get_loc(day) - start_index) % config.rebalance_every == 0
    }

    started = perf_counter()
    predictions, scores, targets = _evaluation_signals(data, calendar, dates, adapter, config)
    run.mark("signals", started)
    if predictions.empty:
        raise ValueError("可结算测试窗内没有符合 lookback 的预测样本")

    started = perf_counter()
    last_day = calendar.get_loc(max(dates)) + config.horizon
    trading_dates = calendar[start_index:last_day + 1]
    bars = market_data(data, calendar)
    all_trades, all_nav, portfolios = [], [], {}
    for stress in (False, True):
        scenario = config.model_copy(update={"costs": config.costs.model_copy(update={"stress": stress})})
        for strategy, orders in targets.items():
            name = f"{strategy}_stress" if stress else strategy
            trades, nav = backtest(bars, trading_dates, orders, scenario)
            all_trades.append(trades.assign(strategy=name))
            all_nav.append(nav.assign(strategy=name))
            portfolios[name] = _portfolio_metrics(nav, config.initial_cash)
    run.mark("backtest", started)
    started = perf_counter()
    nav = pd.concat(all_nav, ignore_index=True)
    report = _report(entry, run, scores, dates, nav, windows, portfolios,
                     "model_stress" if config.costs.stress else "model")
    run.mark("metrics", started)
    filled = [frame for frame in all_trades if not frame.empty]
    return run.publish(
        predictions=predictions, trades=pd.concat(filled, ignore_index=True) if filled else all_trades[0],
        nav=nav, report=report, extra={"model_entry": entry.model_dump()}, **hashes,
    )


def run_finetune(
    request: FineTuneRequest, catalog: Catalog, expected: dict | None = None,
    progress: Callable[[float], None] | None = None,
) -> str:
    """训练支持该能力的 adapter，并发布权重和复现记录。"""
    entry: ModelEntry = catalog.find(request.model, request.version)
    if entry.status != "ready":
        raise ModelUnavailable(f"模型当前不可微调：{entry.name}@{entry.version} ({entry.status})")
    run = Run(catalog, "finetune", request.model_dump())
    path = catalog.path(request.dataset_path)
    source_weights = catalog.path(entry.weights_path) if entry.weights_path else None
    run.config["dataset_path"] = catalog.recorded_path(path)
    started = perf_counter()
    data = read_data(path)
    hashes = {
        "data_hash": fingerprint(path),
        "weights_hash": fingerprint(source_weights) if source_weights is not None else frame_hash(pd.DataFrame()),
    }
    run.mark("data_and_weights", started)
    if expected is not None:
        run.verify(expected, **hashes)
        if expected.get("model_entry") != entry.model_dump():
            raise ValueError("复现输入校验失败：model_entry")
    started = perf_counter()
    adapter = catalog.adapter(entry, source_weights, request.config.device, request.config.seed)
    fit = getattr(adapter, "finetune", None)
    if fit is None:
        raise ModelUnavailable(f"模型未实现微调：{entry.name}@{entry.version}")
    run.mark("adapter_load", started)
    if progress is not None:
        progress(0.3)
    with tempfile.TemporaryDirectory(prefix="radar-finetune-") as temporary:
        weights = Path(temporary) / "weights"
        started = perf_counter()
        stats = fit(data, request.config.min_volatility, weights)
        checkpoint_hash = fingerprint(weights)
        run.mark("fit", started)
        if progress is not None:
            progress(0.8)
        return run.publish(
            predictions=pd.DataFrame(columns=PRED_COLUMNS), trades=pd.DataFrame(columns=TRADE_COLUMNS),
            nav=pd.DataFrame(columns=NAV_COLUMNS),
            report=(f"# 微调 · {entry.name}@{entry.version}\n\n"
                    f"可调用版本为 `{run.run_id}`。\n\n"
                    "| 训练统计 | 数值 |\n|---|---:|\n"
                    + "".join(f"| {key} | {_fmt(value)} |\n" for key, value in stats.items())
                    + f"\n> {WARNING}\n"),
            checkpoint=weights, extra={
                "checkpoint_hash": checkpoint_hash,
                "trained_through": data["timestamp"].max().date().isoformat(),
                "model_entry": entry.model_dump(),
            }, **hashes,
        )


def reproduce(manifest: Path, catalog: Catalog) -> str:
    """以清单中的配置重跑指定操作，校验源码、数据和初始权重。"""
    run = json.loads(manifest.read_text(encoding="utf-8"))
    if run["operation"] == "finetune":
        return run_finetune(FineTuneRequest.model_validate(run["config"]), catalog, run)
    config = ExperimentConfig.model_validate(run["config"])
    if run["operation"] == "predict":
        return run_prediction(config, catalog, run)[0]
    if run["operation"] == "eval":
        return run_evaluation(config, catalog, run)
    raise ValueError(f"未知运行类型：{run['operation']}")
