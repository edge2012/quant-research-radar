"""Test the agent API and background fine-tuning without Torch."""

import json

from fastapi.testclient import TestClient

from radar.catalog import Catalog
from radar.data import read_data
from radar.serving.api import create_app

PREDICT = {
    "model": "mock", "version": "v1", "symbols": ["600000.SH", "000001.SZ"],
    "timeframe": "1d", "lookback": 128, "horizon": 6,
}


def test_health_models_and_predict(tmp_path):
    catalog = Catalog(tmp_path)
    with TestClient(create_app(catalog)) as client:
        assert client.get("/v1/health").json() == {"status": "ok", "models": 2}
        models = client.get("/v1/models").json()
        assert {model["name"] for model in models} == {"mock", "kronos"}
        assert set(models[0]) == {"name", "version", "params_m", "status", "weights_path"}
        response = client.post("/v1/predict", json=PREDICT)
        assert response.status_code == 200
        result = response.json()
        assert len(result["predictions"]) == 12
        assert result["meta"]["model"] == "mock"
        assert (catalog.results / result["run_id"] / "run.json").exists()
        assert client.post("/v1/predict", json=PREDICT | {"version": "missing"}).status_code == 404
        assert client.post("/v1/predict", json=PREDICT | {"horizon": 0}).status_code == 422
        kronos = PREDICT | {"model": "kronos", "version": "small"}
        assert client.post("/v1/predict", json=kronos).status_code == 409


def test_finetune_job_persists_and_publishes_a_callable_version(tmp_path):
    catalog = Catalog(tmp_path)
    data_path = tmp_path / "data/training.parquet"
    data_path.parent.mkdir()
    read_data(None, PREDICT["symbols"]).to_parquet(data_path, index=False)
    with TestClient(create_app(catalog)) as client:
        request = {"model": "mock", "version": "v1", "dataset_path": "data/training.parquet", "config": {}}
        response = client.post("/v1/finetune", json=request)
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        status = client.get(f"/v1/jobs/{job_id}").json()
        run_id = status["run_id"]
        assert status == {"status": "succeeded", "progress": 1.0, "run_id": run_id, "error": None}
        assert client.get("/v1/jobs/missing").status_code == 404
    with TestClient(create_app(catalog)) as client:
        assert client.get(f"/v1/jobs/{job_id}").json() == status
        manifest = json.loads((catalog.results / run_id / "run.json").read_text())
        assert manifest["operation"] == "finetune"
        assert (catalog.results / run_id / "weights/mock.json").is_file()
        assert any(model["version"] == run_id for model in client.get("/v1/models").json())
        assert client.post("/v1/predict", json=PREDICT | {"version": run_id}).status_code == 200

def test_ready_requires_weights(tmp_path):
    """Report the model as unavailable when local weights are missing, even if the registry says ready."""
    from radar.catalog import Catalog

    (tmp_path / "registry").mkdir()
    (tmp_path / "registry/models.yaml").write_text(
        "- name: kronos\n  version: small\n  params_m: 24.7\n  status: ready\n  weights_path: weights\n",
        encoding="utf-8",
    )
    assert Catalog(tmp_path).models()[0].status == "awaiting_weights"
    (tmp_path / "weights").mkdir()
    (tmp_path / "weights/model.safetensors").write_text("x", encoding="utf-8")
    assert Catalog(tmp_path).models()[0].status == "ready"
