from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict

from app.core.config import EXPORTS_DIR, PROJECT_ROOT
from app.core.database import (
    get_research_run,
    get_scheduler_state,
    refresh_scheduler_counts,
    update_scheduler_state,
)
from app.core.logger import log_activity, utc_now
from app.core.security_guard import SecurityGuard
from app.services.lead_yield_report_service import export_lead_yield_report, generate_lead_yield_report
from app.services.research_scheduler import ResearchScheduler


@dataclass(frozen=True)
class OvernightSessionProfile:
    """Bounded local scheduled-session profile.

    The profile intentionally starts one scheduler session and exits. Windows Task
    Scheduler can launch it repeatedly, but this service never runs an unlimited
    loop by itself.
    """

    schedule_name: str = "SalesResearchAgentOvernight"
    start_time: str = "22:00"
    target_record_count: int = 100
    max_runtime_minutes_per_session: float = 180
    max_tasks_per_session: int = 300
    max_records_processed_per_session: int = 2000
    max_consecutive_failures: int = 10
    max_provider_requests_per_session: int = 50
    auto_pause_when_target_reached: bool = True
    auto_resume_next_session: bool = True
    skip_unchanged_records: bool = True
    skip_previously_exported_records: bool = True
    export_scope: str = "current_run_only"

    def safe_task_limit(self) -> int:
        return max(1, min(int(self.max_tasks_per_session), int(self.max_provider_requests_per_session)))

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["effective_max_tasks_per_session"] = self.safe_task_limit()
        payload["session_model"] = "one_shot_bounded_session"
        return payload


def default_overnight_profile(**overrides: Any) -> OvernightSessionProfile:
    values = OvernightSessionProfile().to_dict()
    values.pop("effective_max_tasks_per_session", None)
    values.pop("session_model", None)
    values.update({key: value for key, value in overrides.items() if value is not None})
    return OvernightSessionProfile(**values)


def apply_overnight_profile(
    guard: SecurityGuard,
    profile: OvernightSessionProfile | None = None,
    *,
    scheduler_id: int = 1,
) -> Dict[str, Any]:
    profile = profile or OvernightSessionProfile()
    scheduler = ResearchScheduler(guard, scheduler_id=scheduler_id)
    state = scheduler.save_settings(
        scheduler_enabled=True,
        target_record_count=int(profile.target_record_count),
        max_runtime_minutes_per_session=float(profile.max_runtime_minutes_per_session),
        max_tasks_per_session=profile.safe_task_limit(),
        max_records_processed_per_session=int(profile.max_records_processed_per_session),
        max_consecutive_failures=int(profile.max_consecutive_failures),
        auto_pause_when_target_reached=bool(profile.auto_pause_when_target_reached),
        auto_resume_next_session=bool(profile.auto_resume_next_session),
        skip_unchanged_records=bool(profile.skip_unchanged_records),
        skip_previously_exported_records=bool(profile.skip_previously_exported_records),
    )
    state = update_scheduler_state(
        guard.conn,
        scheduler_id,
        status="ready",
        next_run_at=profile.start_time,
        notes=(
            "Overnight one-shot profile applied. Each scheduled launch runs one bounded session, "
            "then exits."
        ),
    )
    log_activity(
        guard.conn,
        "overnight_profile_applied",
        "Overnight scheduled-session profile was applied.",
        source="scheduler",
        metadata=profile.to_dict(),
    )
    return state


def run_overnight_session(
    guard: SecurityGuard,
    *,
    selected_run_id: int | None = None,
    profile: OvernightSessionProfile | None = None,
    confirmed: bool = True,
    runner_factory: Callable[..., Any] | None = None,
    scheduler_id: int = 1,
    export_dir: Path | None = None,
) -> Dict[str, Any]:
    profile = profile or OvernightSessionProfile()
    apply_overnight_profile(guard, profile, scheduler_id=scheduler_id)
    scheduler = ResearchScheduler(guard, runner_factory=runner_factory, scheduler_id=scheduler_id)
    result = scheduler.start_session(selected_run_id=selected_run_id, confirmed=confirmed)
    state = refresh_scheduler_counts(
        guard.conn,
        scheduler_id,
        run_id=result.get("run_id") or get_scheduler_state(guard.conn, scheduler_id).get("last_run_id"),
    )
    run_id = int(result.get("run_id") or state.get("last_run_id") or selected_run_id or 0)
    yield_report: Dict[str, Any] = {}
    yield_paths: Dict[str, str] = {}
    if run_id:
        yield_report = generate_lead_yield_report(guard.conn, run_id)
        yield_paths = export_lead_yield_report(yield_report, export_dir=export_dir or EXPORTS_DIR)
    payload = {
        "status": result.get("status") or state.get("status"),
        "run_id": run_id,
        "profile": profile.to_dict(),
        "scheduler_state": state,
        "session_result": result,
        "yield_report": yield_report,
        "yield_report_paths": yield_paths,
        "export_scope": profile.export_scope,
        "completed_at": utc_now(),
        "notes": "One bounded scheduled session finished. No outreach was sent.",
    }
    log_activity(
        guard.conn,
        "overnight_session_finished",
        f"Overnight scheduled session finished with status {payload['status']}.",
        source="scheduler",
        metadata={"run_id": run_id, "status": payload["status"], "yield_report_paths": yield_paths},
    )
    return payload


def windows_task_command(
    *,
    project_root: Path | None = None,
    python_exe: str = r".\.venv\Scripts\python.exe",
) -> str:
    root = project_root or PROJECT_ROOT
    return f'cd /d "{root}" && "{python_exe}" scripts\\run_overnight_session.py'
