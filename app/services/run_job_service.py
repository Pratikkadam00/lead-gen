from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict

import sqlite3

from app.core.database import (
    complete_research_run,
    get_connection,
    get_research_run,
    get_run_progress,
    init_db,
    stop_run,
)
from app.core.logger import utc_now
from app.core.security_guard import SecurityGuard
from app.services.autonomous_research_runner import AutonomousResearchRunner


ConnectionFactory = Callable[[], sqlite3.Connection]
RunnerFactory = Callable[[SecurityGuard], AutonomousResearchRunner]

ACTIVE_JOB_STATUSES = {"queued", "running", "cancel_requested"}


@dataclass
class RunJobState:
    job_id: str
    run_id: int
    status: str = "queued"
    created_at: str = field(default_factory=utc_now)
    started_at: str = ""
    completed_at: str = ""
    last_error: str = ""
    result: Dict[str, Any] = field(default_factory=dict)
    cancel_requested: bool = False

    def to_dict(self, *, run_status: str | None = None, already_running: bool = False) -> Dict[str, Any]:
        payload = {
            "job_id": self.job_id,
            "run_id": self.run_id,
            "status": self.status,
            "run_status": run_status or "",
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "last_error": self.last_error,
            "cancel_requested": self.cancel_requested,
            "already_running": already_running,
        }
        if self.result:
            payload["result"] = self.result
        return payload


_jobs_by_run: Dict[int, RunJobState] = {}
_lock = threading.Lock()


def _open_run(connection_factory: ConnectionFactory, run_id: int) -> tuple[sqlite3.Connection, Dict[str, Any]]:
    conn = connection_factory()
    init_db(conn)
    run = get_research_run(conn, run_id)
    if not run:
        conn.close()
        raise ValueError(f"Research run {run_id} not found.")
    return conn, run


def _job_status_for_final_run_status(run_status: str | None) -> str:
    if run_status in {"paused", "stopped_by_user", "failed"}:
        return str(run_status)
    return "completed"


def start_run_job(
    run_id: int,
    *,
    confirmed: bool = True,
    connection_factory: ConnectionFactory = get_connection,
    runner_factory: RunnerFactory = AutonomousResearchRunner,
) -> Dict[str, Any]:
    """Start or resume a research run in a background thread.

    This service is intentionally process-local. Durable progress remains in the
    existing research run/checkpoint tables, so a restarted backend can safely
    start the same run again and continue from pending work.
    """

    if not confirmed:
        raise ValueError("Human confirmation is required before starting a research run.")

    conn, run = _open_run(connection_factory, run_id)
    run_status = str(run.get("status") or "")
    conn.close()

    with _lock:
        existing = _jobs_by_run.get(run_id)
        if existing and existing.status in ACTIVE_JOB_STATUSES:
            return existing.to_dict(run_status=run_status, already_running=True)
        if run_status == "completed":
            completed = RunJobState(
                job_id=f"run-{run_id}-completed",
                run_id=run_id,
                status="completed",
                completed_at=utc_now(),
                result={"run_id": run_id, "status": "completed", "reason": "Run is already completed."},
            )
            _jobs_by_run[run_id] = completed
            return completed.to_dict(run_status=run_status)

        job = RunJobState(job_id=f"run-{run_id}-{uuid.uuid4().hex[:10]}", run_id=run_id)
        _jobs_by_run[run_id] = job
        thread = threading.Thread(
            target=_run_job_thread,
            args=(job.job_id, run_id, confirmed, connection_factory, runner_factory),
            daemon=True,
            name=f"research-run-{run_id}",
        )
        thread.start()
        return job.to_dict(run_status=run_status)


def _run_job_thread(
    job_id: str,
    run_id: int,
    confirmed: bool,
    connection_factory: ConnectionFactory,
    runner_factory: RunnerFactory,
) -> None:
    with _lock:
        job = _jobs_by_run.get(run_id)
        if not job or job.job_id != job_id:
            return
        job.status = "running"
        job.started_at = utc_now()

    conn: sqlite3.Connection | None = None
    try:
        conn = connection_factory()
        init_db(conn)
        guard = SecurityGuard(conn=conn)
        result = runner_factory(guard).run_autonomous_research(run_id, confirmed=confirmed)
        run = get_research_run(conn, run_id) or {}
        final_status = _job_status_for_final_run_status(run.get("status") or result.get("status"))
        with _lock:
            job = _jobs_by_run.get(run_id)
            if job and job.job_id == job_id:
                job.status = final_status
                job.completed_at = utc_now()
                job.result = result or {}
                job.cancel_requested = bool(job.cancel_requested or final_status == "stopped_by_user")
    except Exception as exc:
        safe_error = str(exc)
        if conn is not None:
            try:
                complete_research_run(conn, run_id, status="failed", notes="Run failed and can be resumed from the last checkpoint.")
            except Exception:
                pass
        with _lock:
            job = _jobs_by_run.get(run_id)
            if job and job.job_id == job_id:
                job.status = "failed"
                job.completed_at = utc_now()
                job.last_error = safe_error
                job.result = {"run_id": run_id, "status": "failed", "reason": "Run failed and can be resumed from the last checkpoint."}
    finally:
        if conn is not None:
            conn.close()


def get_run_job_state(
    run_id: int,
    *,
    connection_factory: ConnectionFactory = get_connection,
) -> Dict[str, Any]:
    conn, run = _open_run(connection_factory, run_id)
    run_status = str(run.get("status") or "")
    conn.close()
    with _lock:
        job = _jobs_by_run.get(run_id)
        if job:
            return job.to_dict(run_status=run_status)
    return {
        "job_id": "",
        "run_id": run_id,
        "status": "not_started",
        "run_status": run_status,
        "created_at": "",
        "started_at": "",
        "completed_at": "",
        "last_error": "",
        "cancel_requested": False,
        "already_running": False,
    }


def get_run_job_progress(
    run_id: int,
    *,
    connection_factory: ConnectionFactory = get_connection,
) -> Dict[str, Any]:
    conn, _run = _open_run(connection_factory, run_id)
    try:
        return {
            "job": get_run_job_state(run_id, connection_factory=connection_factory),
            "progress": get_run_progress(conn, run_id),
        }
    finally:
        conn.close()


def request_cancel_run_job(
    run_id: int,
    *,
    connection_factory: ConnectionFactory = get_connection,
) -> Dict[str, Any]:
    conn, _run = _open_run(connection_factory, run_id)
    try:
        stop_run(conn, run_id, notes="Stop requested through backend run job API.")
    finally:
        conn.close()
    with _lock:
        job = _jobs_by_run.get(run_id)
        if job and job.status in ACTIVE_JOB_STATUSES:
            job.status = "cancel_requested"
            job.cancel_requested = True
            return job.to_dict(run_status="stopped_by_user")
    return get_run_job_state(run_id, connection_factory=connection_factory)


def reset_run_jobs_for_tests() -> None:
    with _lock:
        _jobs_by_run.clear()
