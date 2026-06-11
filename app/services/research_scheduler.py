from __future__ import annotations

from typing import Any, Callable, Dict

from app.core.database import (
    create_research_run,
    get_latest_research_run,
    get_research_run,
    get_scheduler_progress,
    get_scheduler_state,
    list_search_tasks,
    pause_run,
    refresh_scheduler_counts,
    resume_run,
    stop_run,
    update_research_run_progress,
    update_scheduler_settings,
    update_scheduler_state,
)
from app.core.logger import log_activity, utc_now
from app.core.security_guard import SecurityGuard
from app.services.autonomous_research_runner import AutonomousResearchRunner, RunnerLimits


class ResearchScheduler:
    """Session-level controller around the existing queue-driven research runner."""

    def __init__(
        self,
        guard: SecurityGuard,
        *,
        runner_factory: Callable[[SecurityGuard, RunnerLimits], Any] | None = None,
        scheduler_id: int = 1,
    ):
        self.guard = guard
        self.scheduler_id = scheduler_id
        self.runner_factory = runner_factory or (
            lambda guard, limits: AutonomousResearchRunner(guard, limits=limits)
        )

    def save_settings(self, **settings: Any) -> Dict[str, Any]:
        state = update_scheduler_settings(self.guard.conn, self.scheduler_id, **settings)
        log_activity(
            self.guard.conn,
            "scheduler_settings_saved",
            "Scheduler settings were saved.",
            source="scheduler",
            metadata={key: state.get(key) for key in settings},
        )
        return state

    def start_session(self, *, selected_run_id: int | None = None, confirmed: bool = True) -> Dict[str, Any]:
        state = get_scheduler_state(self.guard.conn, self.scheduler_id)
        if not bool(state.get("scheduler_enabled")):
            state = update_scheduler_state(
                self.guard.conn,
                self.scheduler_id,
                status="disabled",
                notes="Scheduler is disabled.",
            )
            return {"status": state["status"], "reason": "Scheduler is disabled."}

        state = refresh_scheduler_counts(self.guard.conn, self.scheduler_id, run_id=state.get("last_run_id"))
        if self._target_reached(state):
            status = "target_reached" if bool(state.get("auto_pause_when_target_reached")) else "ready"
            state = update_scheduler_state(
                self.guard.conn,
                self.scheduler_id,
                status=status,
                notes="Target record count reached.",
                last_completed_at=utc_now(),
            )
            return {"status": state["status"], "reason": "Target record count reached.", "state": state}

        run_id = self._resolve_session_run(selected_run_id, state)
        self._apply_session_limits(run_id, state)
        update_scheduler_state(
            self.guard.conn,
            self.scheduler_id,
            status="running",
            last_run_id=run_id,
            last_started_at=utc_now(),
            notes="Scheduler session started.",
        )
        log_activity(
            self.guard.conn,
            "scheduler_session_started",
            f"Scheduler session started for run {run_id}.",
            source="scheduler",
            metadata={"run_id": run_id},
        )

        try:
            runner = self.runner_factory(self.guard, self._limits_from_state(state))
            result = runner.run_autonomous_research(run_id, confirmed=confirmed)
            refreshed = refresh_scheduler_counts(
                self.guard.conn,
                self.scheduler_id,
                run_id=run_id,
                increment_completed_sessions=True,
            )
            final_status = self._final_status_after_session(result, refreshed)
            refreshed = update_scheduler_state(
                self.guard.conn,
                self.scheduler_id,
                status=final_status,
                last_run_id=run_id,
                last_completed_at=utc_now(),
                failures_count=0 if final_status != "failure_limit_reached" else refreshed.get("failures_count"),
                notes=self._user_summary(result),
            )
            log_activity(
                self.guard.conn,
                "scheduler_session_completed",
                f"Scheduler session ended with status {final_status}.",
                source="scheduler",
                metadata={"run_id": run_id, "result": result},
            )
            return {"status": final_status, "run_id": run_id, "result": result, "state": refreshed}
        except Exception as exc:
            current = get_scheduler_state(self.guard.conn, self.scheduler_id)
            failures = int(current.get("failures_count") or 0) + 1
            status = (
                "failure_limit_reached"
                if failures >= int(current.get("max_consecutive_failures") or 10)
                else "paused"
            )
            update_scheduler_state(
                self.guard.conn,
                self.scheduler_id,
                status=status,
                failures_count=failures,
                last_completed_at=utc_now(),
                notes="Session failed and was safely paused.",
            )
            log_activity(
                self.guard.conn,
                "scheduler_session_failed",
                f"Scheduler session failed safely: {exc}",
                source="scheduler",
                metadata={"run_id": run_id, "status": status},
            )
            return {"status": status, "run_id": run_id, "reason": "Session failed and was safely paused."}

    def pause_session(self) -> Dict[str, Any]:
        state = get_scheduler_state(self.guard.conn, self.scheduler_id)
        if state.get("last_run_id"):
            pause_run(self.guard.conn, int(state["last_run_id"]), notes="Paused by scheduler.")
        return update_scheduler_state(
            self.guard.conn,
            self.scheduler_id,
            status="paused",
            notes="Scheduler session paused.",
        )

    def resume_session(self, *, confirmed: bool = True) -> Dict[str, Any]:
        state = get_scheduler_state(self.guard.conn, self.scheduler_id)
        if state.get("last_run_id"):
            resume_run(self.guard.conn, int(state["last_run_id"]))
        update_scheduler_state(
            self.guard.conn,
            self.scheduler_id,
            status="ready",
            notes="Scheduler session ready to resume.",
        )
        return self.start_session(selected_run_id=state.get("last_run_id"), confirmed=confirmed)

    def stop_session(self) -> Dict[str, Any]:
        state = get_scheduler_state(self.guard.conn, self.scheduler_id)
        if state.get("last_run_id"):
            stop_run(self.guard.conn, int(state["last_run_id"]), notes="Stopped by scheduler.")
        return update_scheduler_state(
            self.guard.conn,
            self.scheduler_id,
            status="stopped_by_user",
            last_completed_at=utc_now(),
            notes="Scheduler stopped by user.",
        )

    def progress(self) -> Dict[str, Any]:
        return get_scheduler_progress(self.guard.conn, self.scheduler_id)

    def _resolve_session_run(self, selected_run_id: int | None, state: Dict[str, Any]) -> int:
        if selected_run_id and get_research_run(self.guard.conn, int(selected_run_id)):
            run = get_research_run(self.guard.conn, int(selected_run_id)) or {}
            if run.get("status") == "paused":
                resume_run(self.guard.conn, int(selected_run_id))
            return int(selected_run_id)

        last_run_id = state.get("last_run_id")
        if last_run_id:
            run = get_research_run(self.guard.conn, int(last_run_id))
            if run and run.get("status") in {"created", "running", "paused"}:
                if run.get("status") == "paused":
                    resume_run(self.guard.conn, int(last_run_id))
                return int(last_run_id)

        latest = get_latest_research_run(self.guard.conn, include_legacy=False)
        if latest and latest.get("status") in {"created", "running", "paused"}:
            if latest.get("status") == "paused":
                resume_run(self.guard.conn, int(latest["run_id"]))
            return int(latest["run_id"])

        return create_research_run(
            self.guard.conn,
            run_name="Scheduled research session",
            country="Global",
            niche="luxury real estate developers",
            target_type="queued scheduler plan",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=int(state.get("target_record_count") or 100),
            max_search_queries=int(state.get("max_tasks_per_session") or 300),
            max_pages_total=int(state.get("max_records_processed_per_session") or 2000),
            max_runtime_minutes=float(state.get("max_runtime_minutes_per_session") or 180),
            max_tasks_per_run=int(state.get("max_tasks_per_session") or 300),
            max_items_per_run=int(state.get("max_records_processed_per_session") or 2000),
            max_consecutive_errors=int(state.get("max_consecutive_failures") or 10),
            status="created",
            notes="Created by scheduler. No outreach is sent.",
        )

    def _apply_session_limits(self, run_id: int, state: Dict[str, Any]) -> None:
        update_research_run_progress(
            self.guard.conn,
            run_id,
            notes="Scheduler session limits applied.",
        )
        self.guard.conn.execute(
            """
            UPDATE research_runs
            SET target_verified_leads = ?,
                max_runtime_minutes = ?,
                max_search_queries = ?,
                max_pages_total = ?,
                max_tasks_per_run = ?,
                max_items_per_run = ?,
                max_consecutive_errors = ?
            WHERE run_id = ?
            """,
            (
                int(state.get("target_record_count") or 100),
                float(state.get("max_runtime_minutes_per_session") or 180),
                int(state.get("max_tasks_per_session") or 300),
                int(state.get("max_records_processed_per_session") or 2000),
                int(state.get("max_tasks_per_session") or 300),
                int(state.get("max_records_processed_per_session") or 2000),
                int(state.get("max_consecutive_failures") or 10),
                run_id,
            ),
        )
        self.guard.conn.commit()

    def _limits_from_state(self, state: Dict[str, Any]) -> RunnerLimits:
        return RunnerLimits(
            target_verified_leads=int(state.get("target_record_count") or 100),
            max_search_queries=int(state.get("max_tasks_per_session") or 300),
            max_pages_total=int(state.get("max_records_processed_per_session") or 2000),
            max_runtime_minutes=float(state.get("max_runtime_minutes_per_session") or 180),
            max_tasks_per_run=int(state.get("max_tasks_per_session") or 300),
            max_items_per_run=int(state.get("max_records_processed_per_session") or 2000),
            max_consecutive_errors=int(state.get("max_consecutive_failures") or 10),
        )

    def _target_reached(self, state: Dict[str, Any]) -> bool:
        return int(state.get("current_verified_count") or 0) >= int(state.get("target_record_count") or 100)

    def _final_status_after_session(self, result: Dict[str, Any], state: Dict[str, Any]) -> str:
        if self._target_reached(state) and bool(state.get("auto_pause_when_target_reached")):
            return "target_reached"
        if result.get("status") == "paused":
            return "paused"
        if result.get("status") == "stopped_by_user":
            return "stopped_by_user"
        return "ready"

    def _user_summary(self, result: Dict[str, Any]) -> str:
        reason = result.get("stop_reason") or result.get("reason") or "Session completed."
        unsafe_terms = ["captcha", "bypass", "scrap", "bot block", "access control"]
        lowered = str(reason).lower()
        if any(term in lowered for term in unsafe_terms):
            return "Session completed with partial public research notes."
        return str(reason)
