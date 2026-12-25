"""Shared configuration for evaluation and serving."""

from datetime import date, datetime
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Settings(BaseModel):
    """Reject unknown configuration fields so typos cannot silently alter an experiment."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PredictionRequest(Settings):
    """Model, symbols, and forecast range for an agent prediction request."""

    model: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    symbols: list[str] = Field(min_length=1)
    timeframe: Literal["1d"] = "1d"
    lookback: int = Field(default=128, ge=2)
    horizon: int = Field(default=6, ge=1)

    @field_validator("symbols")
    @classmethod
    def validate_symbols(cls, symbols: list[str]) -> list[str]:
        """Strip surrounding whitespace from symbols and reject empty or duplicate values."""
        symbols = [symbol.strip() for symbol in symbols]
        if not all(symbols) or len(symbols) != len(set(symbols)):
            raise ValueError("symbols must be nonempty and unique")
        return symbols


class WindowSettings(Settings):
    """Walk-forward training, validation, and test lengths in trading days."""

    train: int = Field(default=504, ge=1)
    val: int = Field(default=63, ge=1)
    test: int = Field(default=63, ge=1)
    step: int = Field(default=63, ge=1)

    @model_validator(mode="after")
    def validate_step(self) -> Self:
        """Reject overlapping test windows so each signal belongs to at most one window."""
        if self.step < self.test:
            raise ValueError("windows.step must be greater than or equal to windows.test")
        return self


class CostSettings(Settings):
    """One-way costs in basis points and a cost stress-test flag."""

    commission_bp: float = Field(default=3, ge=0)
    slippage_bp: float = Field(default=5, ge=0)
    stamp_tax_bp: float = Field(default=5, ge=0)
    stress: bool = False


class ExperimentConfig(PredictionRequest):
    """Reproducible configuration shared by prediction and evaluation."""

    dataset_path: str | None = None
    weights_path: str | None = None
    device: str = "cpu"
    sample_count: int = Field(default=1, ge=1)
    seed: int = Field(default=42, ge=0)
    test_start: str | None = None
    windows: WindowSettings = Field(default_factory=WindowSettings)
    costs: CostSettings = Field(default_factory=CostSettings)
    top_n: int = Field(default=30, ge=1)
    rebalance_every: int = Field(default=5, ge=1)
    initial_cash: float = Field(default=1_000_000, gt=0)

    @field_validator("test_start", mode="before")
    @classmethod
    def _normalize_test_start(cls, value):
        """Accept an unquoted YAML date for test_start."""
        if isinstance(value, date) and not isinstance(value, datetime):
            return value.isoformat()
        return value


class ForecastConfig(Settings):
    """Single-symbol close-price forecast with a fixed signal date."""

    model: str = Field(default="kronos", pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(default="small", pattern=r"^[a-zA-Z0-9_.-]+$")
    symbol: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    as_of: date
    lookback: int = Field(default=128, ge=2)
    horizon: int = Field(default=10, ge=1)
    history: int = Field(default=60, ge=0)
    sample_count: int = Field(default=1, ge=1)
    device: str = "auto"
    dataset_path: str = Field(default="data/raw/csi300.parquet", min_length=1)


class BatchConfig(Settings):
    """Forecast a named universe on one or more signal dates using a shared adapter."""

    universe: str = Field(min_length=1)
    model: str = Field(default="kronos", pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(default="small", pattern=r"^[a-zA-Z0-9_.-]+$")
    as_of: str | None = None
    as_of_list: list[str] | None = None
    horizon: int = Field(default=10, ge=1)
    lookback: int = Field(default=128, ge=2)
    panel_metrics: bool = False
    trailing: int = Field(default=20, ge=2)
    signal: Literal["endpoint", "mean"] = "endpoint"
    min_ic: float = Field(default=0.02, ge=0)
    history: int = Field(default=60, ge=0)
    sample_count: int = Field(default=50, ge=1)
    device: str = "auto"
    dataset_path: str = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _validate_dates(cls, values):
        """Require one date mode and normalize YAML dates before field validation."""
        if not isinstance(values, dict):
            return values
        as_of = values.get("as_of")
        dates = values.get("as_of_list")
        if (as_of is None) == (dates is None):
            raise ValueError("Give exactly one of as_of or as_of_list")
        if dates is None:
            return {**values, "as_of": cls._normalize_as_of(as_of)}
        if not isinstance(dates, (list, tuple)) or len(dates) < 2:
            raise ValueError("as_of_list needs at least two dates")
        normalized = [cls._normalize_as_of(day) for day in dates]
        if all(isinstance(day, str) for day in normalized) and len(set(normalized)) != len(normalized):
            raise ValueError("as_of_list dates must be unique")
        return {**values, "as_of_list": normalized}

    @staticmethod
    def _normalize_as_of(value):
        if isinstance(value, date) and not isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, str):
            return date.fromisoformat(value).isoformat()
        return value


class FineTuneSettings(Settings):
    """Training device, random seed, and volatility floor."""

    device: str = "cpu"
    seed: int = Field(default=42, ge=0)
    min_volatility: float = Field(default=0.0001, gt=0)


class FineTuneRequest(Settings):
    """Fine-tuning job inputs with a server-side data file."""

    model: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    version: str = Field(pattern=r"^[a-zA-Z0-9_.-]+$")
    dataset_path: str = Field(min_length=1)
    config: FineTuneSettings = Field(default_factory=FineTuneSettings)


def read_config(path: Path) -> dict:
    """Read YAML configuration and verify that the root is a mapping."""
    with path.open(encoding="utf-8") as stream:
        value = yaml.safe_load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"Configuration root must be a mapping: {path}")
    return value
