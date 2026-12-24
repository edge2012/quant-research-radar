"""Store background fine-tuning job state in SQLite."""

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
    """Job details agents can poll, with progress from 0 to 1."""

    status: str
    progress: float
    run_id: str | None
    error: str | None


class JobQueueFull(RuntimeError):
    """The background fine-tuning queue has reached capacity."""


class Jobs:
    """Train jobs serially in one service process and persist their final states."""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.db = catalog.results / ".jobs.sqlite3"
        self.lock = Lock()

    @contextmanager
    def _connection(self):
        """Use a separate transaction and connection for each state operation."""
        with closing(sqlite3.connect(self.db, timeout=10)) as connection, connection:
            connection.row_factory = sqlite3.Row
            yield connection

    def _initialize(self) -> None:
        """Create the state database on first access to the jobs table."""
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, status TEXT NOT NULL, progress REAL NOT NULL,
                    run_id TEXT, error TEXT
                )
            """)

    def recover(self) -> None:
        """Mark unfinished jobs from the previous process after a service restart."""
        if self.db.exists():
            self._initialize()
            with self._connection() as db:
                db.execute("""
                    UPDATE jobs SET status='failed', error='Job interrupted by service restart'
                    WHERE status IN ('queued', 'running')
                """)

    def submit(self) -> str:
        """Check queue capacity and create the job in one transaction."""
        self._initialize()
        job_id = uuid4().hex
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued', 'running')").fetchone()[0]
            if pending >= 4:
                raise JobQueueFull("The fine-tuning queue is full")
            db.execute("INSERT INTO jobs VALUES (?, 'queued', 0, NULL, NULL)", (job_id,))
        return job_id

    def get(self, job_id: str) -> JobStatus | None:
        """Get the progress and result of a job."""
        if not self.db.exists():
            return None
        with self._connection() as db:
            row = db.execute(
                "SELECT status, progress, run_id, error FROM jobs WHERE id=?", (job_id,),
            ).fetchone()
        return JobStatus.model_validate(dict(row)) if row is not None else None

    def _update(self, job_id: str, status: str, progress: float, run_id=None, error=None) -> None:
        """Commit a complete job state transition."""
        with self._connection() as db:
            db.execute(
                "UPDATE jobs SET status=?, progress=?, run_id=?, error=? WHERE id=?",
                (status, progress, run_id, error, job_id),
            )

    def execute(self, job_id: str, request: FineTuneRequest) -> None:
        """Run as a FastAPI background task and record the result or error."""
        with self.lock:
            self._update(job_id, "running", 0.1)

            def progress(value: float) -> None:
                """Persist progress for the current training phase."""
                self._update(job_id, "running", value)

            try:
                run_id = run_finetune(request, self.catalog, progress=progress)
            except Exception as exc:
                logger.exception("Fine-tuning job failed: %s", job_id)
                current = self.get(job_id)
                self._update(job_id, "failed", current.progress if current else 0, error=str(exc))
            else:
                self._update(job_id, "succeeded", 1, run_id=run_id)
