"""启动 HTTP 服务或从命令行运行同一套实验入口。"""

from pathlib import Path

import typer

from radar.catalog import Catalog, ModelNotFound, ModelUnavailable
from radar.config import ExperimentConfig, FineTuneRequest, read_config
from radar.eval.runner import reproduce, run_evaluation, run_finetune, run_prediction

app = typer.Typer(no_args_is_help=True)


def _execute(operation, *arguments):
    """将常见配置错误转换为清晰的命令行错误。"""
    try:
        return operation(*arguments)
    except (ValueError, FileNotFoundError, ModelNotFound, ModelUnavailable) as exc:
        typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(code=2) from exc


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    """启动供 Agent 调用的 HTTP 服务。"""
    import uvicorn

    uvicorn.run("radar.serving.api:app", host=host, port=port, workers=1)


@app.command()
def predict(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """从 YAML 加载配置并预测。"""
    settings = _execute(lambda: ExperimentConfig.model_validate(read_config(config)))
    run_id, _, _ = _execute(run_prediction, settings, Catalog())
    typer.echo(run_id)


@app.command()
def finetune(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """从 YAML 加载配置并微调，返回运行 ID。"""
    settings = _execute(lambda: FineTuneRequest.model_validate(read_config(config)))
    typer.echo(_execute(run_finetune, settings, Catalog()))


@app.command(name="eval")
def evaluate(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """运行滚动评测并输出运行 ID。"""
    settings = _execute(lambda: ExperimentConfig.model_validate(read_config(config)))
    typer.echo(_execute(run_evaluation, settings, Catalog()))


@app.command(name="reproduce")
def replay(manifest: Path = typer.Argument(..., exists=True, dir_okay=False)):
    """使用 run.json 重跑对应的实验。"""
    typer.echo(_execute(reproduce, manifest, Catalog()))


@app.command()
def scan():
    """扫描本地模型目录、微调产物和权重路径。"""
    catalog = Catalog()
    models = catalog.models()
    typer.echo(f"本地登记 {len(models)} 个版本")
    for entry in models:
        availability = "内置" if entry.weights_path is None else (
            "本地权重存在" if catalog.path(entry.weights_path).exists() else "本地权重缺失"
        )
        typer.echo(f"{entry.name}@{entry.version}  {entry.status}  {availability}")
