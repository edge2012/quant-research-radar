"""提供 Agent 可调用的预测和异步微调 HTTP 接口。"""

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
    """模型列表公开的字段。"""

    name: str
    version: str
    params_m: float
    status: str
    weights_path: str | None


class Prediction(BaseModel):
    """某一标的单个未来时间点的价格预测。"""

    symbol: str
    timestamp: datetime
    value: float


class PredictionResponse(BaseModel):
    """预测路径及其复现运行标识。"""

    run_id: str
    predictions: list[Prediction]
    meta: dict


class JobAccepted(BaseModel):
    """已进入后台队列的微调任务。"""

    job_id: str


def create_app(catalog: Catalog | None = None) -> FastAPI:
    """创建 API，可在测试或部署时指定项目与结果目录。"""
    catalog = catalog or Catalog()
    jobs = Jobs(catalog)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        """启动时恢复持久化的任务状态。"""
        jobs.recover()
        yield

    application = FastAPI(title="quant-research-radar", version="0.2.0", lifespan=lifespan)
    router = APIRouter(prefix="/v1")

    @router.get("/health")
    def health() -> dict:
        """返回服务存活状态及已登记版本数。"""
        return {"status": "ok", "models": len(catalog.models())}

    @router.get("/models", response_model=list[ModelInfo])
    def models():
        """列出可配置的模型版本及其服务状态。"""
        return [entry.model_dump() for entry in catalog.models()]

    @router.post("/predict", response_model=PredictionResponse)
    def predict(request: PredictionRequest):
        """运行预测并将结果写入实验目录。"""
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
        """校验模型和服务端快照路径，然后提交后台微调。"""
        try:
            entry = catalog.find(request.model, request.version)
        except ModelNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        if entry.status != "ready":
            raise HTTPException(409, f"模型当前不可微调：{entry.name}@{entry.version}")
        data_root = catalog.path(Path(os.environ.get("RADAR_DATA_ROOT", "data"))).resolve()
        path = catalog.path(request.dataset_path).resolve()
        if not path.is_relative_to(data_root) or path.suffix.lower() != ".parquet" or not path.is_file():
            raise HTTPException(422, "dataset_path 须指向 RADAR_DATA_ROOT 内的现有 Parquet 文件")
        try:
            job_id = jobs.submit()
        except JobQueueFull as exc:
            raise HTTPException(429, str(exc)) from exc
        background_tasks.add_task(jobs.execute, job_id, request.model_copy(update={"dataset_path": str(path)}))
        return {"job_id": job_id}

    @router.get("/jobs/{job_id}", response_model=JobStatus)
    def job(job_id: str):
        """轮询任务状态或已完成的运行标识。"""
        status = jobs.get(job_id)
        if status is None:
            raise HTTPException(404, "任务不存在")
        return status

    application.include_router(router)
    return application


app = create_app()
