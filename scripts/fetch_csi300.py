#!/usr/bin/env python3
"""从 baostock 拉取沪深300当前成分的日线快照（前复权）。

相对东财的优势：不限流（东财按 IP 限流），且直接给真实 `tradestatus`（停牌）
与 `isST`（5% 限价）。

⚠️ 数据局限（必须随任何结论一起说明）
- 成分是「当前」成分（拉取日），不含历史调仓与被剔除/退市标的 → **幸存者偏差**。
  任何多头回测收益会被系统性高估；截面排序（IC）受影响相对小，但不为零。
- 价格为**前复权**，按拉取日冻结，便于复现。
- 结论：这份数据只够「链路验证 + 方向参考」；可发布结论需要带历史成分的数据源。

用法：
    uv run --with baostock scripts/fetch_csi300.py [--start 2023-01-01] [--end 2026-12-31]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd


def to_symbol(code: str) -> str:
    """baostock 'sh.600000' → 仓库口径 '600000.SH'。"""
    market, num = code.split(".")
    return f"{num}.{'SH' if market == 'sh' else 'SZ' if market == 'sz' else 'BJ'}"


def limit_pct(num: str, is_st: bool) -> float:
    """按板块 / ST 给涨跌停幅度（百分比）。"""
    if is_st:
        return 5.0
    if num.startswith(("300", "301", "688")):
        return 20.0
    if num.startswith(("8", "4")):
        return 30.0
    return 10.0


def _f(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def fetch_one(bs, code: str, start: str, end: str) -> pd.DataFrame | None:
    """拉单只前复权日线，error_code 非 0 时重试；仍失败返回 None。"""
    fields = "date,open,high,low,close,volume,amount,tradestatus,pctChg,isST"
    for attempt in range(3):
        rs = bs.query_history_k_data_plus(
            code, fields, start_date=start, end_date=end, frequency="d", adjustflag="2",
        )
        if rs.error_code != "0":
            if attempt == 2:
                print(f"  {code} 失败：{rs.error_code} {rs.error_msg}", file=sys.stderr)
                return None
            time.sleep(0.5 + attempt)
            continue
        rows = []
        while rs.next():
            rows.append(rs.get_row_data())
        if not rows:
            return None
        num = code.split(".")[1]
        frame = pd.DataFrame(rows, columns=fields.split(","))
        frame = frame[frame["date"].astype(str).str.len() > 0]
        if frame.empty:
            return None
        st = frame["isST"].astype(str) == "1"
        thr = pd.Series([limit_pct(num, s) for s in st], index=frame.index)
        pct = frame["pctChg"].map(_f)
        return pd.DataFrame({
            "timestamp": pd.to_datetime(frame["date"]),
            "symbol": to_symbol(code),
            "open": frame["open"].map(_f),
            "high": frame["high"].map(_f),
            "low": frame["low"].map(_f),
            "close": frame["close"].map(_f),
            "volume": frame["volume"].map(_f),
            "amount": frame["amount"].map(_f),
            "in_universe": True,
            "suspended": frame["tradestatus"].astype(str) == "0",
            "limit_up": pct >= thr - 0.2,
            "limit_down": pct <= -(thr - 0.2),
        })
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default="2026-12-31")
    parser.add_argument("--out", default="data/raw/csi300.parquet")
    parser.add_argument("--config", default="configs/kronos-csi300.yaml")
    parser.add_argument("--top-n", type=int, default=25)
    args = parser.parse_args()

    import baostock as bs

    login = bs.login()
    if login.error_code != "0":
        print(f"baostock 登录失败：{login.error_msg}", file=sys.stderr)
        return 1

    rs = bs.query_hs300_stocks()
    codes = []
    while rs.next():
        codes.append(rs.get_row_data()[1])  # updateDate, code, code_name
    print(f"沪深300当前成分 {len(codes)} 只（当前成分，存在幸存者偏差）", flush=True)

    frames, failed = [], []
    for n, code in enumerate(codes, 1):
        frame = fetch_one(bs, code, args.start, args.end)
        if frame is None:
            failed.append(code)
        else:
            frames.append(frame)
        if n % 50 == 0:
            print(f"  进度 {n}/{len(codes)}  成功 {len(frames)}  失败 {len(failed)}", flush=True)
    bs.logout()

    if not frames:
        print("没有任何数据，退出。", file=sys.stderr)
        return 1

    data = pd.concat(frames, ignore_index=True).sort_values(["symbol", "timestamp"]).reset_index(drop=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(out, index=False)

    symbols = sorted(data["symbol"].unique())
    cfg = Path(args.config)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        "model: kronos\n"
        "version: small\n"
        "symbols: [" + ", ".join(symbols) + "]\n"
        f"top_n: {args.top_n}\n"
        "lookback: 128\n"
        "horizon: 10\n"
        "sample_count: 1\n"
        "device: auto\n"
        "rebalance_every: 10\n"
        f"dataset_path: {args.out}\n"
        "windows: {train: 504, val: 63, test: 63, step: 63}\n",
        encoding="utf-8",
    )

    span = (data["timestamp"].min().date(), data["timestamp"].max().date())
    print(f"写入 {out}  {len(data):,} 行 / {len(symbols)} 只 / {span[0]} → {span[1]}", flush=True)
    print(f"生成配置 {cfg}（top_n={args.top_n}, rebalance_every=63）", flush=True)
    if failed:
        print(f"失败 {len(failed)} 只（已跳过）：{', '.join(failed[:20])}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
