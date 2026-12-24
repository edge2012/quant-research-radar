"""生成复现元数据并原子发布实验产物。"""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pandas as pd

from radar.catalog import Catalog


def utc_now() -> str:
    """以 UTC ISO 格式返回当前时间。"""
    return datetime.now(UTC).isoformat()


def _file_hash(path: Path) -> str:
    """流式读取文件，控制大快照的内存开销。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(path: Path) -> str:
    """对单文件或有序的目录文件清单计算 SHA-256。"""
    if path.is_file():
        return _file_hash(path)
    if not path.is_dir():
        raise FileNotFoundError(f"文件或目录不存在：{path}")
    entries = [(p.relative_to(path).as_posix(), _file_hash(p))
               for p in sorted(path.rglob("*")) if p.is_file()]
    return _json_hash(entries)


def _json_hash(value) -> str:
    """用确定的 JSON 编码计算摘要。"""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def frame_hash(frame: pd.DataFrame) -> str:
    """对合成输入的模式和各行内容计算校验值。"""
    digest = hashlib.sha256(str(list(zip(frame.columns, map(str, frame.dtypes)))).encode())
    digest.update(pd.util.hash_pandas_object(frame, index=False).to_numpy(dtype="<u8").tobytes())
    return digest.hexdigest()


def _code_hash() -> str:
    """检查当前实际运行的源码，包括尚未提交的改动。"""
    source = Path(__file__).resolve().parent
    return _json_hash([(p.relative_to(source).as_posix(), _file_hash(p))
                       for p in sorted(source.rglob("*.py"))])


def _freeze() -> str:
    """抓取当前解释器的已安装依赖列表。"""
    commands = []
    if shutil.which("uv"):
        commands.append(["uv", "--no-cache", "pip", "freeze", "--python", sys.executable])
    commands.append([sys.executable, "-m", "pip", "freeze"])
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return result.stdout
    raise RuntimeError("无法生成环境快照，请在服务环境中提供 uv 或 pip")


class Run:
    """管理运行标识、计时、输入摘要和结果目录。"""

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
        """记录阶段耗时，单位为秒。"""
        self.timings[phase] = perf_counter() - started

    def verify(self, expected: dict, **hashes: str) -> None:
        """在重跑前校验源码、权重和数据。"""
        for name, value in {"code_hash": self.code_hash, **hashes}.items():
            if expected.get(name) != value:
                raise ValueError(f"复现输入校验失败：{name}")

    def publish(
        self, *, predictions: pd.DataFrame, trades: pd.DataFrame, nav: pd.DataFrame,
        report: str, data_hash: str, weights_hash: str, extra: dict | None = None,
        checkpoint: Path | None = None,
    ) -> str:
        """写齐七个标准文件后发布目录，微调另保存权重子目录。"""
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
            for name, frame in (("predictions", predictions), ("trades", trades), ("nav", nav)):
                frame.to_parquet(staged / f"{name}.parquet", index=False)
            (staged / "report.md").write_text(report, encoding="utf-8")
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
            if checkpoint is not None:
                shutil.copytree(checkpoint, staged / "weights")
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
