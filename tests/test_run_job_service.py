from __future__ import annotations

import threading
import time

from app.core.database import (
    complete_research_run,
    create_research_run,
    get_connection,
    get_research_run,
    init_db,
    save_run_checkpoint,
    update_research_run_progress,
)
from app.services.run_job_service import (
    get_run_job_progress,
    get_run_job_state,
    request_cancel_run_job,
    reset_run_jobs_for_tests,
    start_run_job,
)


def _wait_for_status(run_id: int, status: str, connection_factory, timeout: float = 2.0) -> dict:
    deadline = time.monotonic() + timeout
    last_state = {}
    while time.monotonic() < deadline:
        last_state = get_run_job_state(run_id, connection_factory=connection_factory)
        if last_state.get("status") == status:
            return last_state
        time.sleep(0.02)
    return last_state


def test_run_job_starts_in_background_and_prevents_duplicate_active_job(tmp_path):
    db_path = tmp_path / "run_jobs.db"
    release = threading.Event()
    reset_run_jobs_for_tests()

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    class BlockingRunner:
        def __init__(self, guard):
            self.guard = guard

        def run_autonomous_research(self, run_id: int, confirmed: bool = True):
            self.guard.conn.execute("UPDATE research_runs SET status = 'running' WHERE run_id = ?", (run_id,))
            self.guard.conn.commit()
            release.wait(1.0)
            update_research_run_progress(self.guard.conn, run_id, tasks_completed=1, items_processed=2)
            save_run_checkpoint(self.guard.conn, run_id, tasks_completed=1, items_processed=2)
            complete_research_run(self.guard.conn, run_id, status="completed", notes="fake background run complete")
            return {"run_id": run_id, "status": "completed", "confirmed": confirmed}

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="background job", status="created")
    seed_conn.close()

    first = start_run_job(run_id, connection_factory=connection_factory, runner_factory=BlockingRunner)
    second = start_run_job(run_id, connection_factory=connection_factory, runner_factory=BlockingRunner)

    assert first["status"] in {"queued", "running"}
    assert second["already_running"] is True
    assert second["job_id"] == first["job_id"]

    release.set()
    final = _wait_for_status(run_id, "completed", connection_factory)
    progress = get_run_job_progress(run_id, connection_factory=connection_factory)

    assert final["status"] == "completed"
    assert progress["progress"]["tasks_completed"] == 1


def test_run_job_cancel_sets_stop_status_without_losing_checkpoint(tmp_path):
    db_path = tmp_path / "run_cancel.db"
    reset_run_jobs_for_tests()

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="cancel job", status="running")
    update_research_run_progress(seed_conn, run_id, tasks_completed=2, items_processed=5)
    save_run_checkpoint(seed_conn, run_id, tasks_completed=2, items_processed=5)
    seed_conn.close()

    cancelled = request_cancel_run_job(run_id, connection_factory=connection_factory)
    conn = connection_factory()
    run = get_research_run(conn, run_id)
    progress = get_run_job_progress(run_id, connection_factory=connection_factory)
    conn.close()

    assert cancelled["run_status"] == "stopped_by_user"
    assert run["status"] == "stopped_by_user"
    assert progress["progress"]["tasks_completed"] == 2


def test_completed_run_is_not_started_again(tmp_path):
    db_path = tmp_path / "run_completed.db"
    reset_run_jobs_for_tests()

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="completed job", status="completed")
    seed_conn.close()

    result = start_run_job(run_id, connection_factory=connection_factory)

    assert result["status"] == "completed"
    assert result["result"]["reason"] == "Run is already completed."
