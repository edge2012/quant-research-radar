"""用 SQLite 保存后台微调任务的状态。"""

import logging
import sqlite3
from contextlib import closing, contextmanager
from threading import Lock
from uuid import uuid4

from pydantic import BaseModel

from radar.catalog import Catalog
from radar.config import FineTuneRequest
from radar.eval.runner import run_finetune

logger = logging.getLogger(__name__)


class JobStatus(BaseModel):
    """Agent 可轮询的任务信息，进度取 0 到 1。"""

    status: str
    progress: float
    run_id: str | None
    error: str | None


class JobQueueFull(RuntimeError):
    """后台微调队列达到容量。"""


class Jobs:
    """在单服务进程内串行训练，持久化已完成状态。"""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.db = catalog.results / ".jobs.sqlite3"
        self.lock = Lock()

    @contextmanager
    def _connection(self):
        """为每次状态操作提供独立事务和连接。"""
        with closing(sqlite3.connect(self.db, timeout=10)) as connection, connection:
            connection.row_factory = sqlite3.Row
            yield connection

    def _initialize(self) -> None:
        """首次访问任务表时创建状态数据库。"""
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, progress REAL NOT NULL,
                    run_id TEXT, error TEXT
                )
            """)

    def recover(self) -> None:
        """服务重启后标记上次进程遗留的未完成任务。"""
        if self.db.exists():
            self._initialize()
            with self._connection() as db:
                db.execute("""
                    UPDATE jobs SET status='failed', error='服务重启，任务已中断'
                    WHERE status IN ('queued', 'running')
                """)

    def submit(self) -> str:
        """在事务内检查队列容量并创建任务。"""
        self._initialize()
        job_id = uuid4().hex
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')").fetchone()[0]
            if pending >= 4:
                raise JobQueueFull("微调队列已满")
            db.execute("INSERT INTO jobs VALUES (?, 'queued', 0, NULL, NULL)", (job_id,))
        return job_id

    def get(self, job_id: str) -> JobStatus | None:
        """查询指定任务的进度和结果。"""
        if not self.db.exists():
            return None
        with self._connection() as db:
            row = db.execute(
                "SELECT status, progress, run_id, error FROM jobs WHERE id=?", (job_id,),
            ).fetchone()
        return JobStatus.model_validate(dict(row)) if row is not None else None

    def _update(self, job_id: str, status: str, progress: float, run_id=None, error=None) -> None:
        """提交一次完整的任务状态转换。"""
        with self._connection() as db:
            db.execute(
                "UPDATE jobs SET status=?, progress=?, run_id=?, error=? WHERE id=?",
                (status, progress, run_id, error, job_id),
            )

    def execute(self, job_id: str, request: FineTuneRequest) -> None:
        """由 FastAPI 后台任务调用，记录成功结果或失败原因。"""
        with self.lock:
            self._update(job_id, "running", 0.1)

            def progress(value: float) -> None:
                """持久化当前训练阶段的进度。"""
                self._update(job_id, "running", value)

            try:
                run_id = run_finetune(request, self.catalog, progress=progress)
            except Exception as exc:
                logger.exception("微调任务失败 %s", job_id)
                current = self.get(job_id)
                self._update(job_id, "failed", current.progress if current else 0, error=str(exc))
            else:
                self._update(job_id, "succeeded", 1, run_id=run_id)
