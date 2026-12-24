# 这是 smoke test 数据，不是真实行情，不能用于结论。
"""生成用于检查 Kronos 评测链路的日线 Parquet。"""

from pathlib import Path

from radar.config import read_config
from radar.data import synthetic_data


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    config = read_config(root / "configs/kronos-small.yaml")
    # 850 个模拟交易日覆盖默认滚动窗口，测试起点晚于冻结快照日期。
    data = synthetic_data(config["symbols"], config["seed"], start="2023-08-01")
    destination = root / "data/raw/csi300_sample.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.to_parquet(destination, index=False)
    print(f"已生成 {len(data)} 行合成行情：{destination}")


if __name__ == "__main__":
    main()
