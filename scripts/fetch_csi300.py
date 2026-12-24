#!/usr/bin/env python3
"""Fetch a daily snapshot of the current CSI 300 constituents from baostock (forward-adjusted).

baostock has no rate limit (East Money limits requests by IP) and supplies
actual `tradestatus` (suspensions) and `isST` (5% price limit) fields.

Disclose these data limitations with any findings.
- The snapshot uses constituents as of the fetch date and omits past changes and removed or delisted stocks, creating **survivorship bias**.
  This systematically overstates long-only backtest returns and has a smaller but nonzero effect on cross-sectional ranking (IC).
- Prices are **forward-adjusted** and frozen as of the fetch date for reproducibility.
- Use this data to verify the pipeline and get a directional indication. Publishable findings require historical constituents.

Usage
    uv run --with baostock scripts/fetch_csi300.py [--start 2023-01-01] [--end 2026-12-31]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd


def to_symbol(code: str) -> str:
    """Convert baostock 'sh.600000' to the project format '600000.SH'."""
    market, num = code.split(".")
    return f"{num}.{'SH' if market == 'sh' else 'SZ' if market == 'sz' else 'BJ'}"


def limit_pct(num: str, is_st: bool) -> float:
    """Return the daily price limit as a percentage by board and ST status."""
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
    """Fetch forward-adjusted daily bars for one stock. Retry if error_code differs from 0 and return None if retries fail."""
    fields = "date,open,high,low,close,volume,amount,tradestatus,pctChg,isST"
    for attempt in range(3):
        rs = bs.query_history_k_data_plus(
            code, fields, start_date=start, end_date=end, frequency="d", adjustflag="2",
        )
        if rs.error_code != "0":
            if attempt == 2:
                print(f"  {code} failed: {rs.error_code} {rs.error_msg}", file=sys.stderr)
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
        print(f"baostock login failed: {login.error_msg}", file=sys.stderr)
        return 1

    rs = bs.query_hs300_stocks()
    codes = []
    while rs.next():
        codes.append(rs.get_row_data()[1])  # updateDate, code, code_name
    print(f"Current CSI 300 constituents: {len(codes)} (current membership introduces survivorship bias)", flush=True)

    frames, failed = [], []
    for n, code in enumerate(codes, 1):
        frame = fetch_one(bs, code, args.start, args.end)
        if frame is None:
            failed.append(code)
        else:
            frames.append(frame)
        if n % 50 == 0:
            print(f"  Progress {n}/{len(codes)}  Succeeded {len(frames)}  Failed {len(failed)}", flush=True)
    bs.logout()

    if not frames:
        print("No data fetched. Exiting.", file=sys.stderr)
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
    print(f"Wrote {out}  {len(data):,} rows / {len(symbols)} stocks / {span[0]} → {span[1]}", flush=True)
    print(f"Wrote config {cfg} (top_n={args.top_n}, rebalance_every=63)", flush=True)
    if failed:
        print(f"Skipped {len(failed)} stocks after fetch failures: {', '.join(failed[:20])}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
