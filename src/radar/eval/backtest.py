"""Match orders at each daily open, retain unfilled positions, and mark net asset value at the close."""

import math

import pandas as pd

from radar.config import ExperimentConfig

from .costs import trade_cost

LOT = 100
ADV_FRACTION = 0.01
TRADE_COLUMNS = [
    "timestamp", "symbol", "side", "requested_shares", "shares", "price",
    "amount", "cost", "status", "reason",
]
NAV_COLUMNS = [
    "timestamp", "opening_nav", "nav", "net_return", "amount", "cost",
    "dividends", "settlement", "unknown_settlements",
]


def market_data(data: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """Compute the average traded amount over the previous 20 trading days as known before the open."""
    bars = data.set_index(["timestamp", "symbol"]).copy()
    amounts = bars["amount"].mask(bars["suspended"] & bars["amount"].isna(), 0)
    adv = amounts.unstack("symbol").reindex(calendar).shift().rolling(20).mean()
    bars["adv"] = adv.stack().reindex(bars.index)
    return bars


def _lot_floor(shares: float) -> int:
    """Round a positive share count down to a whole lot."""
    return max(0, math.floor(shares / LOT) * LOT)


def _order(timestamp, symbol, side, requested, cash, row, config) -> dict:
    """Size an order within price, trading, traded amount, and cash constraints."""
    shares, reason = 0, None
    price = float("nan") if row is None else row.open
    if row is None or row.suspended or row.delisted or pd.isna(price):
        reason = "unavailable" if row is None else "suspended" if row.suspended else "no_open"
    elif (side == "buy" and row.limit_up) or (side == "sell" and row.limit_down):
        reason = "limit_up" if side == "buy" else "limit_down"
    else:
        capacity = _lot_floor(row.adv * ADV_FRACTION / price) if pd.notna(row.adv) else 0
        shares = min(requested, capacity)
        if shares < requested:
            reason = "adv_limit"
        if side == "buy":
            affordable = _lot_floor(cash / (price + trade_cost(price, side, config.costs)))
            if affordable < shares:
                shares, reason = affordable, "cash_limit"
    amount = shares * price if shares else 0.0
    return {
        "timestamp": timestamp, "symbol": symbol, "side": side,
        "requested_shares": requested, "shares": shares, "price": price, "amount": amount,
        "cost": trade_cost(amount, side, config.costs),
        "status": "filled" if shares == requested else "partial" if shares else "rejected",
        "reason": reason,
    }


def backtest(
    bars: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    targets: dict[pd.Timestamp, list[str]],
    config: ExperimentConfig,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Use closing signals to select symbols and match orders against equal-weight targets at the next open."""
    scheduled = {
        calendar[index + 1]: targets[day]
        for index, day in enumerate(calendar[:-1]) if day in targets
    }
    trades, nav = [], []
    holdings: dict[str, int] = {}
    last_price: dict[str, float] = {}
    cash = previous_nav = config.initial_cash
    for day in calendar:
        rows = bars.loc[day] if day in bars.index else bars.iloc[:0]
        quotes = {row.Index: row for row in rows.itertuples()}
        fees = amount = dividends = settlement = 0.0
        unknown = 0
        for symbol, row in quotes.items():
            shares = holdings.get(symbol, 0)
            dividends += shares * row.dividend
            if row.delisted and shares:
                unknown += int(pd.isna(row.settlement))
                settlement += shares * (row.settlement if pd.notna(row.settlement) else 0)
                holdings.pop(symbol)
        cash += dividends + settlement

        if day in scheduled:
            selected = scheduled[day]
            opening_prices = last_price.copy()
            opening_prices.update({
                symbol: row.open for symbol, row in quotes.items()
                if not row.suspended and not row.delisted and pd.notna(row.open)
            })
            opening_value = cash + sum(shares * opening_prices[symbol] for symbol, shares in holdings.items())
            budget = opening_value / len(selected) if selected else 0.0
            goal = {
                symbol: _lot_floor(budget / opening_prices[symbol])
                for symbol in selected if symbol in opening_prices
            }
            sells = sorted(symbol for symbol in holdings if holdings[symbol] > goal.get(symbol, 0))
            buys = [symbol for symbol in selected if goal.get(symbol, 0) > holdings.get(symbol, 0)]
            for side, symbols in (("sell", sells), ("buy", buys)):
                for symbol in symbols:
                    current = holdings.get(symbol, 0)
                    requested = abs(goal.get(symbol, 0) - current)
                    order = _order(day, symbol, side, requested, cash, quotes.get(symbol), config)
                    trades.append(order)
                    direction = 1 if side == "buy" else -1
                    remaining = current + direction * order["shares"]
                    if remaining:
                        holdings[symbol] = remaining
                        if order["shares"] and side == "buy":
                            last_price[symbol] = order["price"]
                    else:
                        holdings.pop(symbol, None)
                    cash -= direction * order["amount"] + order["cost"]
                    fees += order["cost"]
                    amount += order["amount"]

        last_price.update({
            symbol: row.close for symbol, row in quotes.items()
            if not row.suspended and not row.delisted and pd.notna(row.close)
        })
        net = cash + sum(shares * last_price[symbol] for symbol, shares in holdings.items())
        nav.append({
            "timestamp": day, "opening_nav": previous_nav, "nav": net,
            "net_return": net / previous_nav - 1 if previous_nav > 0 else float("nan"),
            "amount": amount, "cost": fees, "dividends": dividends, "settlement": settlement,
            "unknown_settlements": unknown,
        })
        previous_nav = net
    return pd.DataFrame(trades, columns=TRADE_COLUMNS), pd.DataFrame(nav, columns=NAV_COLUMNS)
