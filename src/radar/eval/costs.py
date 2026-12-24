"""Compute stock transaction costs by trade side."""

from radar.config import CostSettings


def trade_cost(amount: float, side: str, config: CostSettings | None = None) -> float:
    """Compute commission, slippage, and stamp tax on sells from the traded amount."""
    config = config or CostSettings()
    rate = config.commission_bp + config.slippage_bp
    if side == "sell":
        rate += config.stamp_tax_bp
    return amount * rate / 10_000 * (2 if config.stress else 1)
