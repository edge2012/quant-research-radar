"""Render the registered four-market panel from the named batch CSVs."""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKETS = {"a-share": "A shares", "hk": "Hong Kong", "us": "United States", "crypto": "Crypto"}
SIZE = 264


def read_panel(folder):
    markets = {}
    for slug, name in MARKETS.items():
        with (folder / f"{slug}.csv").open(encoding="utf-8", newline="") as file:
            markets[name] = list(csv.DictReader(file))
    return markets


def render(markets, vol):
    metric, title = ("rv", "realised volatility") if vol else ("endpoint", "return")
    low, high, step = (0, 40, 10) if vol else (-50, 70, 20)
    start, end = (40, 180) if vol else (180, 420)
    scale = SIZE / (high - low)
    dates = [r["date"] for rows in markets.values() for r in rows]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="770" viewBox="0 0 800 770">',
           f'<title>Predicted and realised 10-day {title} in percentage points</title>',
           '<rect width="800" height="770" fill="white"/>',
           '<g font-family="Arial, sans-serif" font-size="12" fill="#233849">']
    add = svg.append

    def label(x, y, text, anchor="middle", style=""):
        add(f'<text x="{x}" y="{y}" text-anchor="{anchor}"{style}>{text}</text>')

    def line(x, y, dx, dy, color="#e2e9ed"):
        add(f'<path d="M{x} {y}l{dx} {dy}" stroke="{color}"/>')

    label(24, 29, f"10-day {title}", "start", ' font-size="19" font-weight="bold"')
    label(24, 51, f"Out-of-sample signals   {min(dates)} – {max(dates)}    ·    {len(dates):,} pairs    ·    Both axes in percentage points", "start")
    label(400, 733, "Predicted (pp)", style=' font-size="14"')
    label(-377, 19, "Realised (pp)", style=' transform="rotate(-90)" font-size="14"')
    label(400, 757, "The US strip uses a separate prediction scale. The vertical scale is unchanged.")
    line(635, 24, 26, 0, "#576f7c")
    label(668, 28, "45°  perfect match", "start")
    label(345, 28, "●  kronos@small", "start", ' fill="#075e85"')
    if vol:
        label(480, 28, "+  Trailing 20", "start", ' fill="#a7430a"')

    for i, (market, rows) in enumerate(markets.items()):
        add(f'<g transform="translate({72 + 392 * (i % 2)} {93 + 330 * (i // 2)})">')
        label(0, -13, market, "start", ' font-size="15" font-weight="bold"')
        label(SIZE, -13, f"{len(rows)} pairs", "end")
        for tick in range(0 if vol else -40, high + 1, step):
            pos = round((tick - low) * scale, 2)
            color = "#acbdc7" if tick == 0 else "#e2e9ed"
            line(pos, 0, 0, SIZE, color)
            line(0, SIZE - pos, SIZE, 0, color)
            label(pos, SIZE + 17, tick)
            label(-9, SIZE - pos + 4, tick, "end")
        line(0, SIZE, SIZE, -SIZE, "#576f7c")
        if market == "United States":
            add('<rect x="282" width="76" height="264" fill="#f1f5f7"/>')
            label(320, -13, "US strip")
            for x, tick in [(282, start), (358, end)]:
                line(x, 0, 0, SIZE, "#acbdc7")
                label(x, SIZE + 17, tick)
            for tick in range(0 if vol else -40, high + 1, step):
                line(282, round((high - tick) * scale, 2), 76, 0, "#d5dfe5")
        for series in (["trailing", "model"] if vol else ["model"]):
            for row in rows:
                pred = float(row[f"{metric}_{series}_pct"])
                actual = float(row[f"{metric}_actual_pct"])
                x, y = (pred - low) * scale, (high - actual) * scale
                if market == "United States" and start <= pred <= end and pred > high:
                    x = 282 + 76 * (pred - start) / (end - start)
                    offset = 16 if series == "trailing" else -6
                    label(320, round(y + offset, 2), f"{pred:.2f}")
                elif not low <= pred <= high:
                    raise ValueError(f"Prediction outside axes: {pred}")
                if not low <= actual <= high:
                    raise ValueError(f"Observation outside axes: {actual}")
                if series == "model":
                    add(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.1" fill="#075e85" opacity=".52"/>')
                else:
                    add(f'<path d="M{x:.2f} {y:.2f}m-2.6 0h5.2m-2.6 -2.6v5.2" stroke="#b64d0b" opacity=".68"/>')
        add("</g>")
    add("</g></svg>")
    return "\n".join(svg) + "\n"


if __name__ == "__main__":
    panel = read_panel(Path(sys.argv[1]) if sys.argv[1:] else ROOT / ".internal/review/panel")
    for name in ("endpoint", "volatility"):
        output = ROOT / "figures" / f"panel-{name}.svg"
        output.write_bytes(render(panel, name == "volatility").encode())
