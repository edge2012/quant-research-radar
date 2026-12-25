"""Render a close-price comparison as a standalone SVG."""

from math import isfinite
from xml.sax.saxutils import escape

import pandas as pd

STYLES = {
    "Historical close": ("#9ca3af", ""),
    "Model forecast": ("#2563eb", ' stroke-dasharray="8 5"'),
    "Random walk (flat)": ("#d97706", ' stroke-dasharray="1 5"'),
    "Actual": ("#111827", ""),
}


def render_svg(
    symbol: str, as_of: pd.Timestamp, history: pd.Series, future: pd.DataFrame, subtitle: str = "",
) -> str:
    """Use equal spacing per forecast step and leave gaps where closes are missing."""
    width, height = 900, 460
    left, right, top, bottom = 94, 864, 100, 363
    signal = len(history) - 1
    dates = [*history.index[:signal], as_of, *future.index]
    prices = pd.concat([history, future.stack()])
    low, high = float(prices.min()), float(prices.max())
    padding = max((high - low) * 0.08, high * 0.001)
    low, high = max(0, low - padding), high + padding

    def x(index: int) -> float:
        return left + index * (right - left) / (len(dates) - 1)

    def y(close: float) -> float:
        return bottom - (close - low) * (bottom - top) / (high - low)

    def line(x1: float, y1: float, x2: float, y2: float, attributes: str) -> str:
        return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" {attributes}/>'

    def label(value: str, px: float, py: float, attributes: str = "") -> str:
        return f'<text x="{px:.2f}" y="{py:.2f}" {attributes}>{escape(value)}</text>'

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">',
        f'<title id="title">{escape(symbol)} close-price forecast</title>',
        '<desc id="description">Historical and forecast closes, observed closes, and a flat random walk baseline.'
        + (f' Model: {escape(subtitle)}.' if subtitle else '')
        + '</desc>',
        '<rect width="100%" height="100%" fill="#fff"/>',
        '<g font-family="system-ui, sans-serif" font-size="12" fill="#374151">',
        '<text x="{0}" y="32" font-size="22" font-weight="600" fill="#111827">{1}{2}</text>'.format(
            left,
            escape(f"{symbol} close-price forecast"),
            f'<tspan font-size="13" font-weight="400" fill="#6b7280">{escape(" · " + subtitle)}</tspan>'
            if subtitle else "",
        ),
    ]
    for index in range(6):
        close = low + index * (high - low) / 5
        py = y(close)
        parts.append(line(left - 5, py, right, py, 'stroke="#e5e7eb"'))
        parts.append(label(f"{close:,.6g}", left - 10, py + 4, 'text-anchor="end"'))

    parts.append(line(left, top, left, bottom, 'stroke="#9ca3af"'))
    parts.append(line(left, bottom, right, bottom, 'stroke="#9ca3af"'))
    tick_count = min(7, len(dates))
    for tick in range(tick_count):
        index = round(tick * (len(dates) - 1) / (tick_count - 1))
        px = x(index)
        parts.append(line(px, bottom, px, bottom + 5, 'stroke="#9ca3af"'))
        parts.append(label(str(dates[index].date()), px, bottom + 22, 'text-anchor="middle"'))

    signal_x = x(signal)
    parts.append(line(signal_x, top, signal_x, bottom, 'stroke="#6b7280" stroke-dasharray="5 5"'))
    signal_label_x = min(max(signal_x, left + 82), right - 82)
    parts.append(label(f"As of {as_of.date()}", signal_label_x, top - 10, 'text-anchor="middle"'))
    axis_midpoint = (top + bottom) / 2
    parts.append(label("Close price", 22, axis_midpoint,
                       f'text-anchor="middle" transform="rotate(-90 22 {axis_midpoint})"'))
    parts.append(label("Trading date", (left + right) / 2, bottom + 45, 'text-anchor="middle"'))

    for legend_x, (name, (color, dash)) in zip((94, 270, 446, 635), STYLES.items()):
        stroke = f'stroke="{color}" stroke-width="2.5" stroke-linecap="round"{dash}'
        parts.append(line(legend_x, 58, legend_x + 25, 58, stroke))
        parts.append(label(name, legend_x + 33, 62))

    series = {"Historical close": history.to_numpy()}
    for name in ("Actual", "Random walk (flat)", "Model forecast"):
        series[name] = [history.iat[-1], *future[name]]

    for name, values in series.items():
        offset = 0 if name == "Historical close" else signal
        color, dash = STYLES[name]
        commands = []
        previous_exists = False
        for index, value in enumerate(values, offset):
            if not isfinite(value):
                previous_exists = False
                continue
            point = f"{x(index):.2f} {y(value):.2f}"
            commands.append(f"L {point}" if previous_exists else f"M {point} L {point}")
            previous_exists = True
        parts.append(
            f'<path d="{" ".join(commands)}" fill="none" stroke="{color}" stroke-width="2.5" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
    parts.extend(["</g>", "</svg>"])
    return "\n".join(parts) + "\n"
