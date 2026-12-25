#!/usr/bin/env python3
"""Fetch a normalized daily OHLCVA snapshot for a named multi-market universe.

Every source below is reachable from mainland China without a proxy, so the same
script runs on a server and on a laptop:

    market  source                 adjustment        suspension / limit flags
    a       baostock               forward-adjusted  real (tradestatus, pctChg, isST)
    hk      Tencent ifzq fqkline   QFQ               none
    us      Sina US daily K        split/dividend    none
    crypto  OKX history-candles    raw spot (UTC)    24/7, none

Output columns match src/radar/data.py:
    timestamp, symbol, open, high, low, close, volume, amount,
    in_universe, suspended, limit_up, limit_down

When a source cannot supply volume for a bar, leave it missing (NaN) so callers
can distinguish missing volume from a reported zero.

Honest limitations:
- A snapshot uses current constituents and freezes adjusted prices at fetch time, so it
  carries survivorship bias and drift after later corporate actions.
- HK/US/crypto feeds expose no suspension or limit flags. Those columns stay False,
  which makes the backtest more permissive than the market.
- Sina US and Tencent HK supply adjusted prices whose adjustment base is the vendor's,
  not ours.

Usage
    uv run --with baostock --with pyarrow scripts/fetch_universe.py \
        --universe configs/universes/a_share.yaml
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = [
    "timestamp", "symbol", "open", "high", "low", "close", "volume", "amount",
    "in_universe", "suspended", "limit_up", "limit_down",
]
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)


def _frame(rows: list[dict], start: str, end: str) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["timestamp"] = pd.to_datetime(frame["timestamp"]).dt.normalize()
    frame = frame[(frame["timestamp"] >= pd.Timestamp(start)) & (frame["timestamp"] <= pd.Timestamp(end))]
    frame = frame.drop_duplicates(["symbol", "timestamp"], keep="last")
    return frame.sort_values(["symbol", "timestamp"]).reset_index(drop=True)


def _get_json(url: str, *, headers: dict | None = None, timeout: int = 20, attempts: int = 3) -> str:
    """Fetch text with retries: a single proxy TLS hiccup must not drop a whole symbol."""
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", "replace")
        except Exception as error:  # noqa: BLE001 - retried below, re-raised when exhausted
            last = error
            time.sleep(1.0 + attempt)
    raise last  # type: ignore[misc]


# --------------------------------------------------------------------------- A shares
def _a_code(symbol: str) -> str:
    number, exchange = symbol.split(".")
    return f"{exchange.lower()}.{number}"


def _a_limit(number: str, is_st: bool) -> float:
    if is_st:
        return 5.0
    if number.startswith(("300", "301", "688")):
        return 20.0
    if number.startswith(("8", "4")):
        return 30.0
    return 10.0


def fetch_a(symbols: list[str], start: str, end: str, throttle: float) -> tuple[pd.DataFrame, list[str]]:
    import baostock as bs

    login = bs.login()
    if login.error_code != "0":
        raise SystemExit(f"baostock login failed: {login.error_msg}")
    fields = "date,open,high,low,close,volume,amount,tradestatus,pctChg,isST"
    rows, failed = [], []
    try:
        for position, symbol in enumerate(symbols, 1):
            number = symbol.split(".")[0]
            frame = None
            for attempt in range(3):
                rs = bs.query_history_k_data_plus(
                    _a_code(symbol), fields, start_date=start, end_date=end,
                    frequency="d", adjustflag="2",
                )
                if rs.error_code != "0":
                    time.sleep(0.5 + attempt)
                    continue
                records = []
                while rs.next():
                    records.append(rs.get_row_data())
                frame = pd.DataFrame(records, columns=fields.split(",")) if records else None
                break
            if frame is None or frame.empty:
                failed.append(symbol)
                print(f"  {symbol} failed", file=sys.stderr, flush=True)
                continue
            st = frame["isST"].astype(str) == "1"
            threshold = pd.Series([_a_limit(number, s) for s in st], index=frame.index)
            pct = pd.to_numeric(frame["pctChg"], errors="coerce")
            rows.append(pd.DataFrame({
                "timestamp": pd.to_datetime(frame["date"]),
                "symbol": symbol,
                "open": pd.to_numeric(frame["open"], errors="coerce"),
                "high": pd.to_numeric(frame["high"], errors="coerce"),
                "low": pd.to_numeric(frame["low"], errors="coerce"),
                "close": pd.to_numeric(frame["close"], errors="coerce"),
                "volume": pd.to_numeric(frame["volume"], errors="coerce"),
                "amount": pd.to_numeric(frame["amount"], errors="coerce"),
                "in_universe": True,
                "suspended": frame["tradestatus"].astype(str) == "0",
                "limit_up": pct >= threshold - 0.2,
                "limit_down": pct <= -(threshold - 0.2),
            }))
            if position % 10 == 0:
                print(f"  a {position}/{len(symbols)}", flush=True)
            time.sleep(throttle)
    finally:
        bs.logout()
    return (_frame(pd.concat(rows, ignore_index=True).to_dict("records"), start, end) if rows else pd.DataFrame()), failed


# --------------------------------------------------------------------------- HK
def fetch_hk(symbols: list[str], start: str, end: str, throttle: float) -> tuple[pd.DataFrame, list[str]]:
    rows, failed = [], []
    for symbol in symbols:
        code = f"hk{symbol.split('.')[0]}"
        url = (
            "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
            f"?param={code},day,{start},{end},1000,qfq"
        )
        try:
            payload = json.loads(_get_json(url))
            node = payload["data"][code]
            bars = node.get("qfqday") or node.get("day") or []
        except Exception as error:  # noqa: BLE001 - one bad symbol must not stop the run
            failed.append(symbol)
            print(f"  {symbol} failed: {error}", file=sys.stderr, flush=True)
            time.sleep(throttle)
            continue
        for bar in bars:
            close = float(bar[2])
            has_volume = len(bar) > 5 and bar[5] not in ("", None)
            volume = float(bar[5]) if has_volume else float("nan")
            rows.append({
                "timestamp": bar[0], "symbol": symbol,
                "open": float(bar[1]), "high": float(bar[3]), "low": float(bar[4]), "close": close,
                "volume": volume,
                "amount": close * (volume if has_volume else 0.0),
                "in_universe": True, "suspended": False, "limit_up": False, "limit_down": False,
            })
        time.sleep(throttle)
    return (_frame(rows, start, end) if rows else pd.DataFrame()), failed


# --------------------------------------------------------------------------- US
def fetch_us(symbols: list[str], start: str, end: str, throttle: float) -> tuple[pd.DataFrame, list[str]]:
    rows, failed = [], []
    for symbol in symbols:
        url = (
            "https://stock.finance.sina.com.cn/usstock/api/jsonp.php/var%20t=/"
            f"US_MinKService.getDailyK?symbol={symbol}&___qn=3"
        )
        try:
            text = _get_json(url, headers={"Referer": "https://finance.sina.com.cn/"})
            match = re.search(r"var t=\((.*)\);", text, re.S)
            bars = json.loads(match.group(1)) if match else []
        except Exception as error:  # noqa: BLE001
            failed.append(symbol)
            print(f"  {symbol} failed: {error}", file=sys.stderr, flush=True)
            time.sleep(throttle)
            continue
        for bar in bars:
            close = float(bar["c"])
            raw_volume = bar.get("v")
            has_volume = raw_volume not in ("", None)
            volume = float(raw_volume) if has_volume else float("nan")
            rows.append({
                "timestamp": bar["d"], "symbol": symbol,
                "open": float(bar["o"]), "high": float(bar["h"]), "low": float(bar["l"]), "close": close,
                "volume": volume,
                "amount": close * (volume if has_volume else 0.0),
                "in_universe": True, "suspended": False, "limit_up": False, "limit_down": False,
            })
        if not bars:
            failed.append(symbol)
            print(f"  {symbol} returned no bars", file=sys.stderr, flush=True)
        time.sleep(throttle)
    return (_frame(rows, start, end) if rows else pd.DataFrame()), failed


# --------------------------------------------------------------------------- crypto
def fetch_crypto(symbols: list[str], start: str, end: str, throttle: float) -> tuple[pd.DataFrame, list[str]]:
    rows, failed = [], []
    stop_at = pd.Timestamp(start).value // 10**6
    for symbol in symbols:
        after = None
        collected = 0
        while True:
            url = (
                "https://www.okx.com/api/v5/market/history-candles"
                f"?instId={symbol}&bar=1Dutc&limit=100"
            )
            if after:
                url += f"&after={after}"
            try:
                payload = json.loads(_get_json(url))
            except Exception as error:  # noqa: BLE001
                failed.append(symbol)
                print(f"  {symbol} failed: {error}", file=sys.stderr, flush=True)
                break
            bars = payload.get("data") or []
            if not bars:
                break
            for bar in bars:
                stamp = int(bar[0])
                close = float(bar[4])
                volume = float(bar[5]) if len(bar) > 5 and bar[5] not in ("", None) else float("nan")
                rows.append({
                    "timestamp": pd.Timestamp(stamp, unit="ms", tz="UTC").tz_localize(None).normalize(),
                    "symbol": symbol,
                    "open": float(bar[1]), "high": float(bar[2]), "low": float(bar[3]), "close": close,
                    "volume": volume,
                    "amount": float(bar[7]) if len(bar) > 7 and bar[7] else close * volume,
                    "in_universe": True, "suspended": False, "limit_up": False, "limit_down": False,
                })
            collected += len(bars)
            after = bars[-1][0]
            if int(after) <= stop_at:
                break
            time.sleep(throttle)
        print(f"  {symbol}: {collected} bars", flush=True)
    frame = _frame(rows, start, end) if rows else pd.DataFrame()
    if not frame.empty:
        # A daily candle for the current UTC day is still forming: its close moves with every
        # trade. Drop it so the snapshot ends on a completed bar and the hash is reproducible.
        today = pd.Timestamp.now(tz="UTC").normalize().tz_localize(None)
        frame = frame[frame["timestamp"] < today].reset_index(drop=True)
    return frame, failed


FETCHERS = {"a": fetch_a, "hk": fetch_hk, "us": fetch_us, "crypto": fetch_crypto}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", required=True, help="Universe YAML file")
    parser.add_argument("--out", default=None, help="Output Parquet path (default: data/raw/<stem>.parquet)")
    parser.add_argument("--throttle", type=float, default=0.6, help="Seconds between requests")
    args = parser.parse_args()

    import yaml

    universe_path = Path(args.universe)
    spec = yaml.safe_load(universe_path.read_text(encoding="utf-8"))
    market = spec["market"]
    # YAML parses an unquoted date into datetime.date; every source wants a string.
    start = str(spec.get("start", "2023-01-01"))
    end = str(spec.get("end", "2026-12-31"))
    symbols = [item["symbol"] if isinstance(item, dict) else item for item in spec["symbols"]]
    fetcher = FETCHERS.get(market)
    if fetcher is None:
        raise SystemExit(f"Unknown market: {market}")
    source = {
        "a": "baostock (forward-adjusted, real suspension/limit flags)",
        "hk": "Tencent ifzq fqkline (QFQ, no flags)",
        "us": "Sina US daily K (adjusted, no flags)",
        "crypto": "OKX history-candles 1Dutc (raw, 24/7)",
    }[market]

    print(f"Fetching {len(symbols)} {market} symbols  {start} → {end}", flush=True)
    started = datetime.now(timezone.utc)
    data, failed = fetcher(symbols, start, end, args.throttle)
    if "volume" not in data.columns:
        print(f"{market} snapshot from {source} is missing the volume column.", file=sys.stderr)
        return 1
    finite_volume = np.isfinite(data["volume"].to_numpy(dtype=float, na_value=np.nan))
    if not finite_volume.any():
        print(f"{market} snapshot from {source} has no finite volume values.", file=sys.stderr)
        return 1
    non_finite_count = int((~finite_volume).sum())

    data = data[COLUMNS]
    out = Path(args.out or f"data/raw/{universe_path.stem}.parquet")
    out.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(out, index=False)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()

    manifest = {
        "universe": str(universe_path),
        "market": market,
        "source": source,
        "fetched_at": started.isoformat(),
        "range": [str(data["timestamp"].min().date()), str(data["timestamp"].max().date())],
        "rows": int(len(data)),
        "symbols": sorted(data["symbol"].unique().tolist()),
        "bars_per_symbol": data.groupby("symbol").size().to_dict(),
        "failed": failed,
        "sha256": digest,
    }
    manifest_path = out.with_suffix(out.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote {out}  {len(data):,} rows / {data['symbol'].nunique()} symbols / "
          f"{manifest['range'][0]} → {manifest['range'][1]}", flush=True)
    print(f"Wrote {manifest_path}  sha256={digest[:16]}…", flush=True)
    print(f"Non-finite volume values: {non_finite_count}", flush=True)
    if failed:
        print(f"Failed symbols ({len(failed)}): {', '.join(failed)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
