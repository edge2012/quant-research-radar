"""评测与服务输入的公共配置。"""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Settings(BaseModel):
    """拒绝未知配置字段，避免拼写错误静默改变实验。"""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PredictionRequest(Settings):
    """Agent 发起预测时指定的模型、标的和预测范围。"""

    model: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    symbols: list[str] = Field(min_length=1)
    timeframe: Literal["1d"] = "1d"
    lookback: int = Field(default=128, ge=2)
    horizon: int = Field(default=6, ge=1)

    @field_validator("symbols")
    @classmethod
    def validate_symbols(cls, symbols: list[str]) -> list[str]:
        """去除标的首尾空白并拒绝空值与重复值。"""
        symbols = [symbol.strip() for symbol in symbols]
        if not all(symbols) or len(symbols) != len(set(symbols)):
            raise ValueError("symbols 必须非空且唯一")
        return symbols


class WindowSettings(Settings):
    """滚动训练、验证和测试段长度，单位为交易日。"""

    train: int = Field(default=504, ge=1)
    val: int = Field(default=63, ge=1)
    test: int = Field(default=63, ge=1)
    step: int = Field(default=63, ge=1)

    @model_validator(mode="after")
    def validate_step(self) -> Self:
        """拒绝重叠测试窗，保证每个信号至多归入一个窗。"""
        if self.step < self.test:
            raise ValueError("windows.step 必须大于等于 windows.test")
        return self


class CostSettings(Settings):
    """单边费用基点及成本压力开关。"""

    commission_bp: float = Field(default=3, ge=0)
    slippage_bp: float = Field(default=5, ge=0)
    stamp_tax_bp: float = Field(default=5, ge=0)
    stress: bool = False


class ExperimentConfig(PredictionRequest):
    """预测和评测共用的可复现配置。"""

    dataset_path: str | None = None
    weights_path: str | None = None
    device: str = "cpu"
    sample_count: int = Field(default=1, ge=1)
    seed: int = Field(default=42, ge=0)
    windows: WindowSettings = Field(default_factory=WindowSettings)
    costs: CostSettings = Field(default_factory=CostSettings)
    top_n: int = Field(default=30, ge=1)
    rebalance_every: int = Field(default=5, ge=1)
    initial_cash: float = Field(default=1_000_000, gt=0)


class FineTuneSettings(Settings):
    """训练设备、随机种子和波动率下限。"""

    device: str = "cpu"
    seed: int = Field(default=42, ge=0)
    min_volatility: float = Field(default=0.0001, gt=0)


class FineTuneRequest(Settings):
    """微调任务输入，数据文件位于服务端。"""

    model: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    dataset_path: str = Field(min_length=1)
    config: FineTuneSettings = Field(default_factory=FineTuneSettings)


def read_config(path: Path) -> dict:
    """读取 YAML 配置并确认根节点是映射。"""
    with path.open(encoding="utf-8") as stream:
        value = yaml.safe_load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"配置根节点必须为映射：{path}")
    return value
