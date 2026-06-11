from __future__ import annotations

from pathlib import Path

from app.core.database import (
    complete_research_run,
    create_research_run,
    create_search_tasks,
    get_leads_for_export,
    get_next_search_task,
    get_research_run,
    get_scheduler_state,
    get_run_checkpoint,
    insert_or_update_lead,
    list_search_tasks,
    save_run_checkpoint,
    update_lead_fields,
    update_lead_status,
    update_research_run_progress,
    update_search_task,
)
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate, LeadStatus
from app.services.overnight_scheduler_service import (
    OvernightSessionProfile,
    apply_overnight_profile,
    run_overnight_session,
    windows_task_command,
)


def _seed_lead(conn, name: str, domain: str, run_id: int, *, exported: bool = False) -> int:
    lead_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(
            business_name=name,
            clean_company_name=name,
            website=f"https://{domain}",
            official_website=f"https://{domain}",
            source_url="phase14_test",
        ),
    )
    update_lead_status(conn, lead_id, LeadStatus.APPROVED.value, review_notes="Phase 14 scheduled-session seed.")
    update_lead_fields(
        conn,
        lead_id,
        {
            "validation_status": "verified",
            "first_seen_run_id": run_id,
            "last_seen_run_id": run_id,
            "current_run_id": run_id,
            "export_status": "exported" if exported else "never_exported",
            "updated_since_last_export": False,
            "is_archived": False,
            "is_duplicate_of": None,
            "canonical_lead_id": lead_id,
        },
    )
    return lead_id


def test_overnight_profile_applies_safe_limits(temp_db):
    guard = SecurityGuard(temp_db)
    profile = OvernightSessionProfile(
        target_record_count=120,
        max_runtime_minutes_per_session=90,
        max_tasks_per_session=300,
        max_records_processed_per_session=750,
        max_provider_requests_per_session=25,
        start_time="23:30",
    )

    state = apply_overnight_profile(guard, profile)

    assert bool(state["scheduler_enabled"]) is True
    assert int(state["target_record_count"]) == 120
    assert float(state["max_runtime_minutes_per_session"]) == 90
    assert int(state["max_tasks_per_session"]) == 25
    assert int(state["max_records_processed_per_session"]) == 750
    assert bool(state["skip_unchanged_records"]) is True
    assert bool(state["skip_previously_exported_records"]) is True
    assert state["next_run_at"] == "23:30"
    assert "one-shot" in state["notes"]


def test_overnight_session_uses_limits_and_saves_yield_report(temp_db, tmp_path):
    guard = SecurityGuard(temp_db)
    run_id = create_research_run(temp_db, run_name="Phase 14 bounded session", status="created")
    captured_limits = []

    class CapturingRunner:
        def __init__(self, runner_guard, limits):
            self.guard = runner_guard
            self.limits = limits
            captured_limits.append(limits)

        def run_autonomous_research(self, target_run_id: int, confirmed: bool = True):
            update_research_run_progress(self.guard.conn, target_run_id, tasks_completed=1, items_processed=2)
            save_run_checkpoint(self.guard.conn, target_run_id, tasks_completed=1, items_processed=2)
            complete_research_run(self.guard.conn, target_run_id, status="completed", notes="mock overnight complete")
            return {"run_id": target_run_id, "status": "completed", "stop_reason": "mock overnight complete"}

    result = run_overnight_session(
        guard,
        selected_run_id=run_id,
        profile=OvernightSessionProfile(
            max_runtime_minutes_per_session=45,
            max_tasks_per_session=40,
            max_records_processed_per_session=120,
            max_provider_requests_per_session=7,
        ),
        runner_factory=lambda runner_guard, limits: CapturingRunner(runner_guard, limits),
        export_dir=tmp_path,
    )

    assert result["status"] == "ready"
    assert result["run_id"] == run_id
    assert captured_limits
    assert captured_limits[0].max_runtime_minutes == 45
    assert captured_limits[0].max_tasks_per_run == 7
    assert captured_limits[0].max_search_queries == 7
    assert captured_limits[0].max_items_per_run == 120
    assert Path(result["yield_report_paths"]["csv"]).exists()
    assert Path(result["yield_report_paths"]["md"]).exists()
    assert result["yield_report"]["run_id"] == run_id


