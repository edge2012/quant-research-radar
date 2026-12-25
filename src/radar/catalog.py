"""Read the local model version catalog and discover published fine-tuned weights."""

import json
import os
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from radar.adapters import get


class ModelEntry(BaseModel):
    """Catalog metadata for a model version."""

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
        """Normalize YAML date scalars and ISO date strings."""
        if isinstance(value, date):
            return value.isoformat()
        return date.fromisoformat(value).isoformat() if isinstance(value, str) else value


class ModelNotFound(LookupError):
    """The model name or version is unregistered."""


class ModelUnavailable(RuntimeError):
    """The registered model cannot currently handle the request."""


class Catalog:
    """Resolve market data, weights, and artifact paths from the project directory."""

    def __init__(self, root: Path | None = None, results: Path | None = None):
        self.root = (root or Path(os.environ.get("RADAR_PROJECT_ROOT", "."))).resolve()
        self.results = self.path(results or os.environ.get("RADAR_RESULTS_DIR", "results"))

    def path(self, value: str | Path) -> Path:
        """Resolve local paths relative to the project root."""
        return self.root / value

    def recorded_path(self, path: Path) -> str:
        """Store paths inside the project as relative paths so the working directory can be moved."""
        absolute = path.resolve()
        return str(absolute.relative_to(self.root) if absolute.is_relative_to(self.root) else absolute)

    def models(self) -> list[ModelEntry]:
        """List versions from the static registry and completed fine-tuned versions from the artifact store."""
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
        # Require local weights before marking a model ready so agent requests can load it.
        for entry in models:
            if entry.status == "ready" and entry.weights_path:
                weights = self.path(entry.weights_path)
                if not weights.is_dir() or not any(weights.iterdir()):
                    entry.status = "awaiting_weights"
        return models

    def find(self, name: str, version: str) -> ModelEntry:
        """Find an exact match for the model name and version."""
        for entry in self.models():
            if entry.name == name and entry.version == version:
                return entry
        raise ModelNotFound(f"Model not registered: {name}@{version}")

    def adapter(
        self, entry: ModelEntry, weights: Path | None, device: str, seed: int, horizon: int = 6,
        *, lookback: int = 128, sample_count: int = 1,
    ):
        """Create and load a request-specific adapter on demand."""
        if entry.status != "ready":
            message = f"Model is currently unavailable: {entry.name}@{entry.version} ({entry.status})"
            if entry.name == "kronos" and entry.status == "awaiting_weights":
                message += ". Run bash scripts/macbook_setup.sh"
            raise ModelUnavailable(message)
        options = {}
        if entry.name == "kronos":
            options = {"lookback": lookback, "sample_count": sample_count, "version": entry.version}
        adapter = get(entry.name)(horizon=horizon, seed=seed, **options)
        adapter.load(str(weights) if weights is not None else "", device)
        return adapter
