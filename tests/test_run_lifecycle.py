from __future__ import annotations

from app.core.database import (
    complete_research_run,
    create_research_run,
    get_latest_research_run,
    get_research_run,
    get_run_progress,
    pause_run,
    resume_run,
    save_run_checkpoint,
    stop_run,
    update_research_run_progress,
)


def test_new_run_gets_unique_id_and_saves_inputs(temp_db):
    first = create_research_run(temp_db, run_name="Dubai", country="UAE", city="Dubai", niche="real estate", target_type="developer")
    second = create_research_run(temp_db, run_name="Pune", country="India", city="Pune", niche="real estate", target_type="developer")

    assert first != second
    run = get_research_run(temp_db, first)
    assert run["run_name"] == "Dubai"
    assert run["country"] == "UAE"
    assert run["city"] == "Dubai"


def test_latest_run_lookup_excludes_legacy_by_default(temp_db):
    legacy = create_research_run(temp_db, run_name="Legacy imported data", status="completed")
    current = create_research_run(temp_db, run_name="Current run", status="running")

    assert get_latest_research_run(temp_db)["run_id"] == current
    assert get_research_run(temp_db, legacy)["run_name"] == "Legacy imported data"


def test_run_status_transitions_and_completion_timestamp(temp_db):
    run_id = create_research_run(temp_db, run_name="Lifecycle", status="created")

    resume_run(temp_db, run_id)
    assert get_research_run(temp_db, run_id)["status"] == "running"
    pause_run(temp_db, run_id, notes="operator pause")
    assert get_research_run(temp_db, run_id)["status"] == "paused"
    resume_run(temp_db, run_id)
    stop_run(temp_db, run_id, notes="operator stop")
    assert get_research_run(temp_db, run_id)["status"] == "stopped_by_user"
    complete_research_run(temp_db, run_id, status="completed")
    completed = get_research_run(temp_db, run_id)
    assert completed["status"] == "completed"
    assert completed["completed_at"]


def test_progress_and_checkpoint_counts_stay_consistent(temp_db):
    run_id = create_research_run(temp_db, run_name="Progress", target_verified_leads=5)
    update_research_run_progress(temp_db, run_id, tasks_completed=1, items_processed=2, duplicates_skipped=1)
    checkpoint = save_run_checkpoint(temp_db, run_id, current_task_id=9, tasks_completed=2, items_processed=4)
    progress = get_run_progress(temp_db, run_id)

    assert checkpoint["current_task_id"] == 9
    assert progress["current_task_id"] == 9
    assert progress["tasks_completed"] == 2
    assert progress["items_processed"] == 4
    assert progress["target_verified_leads"] == 5
