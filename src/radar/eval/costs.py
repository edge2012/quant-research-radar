"""计算不同方向的股票交易成本。"""

from radar.config import CostSettings


def trade_cost(amount: float, side: str, config: CostSettings | None = None) -> float:
    """按成交额计算佣金、滑点与卖出印花税。"""
    config = config or CostSettings()
    rate = config.commission_bp + config.slippage_bp
    if side == "sell":
        rate += config.stamp_tax_bp
    return amount * rate / 10_000 * (2 if config.stress else 1)