def test_overnight_session_pauses_when_target_already_reached(temp_db):
    guard = SecurityGuard(temp_db)
    run_id = create_research_run(temp_db, run_name="Phase 14 target run", status="created")
    _seed_lead(temp_db, "Already Verified Estates", "verified.example", run_id)

    def failing_runner(_guard, _limits):
        raise AssertionError("Runner should not start after target is already reached.")

    result = run_overnight_session(
        guard,
        selected_run_id=run_id,
        profile=OvernightSessionProfile(target_record_count=1),
        runner_factory=failing_runner,
    )

    assert result["status"] == "target_reached"
    assert get_scheduler_state(temp_db)["status"] == "target_reached"


def test_overnight_session_resumes_pending_work_without_repeating_completed_task(temp_db):
    guard = SecurityGuard(temp_db)
    run_id = create_research_run(temp_db, run_name="Phase 14 resume run", status="created")
    task_ids = create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "target_type": "developer",
                "query_template": "completed {city}",
                "final_query": "completed task query",
                "status": "pending",
            },
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "target_type": "developer",
                "query_template": "pending {city}",
                "final_query": "pending task query",
                "status": "pending",
            },
        ],
    )
    update_search_task(temp_db, task_ids[0], status="completed")
    processed_tasks = []

    class ResumeRunner:
        def __init__(self, runner_guard, limits):
            self.guard = runner_guard

        def run_autonomous_research(self, target_run_id: int, confirmed: bool = True):
            task = get_next_search_task(self.guard.conn, target_run_id)
            assert task is not None
            processed_tasks.append(task["task_id"])
            update_search_task(self.guard.conn, int(task["task_id"]), status="completed")
            save_run_checkpoint(
                self.guard.conn,
                target_run_id,
                tasks_completed=1,
                last_completed_task_id=int(task["task_id"]),
            )
            complete_research_run(self.guard.conn, target_run_id, status="completed", notes="resumed pending task")
            return {"run_id": target_run_id, "status": "completed", "stop_reason": "resumed pending task"}

    result = run_overnight_session(
        guard,
        selected_run_id=run_id,
        profile=OvernightSessionProfile(max_tasks_per_session=10, max_provider_requests_per_session=10),
        runner_factory=lambda runner_guard, limits: ResumeRunner(runner_guard, limits),
    )
    tasks = list_search_tasks(temp_db, run_id=run_id)
    checkpoint = get_run_checkpoint(temp_db, run_id)

    assert result["run_id"] == run_id
    assert processed_tasks == [task_ids[1]]
    assert {task["task_id"]: task["status"] for task in tasks}[task_ids[0]] == "completed"
    assert {task["task_id"]: task["status"] for task in tasks}[task_ids[1]] == "completed"
    assert int(checkpoint["last_completed_task_id"]) == task_ids[1]


def test_current_run_export_stays_fresh_only_for_scheduled_sessions(temp_db):
    old_run_id = create_research_run(temp_db, run_name="Old exported scheduled run", status="completed")
    new_run_id = create_research_run(temp_db, run_name="New overnight scheduled run", status="completed")
    old_lead_id = _seed_lead(temp_db, "Old Exported Estates", "oldexported.example", old_run_id, exported=True)
    new_lead_id = _seed_lead(temp_db, "Fresh Overnight Estates", "freshovernight.example", new_run_id)

    selected = get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=new_run_id)
    selected_ids = {int(record["lead"]["id"]) for record in selected}

    assert new_lead_id in selected_ids
    assert old_lead_id not in selected_ids


def test_windows_task_scheduler_scripts_are_one_shot_and_documented():
    project_root = Path.cwd()
    run_script = project_root / "scripts" / "run_overnight_session.py"
    register_script = project_root / "scripts" / "register_overnight_task.ps1"

    assert run_script.exists()
    assert register_script.exists()
    assert "one bounded session" in run_script.read_text(encoding="utf-8")
    register_source = register_script.read_text(encoding="utf-8")
    assert "Register-ScheduledTask" in register_source
    assert "MultipleInstances IgnoreNew" in register_source
    assert "24/7 loop" in register_source
    assert "run_overnight_session.py" in windows_task_command()
