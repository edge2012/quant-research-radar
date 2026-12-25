"""Generate reproducibility metadata and publish run artifacts atomically."""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pandas as pd

from radar.catalog import Catalog


def utc_now() -> str:
    """Return the current UTC time in ISO format."""
    return datetime.now(UTC).isoformat()


def _file_hash(path: Path) -> str:
    """Stream file contents to limit memory use for large snapshots."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(path: Path) -> str:
    """Compute SHA-256 for a file or a sorted directory manifest."""
    if path.is_file():
        return _file_hash(path)
    if not path.is_dir():
        raise FileNotFoundError(f"File or directory does not exist: {path}")
    entries = [(p.relative_to(path).as_posix(), _file_hash(p))
               for p in sorted(path.rglob("*")) if p.is_file()]
    return _json_hash(entries)


def _json_hash(value) -> str:
    """Compute a digest using deterministic JSON encoding."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def frame_hash(frame: pd.DataFrame) -> str:
    """Hash the schema and rows of a synthetic input."""
    digest = hashlib.sha256(str(list(zip(frame.columns, map(str, frame.dtypes)))).encode())
    digest.update(pd.util.hash_pandas_object(frame, index=False).to_numpy(dtype="<u8").tobytes())
    return digest.hexdigest()


def _code_hash() -> str:
    """Hash the source in use, including uncommitted changes."""
    source = Path(__file__).resolve().parent
    return _json_hash([(p.relative_to(source).as_posix(), _file_hash(p))
                       for p in sorted(source.rglob("*.py"))])


def _freeze() -> str:
    """List the dependencies installed for the current interpreter."""
    commands = []
    if shutil.which("uv"):
        commands.append(["uv", "--no-cache", "pip", "freeze", "--python", sys.executable])
    commands.append([sys.executable, "-m", "pip", "freeze"])
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return result.stdout
    raise RuntimeError("Cannot capture the environment. Install uv or pip in the service environment.")


class Run:
    """Manage the run ID, timings, input hashes, and results directory."""

    def __init__(self, catalog: Catalog, operation: str, config: dict):
        self.catalog = catalog
        self.run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
        self.started_at = utc_now()
        self.started = perf_counter()
        self.timings: dict[str, float] = {}
        self.operation = operation
        self.config = config
        self.code_hash = _code_hash()

    def mark(self, phase: str, started: float) -> None:
        """Record elapsed time for a phase in seconds."""
        self.timings[phase] = perf_counter() - started

    def verify(self, expected: dict, **hashes: str) -> None:
        """Verify the source, weights, and data before rerunning."""
        for name, value in {"code_hash": self.code_hash, **hashes}.items():
            if expected.get(name) != value:
                raise ValueError(f"Reproduction input check failed: {name}")

    def publish(
        self, *, predictions: pd.DataFrame, trades: pd.DataFrame, nav: pd.DataFrame,
        report: str, data_hash: str, weights_hash: str, extra: dict | None = None,
        checkpoint: Path | None = None,
    ) -> str:
        """Publish the directory after writing all seven files, plus a weights subdirectory for fine-tuning."""
        def write_outputs(staged: Path) -> None:
            for name, frame in (("predictions", predictions), ("trades", trades), ("nav", nav)):
                frame.to_parquet(staged / f"{name}.parquet", index=False)
            (staged / "report.md").write_text(report, encoding="utf-8")
            if checkpoint is not None:
                shutil.copytree(checkpoint, staged / "weights")

        return self._publish(write_outputs, data_hash, weights_hash, extra)

    def publish_files(
        self, files: dict[str, str], *, data_hash: str, weights_hash: str, extra: dict | None = None,
    ) -> str:
        """Publish text outputs alongside the shared run metadata and replay script."""
        def write_outputs(staged: Path) -> None:
            for name, content in files.items():
                output = staged / name
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8")

        return self._publish(write_outputs, data_hash, weights_hash, extra)

    def _publish(
        self, write_outputs: Callable[[Path], None], data_hash: str, weights_hash: str, extra: dict | None,
    ) -> str:
        start = perf_counter()
        env = _freeze()
        git = None
        if shutil.which("git"):
            git = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=self.catalog.root,
                capture_output=True, text=True, check=False,
            )
        code_sha = git.stdout.strip() if git is not None and git.returncode == 0 else self.code_hash
        self.catalog.results.mkdir(parents=True, exist_ok=True)
        staged = Path(tempfile.mkdtemp(prefix=".run-", dir=self.catalog.results))
        try:
            write_outputs(staged)
            (staged / "env.txt").write_text(env, encoding="utf-8")
            script = staged / "reproduce.sh"
            script.write_text(
                '''#!/bin/sh
set -e
RUN_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$RUN_DIR/../.." && pwd)"
if [ -x "$ROOT/.venv/bin/radar" ]; then
  exec "$ROOT/.venv/bin/radar" reproduce "$RUN_DIR/run.json"
elif command -v radar >/dev/null 2>&1; then
  exec radar reproduce "$RUN_DIR/run.json"
else
  exec uv run --project "$ROOT" radar reproduce "$RUN_DIR/run.json"
fi
''',
                encoding="utf-8",
            )
            script.chmod(0o755)
            self.mark("artifacts", start)
            self.mark("total", self.started)
            manifest = {
                "run_id": self.run_id, "operation": self.operation, "code_sha": code_sha,
                "code_hash": self.code_hash, "weights_hash": weights_hash, "data_hash": data_hash,
                "config": self.config, "env_lock_hash": _file_hash(staged / "env.txt"),
                "hardware": {
                    "system": platform.system(), "release": platform.release(),
                    "machine": platform.machine(), "processor": platform.processor(),
                    "python": platform.python_version(),
                    "device": self.config.get("device", self.config.get("config", {}).get("device")),
                },
                "started_at": self.started_at, "finished_at": utc_now(), "timings": self.timings,
                **(extra or {}),
            }
            (staged / "run.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            staged.rename(self.catalog.results / self.run_id)
        finally:
            if staged.exists():
                shutil.rmtree(staged)
        return self.run_id
