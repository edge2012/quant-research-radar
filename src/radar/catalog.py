"""读取本地模型版本目录并发现已完成的微调权重。"""

import json
import os
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from radar.adapters import get


class ModelEntry(BaseModel):
    """模型版本的目录元数据。"""

    name: str
    version: str
    params_m: float = Field(ge=0)
    status: str
    weights_path: str | None = None
    paper: str | None = None
    released_at: str | None = None
    trained_through: str | None = None

    @field_validator("released_at", "trained_through", mode="before")
    @classmethod
    def normalize_date(cls, value):
        """统一 YAML 日期标量和 ISO 日期字符串。"""
        if isinstance(value, date):
            return value.isoformat()
        return date.fromisoformat(value).isoformat() if isinstance(value, str) else value


class ModelNotFound(LookupError):
    """模型名或版本未登记。"""


class ModelUnavailable(RuntimeError):
    """登记的模型当前无法执行请求。"""


class Catalog:
    """从项目目录解析行情、权重及产物位置。"""

    def __init__(self, root: Path | None = None, results: Path | None = None):
        self.root = (root or Path(os.environ.get("RADAR_PROJECT_ROOT", "."))).resolve()
        self.results = self.path(results or os.environ.get("RADAR_RESULTS_DIR", "results"))

    def path(self, value: str | Path) -> Path:
        """以项目根目录为基准解析本地路径。"""
        return self.root / value

    def recorded_path(self, path: Path) -> str:
        """将项目内路径保存为相对路径，便于移动工作目录。"""
        absolute = path.resolve()
        return str(absolute.relative_to(self.root) if absolute.is_relative_to(self.root) else absolute)

    def models(self) -> list[ModelEntry]:
        """返回静态注册表和产物库中已完成的微调版本。"""
        index = self.root / "registry/models.yaml"
        if index.is_file():
            entries = yaml.safe_load(index.read_text(encoding="utf-8"))
            models = [ModelEntry.model_validate(item) for item in entries]
        else:
            models = [
                ModelEntry(name="mock", version="v1", params_m=0, status="ready"),
                ModelEntry(name="kronos", version="small", params_m=24.7,
                           status="scaffold", weights_path="weights/kronos-small"),
            ]
        for manifest in sorted(self.results.glob("*/run.json")):
            if manifest.parent.name.startswith(".") or not (manifest.parent / "weights/mock.json").is_file():
                continue
            run = json.loads(manifest.read_text(encoding="utf-8"))
            if run.get("operation") == "finetune" and run["config"]["model"] == "mock":
                models.append(ModelEntry(
                    name="mock", version=manifest.parent.name, params_m=0, status="ready",
                    weights_path=self.recorded_path(manifest.parent / "weights"),
                    trained_through=run.get("trained_through"),
                ))
        # 「ready」必须同时意味着权重在本地，否则下游 Agent 会先看到可再用、一调就失败
        for entry in models:
            if entry.status == "ready" and entry.weights_path:
                weights = self.path(entry.weights_path)
                if not weights.is_dir() or not any(weights.iterdir()):
                    entry.status = "awaiting_weights"
        return models

    def find(self, name: str, version: str) -> ModelEntry:
        """查找精确匹配的名称和版本。"""
        for entry in self.models():
            if entry.name == name and entry.version == version:
                return entry
        raise ModelNotFound(f"模型未登记：{name}@{version}")

    def adapter(
        self, entry: ModelEntry, weights: Path | None, device: str, seed: int, horizon: int = 6,
        *, lookback: int = 128, sample_count: int = 1,
    ):
        """按需创建和加载一个请求专用 adapter。"""
        if entry.status != "ready":
            raise ModelUnavailable(f"模型当前不可执行：{entry.name}@{entry.version} ({entry.status})")
        options = {"lookback": lookback, "sample_count": sample_count} if entry.name == "kronos" else {}
        adapter = get(entry.name)(horizon=horizon, seed=seed, **options)
        adapter.load(str(weights) if weights is not None else "", device)
        return adapter
