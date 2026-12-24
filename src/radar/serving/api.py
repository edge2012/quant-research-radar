"""Expose HTTP endpoints for agent predictions and asynchronous fine-tuning."""

import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from radar.catalog import Catalog, ModelNotFound, ModelUnavailable
from radar.config import ExperimentConfig, FineTuneRequest, PredictionRequest
from radar.eval.runner import run_prediction

from .jobs import JobQueueFull, Jobs, JobStatus


class ModelInfo(BaseModel):
    """Public fields in the model list."""

    name: str
    version: str
    params_m: float
    status: str
    weights_path: str | None


class Prediction(BaseModel):
    """A price prediction for one symbol at one future timestamp."""

    symbol: str
    timestamp: datetime
    value: float


class PredictionResponse(BaseModel):
    """Predicted price path and run ID for reproduction."""

    run_id: str
    predictions: list[Prediction]
    meta: dict


class JobAccepted(BaseModel):
    """A fine-tuning job queued for background execution."""

    job_id: str


def create_app(catalog: Catalog | None = None) -> FastAPI:
    """Create the API with optional project and results directories for testing or deployment."""
    catalog = catalog or Catalog()
    jobs = Jobs(catalog)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        """Recover persisted job state on startup."""
        jobs.recover()
        yield

    application = FastAPI(title="quant-research-radar", version="0.2.0", lifespan=lifespan)
    router = APIRouter(prefix="/v1")

    @router.get("/health")
    def health() -> dict:
        """Return service liveness and the number of registered model versions."""
        return {"status": "ok", "models": len(catalog.models())}

    @router.get("/models", response_model=list[ModelInfo])
    def models():
        """List configurable model versions and their serving status."""
        return [entry.model_dump() for entry in catalog.models()]

    @router.post("/predict", response_model=PredictionResponse)
    def predict(request: PredictionRequest):
        """Run a prediction and write its results to the run directory."""
        try:
            run_id, predictions, meta = run_prediction(ExperimentConfig(**request.model_dump()), catalog)
        except ModelNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except ModelUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            "run_id": run_id, "predictions": predictions[["symbol", "timestamp", "value"]].to_dict("records"),
            "meta": meta,
        }

    @router.post("/finetune", response_model=JobAccepted, status_code=202)
    def finetune(request: FineTuneRequest, background_tasks: BackgroundTasks):
        """Validate the model and server-side snapshot path, then queue fine-tuning."""
        try:
            entry = catalog.find(request.model, request.version)
        except ModelNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        if entry.status != "ready":
            raise HTTPException(409, f"Model is currently unavailable for fine-tuning: {entry.name}@{entry.version}")
        data_root = catalog.path(Path(os.environ.get("RADAR_DATA_ROOT", "data"))).resolve()
        path = catalog.path(request.dataset_path).resolve()
        if not path.is_relative_to(data_root) or path.suffix.lower() != ".parquet" or not path.is_file():
            raise HTTPException(422, "dataset_path must point to an existing Parquet file within RADAR_DATA_ROOT")
        try:
            job_id = jobs.submit()
        except JobQueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        background_tasks.add_task(jobs.execute, job_id, request.model_copy(update={"dataset_path": str(path)}))
        return {"job_id": job_id}

    @router.get("/jobs/{job_id}", response_model=JobStatus)
    def job(job_id: str):
        """Poll job status or retrieve the completed run ID."""
        status = jobs.get(job_id)
        if status is None:
            raise HTTPException(404, "Job not found")
        return status

    application.include_router(router)
    return application


app = create_app()
