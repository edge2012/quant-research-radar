"""Start the HTTP service or run experiments from the command line."""

import json
from pathlib import Path

import typer

from radar.batch import run_batch
from radar.catalog import Catalog, ModelNotFound, ModelUnavailable
from radar.config import BatchConfig, ExperimentConfig, FineTuneRequest, ForecastConfig, read_config
from radar.eval.runner import reproduce, run_evaluation, run_finetune, run_prediction
from radar.forecast import run_forecast
from radar.panel import scorecard

app = typer.Typer(no_args_is_help=True)


def _execute(operation, *arguments):
    """Report common configuration errors on the command line."""
    try:
        return operation(*arguments)
    except (ValueError, FileNotFoundError, ModelNotFound, ModelUnavailable) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000):
    """Start the HTTP service for agents."""
    import uvicorn

    uvicorn.run("radar.serving.api:app", host=host, port=port, workers=1)


@app.command()
def predict(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """Load a YAML configuration and run a prediction."""
    settings = _execute(lambda: ExperimentConfig.model_validate(read_config(config)))
    run_id, _, _ = _execute(run_prediction, settings, Catalog())
    typer.echo(run_id)


@app.command()
def forecast(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """Compare a single-symbol price forecast with observed closes and a flat baseline."""
    settings = _execute(lambda: ForecastConfig.model_validate(read_config(config)))
    typer.echo(_execute(run_forecast, settings, Catalog()))


@app.command()
def batch(config: Path = typer.Option(..., exists=True, dir_okay=False)) -> None:
    """Score a named universe and write one table with aggregate verdicts."""
    settings = _execute(lambda: BatchConfig.model_validate(read_config(config)))
    typer.echo(_execute(run_batch, settings, Catalog()))


@app.command()
def panel(
    inputs: list[Path] = typer.Option(..., help="CSV files labelled a-share, hk, us and crypto."),
    remaining: list[Path] = typer.Argument(None),
    out: Path | None = typer.Option(None, dir_okay=False),
) -> None:
    """Print the four-market panel scorecard with month-clustered uncertainty."""
    paths = [*inputs, *(remaining or [])]
    report = _execute(scorecard, paths)
    if out is not None:
        if any(out.resolve() == path.resolve() for path in paths):
            raise typer.BadParameter("Output would overwrite an input CSV")
        _execute(out.write_text, report, "utf-8")
    typer.echo(report, nl=False)


@app.command()
def finetune(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """Load a YAML configuration, fine-tune the model, and return the run ID."""
    settings = _execute(lambda: FineTuneRequest.model_validate(read_config(config)))
    typer.echo(_execute(run_finetune, settings, Catalog()))


@app.command(name="eval")
def evaluate(config: Path = typer.Option(..., exists=True, dir_okay=False)):
    """Run walk-forward evaluation and print the run ID."""
    settings = _execute(lambda: ExperimentConfig.model_validate(read_config(config)))
    typer.echo(_execute(run_evaluation, settings, Catalog()))


@app.command(name="reproduce")
def replay(manifest: Path = typer.Argument(..., exists=True, dir_okay=False)):
    """Rerun the experiment described by run.json."""
    def replay_run() -> str:
        catalog = Catalog()
        record = json.loads(manifest.read_text(encoding="utf-8"))
        if record["operation"] == "batch":
            return run_batch(BatchConfig.model_validate(record["config"]), catalog, record)
        return reproduce(manifest, catalog)

    typer.echo(_execute(replay_run))


@app.command()
def scan():
    """Scan the local model catalog, fine-tuning artifacts, and weight paths."""
    catalog = Catalog()
    models = catalog.models()
    typer.echo(f"Registered model versions: {len(models)}")
    for entry in models:
        availability = "Built in" if entry.weights_path is None else (
            "Local weights available" if catalog.path(entry.weights_path).exists() else "Local weights missing"
        )
        typer.echo(f"{entry.name}@{entry.version}  {entry.status}  {availability}")
