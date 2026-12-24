# Use this synthetic data only for smoke tests.
"""Generate daily market data in Parquet for a Kronos evaluation smoke test."""

from pathlib import Path

from radar.config import read_config
from radar.data import synthetic_data


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    config = read_config(root / "configs/kronos-small.yaml")
    # 850 simulated trading days cover the default walk-forward windows and start testing after the frozen snapshot date.
    data = synthetic_data(config["symbols"], config["seed"], start="2023-08-01")
    destination = root / "data/raw/csi300_sample.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(destination, index=False)
    print(f"Wrote {len(data)} synthetic market data rows to {destination}")


if __name__ == "__main__":
    main()
