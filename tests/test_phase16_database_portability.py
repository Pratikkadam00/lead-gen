from __future__ import annotations

from app.core.database import init_db
from app.core.db_capabilities import get_database_capability_report, postgres_migration_checklist
from app.models.lead import LeadCreate, LeadStatus
from app.repositories import AppRepositories


def test_repository_facade_supports_core_sqlite_workflow(temp_db):
    repos = AppRepositories(temp_db)

    run_id = repos.runs.create(
        run_name="Phase 16 repository run",
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer",
        status="created",
    )
    task_ids = repos.search_tasks.create_many(
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "developer {city}",
                "final_query": "Dubai developer official website",
                "priority": 90,
            }
        ]
    )
    lead_id, created = repos.leads.upsert(
        LeadCreate(
            business_name="Phase 16 Estates",
            clean_company_name="Phase 16 Estates",
            website="https://phase16.example",
            official_website="https://phase16.example",
            source_url="phase16_test",
            status=LeadStatus.NEEDS_REVIEW,
        )
    )
    repos.leads.update_fields(
        lead_id,
        {
            "current_run_id": run_id,
            "first_seen_run_id": run_id,
            "last_seen_run_id": run_id,
            "validation_status": "verified",
            "best_contact_path": "sales@phase16.example",
            "best_contact_path_type": "email",
            "best_contact_path_quality": "strong",
            "public_email": "sales@phase16.example",
            "email_confidence_score": 90,
        },
    )
    repos.search_tasks.update(task_ids[0], status="completed", leads_found=1, verified_leads_found=1)
    repos.runs.update_progress(run_id, tasks_completed=1, items_processed=1)

    run = repos.runs.get(run_id)
    lead = repos.leads.get(lead_id)
    tasks = repos.search_tasks.list(run_id=run_id)
    progress = repos.runs.progress(run_id)

    assert isinstance(created, bool)
    assert lead_id > 0
    assert run and run["run_name"] == "Phase 16 repository run"
    assert lead and lead["clean_company_name"] == "Phase 16 Estates"
    assert tasks[0]["status"] == "completed"
    assert progress["tasks_completed"] == 1


def test_repository_scheduler_and_export_records_work_without_schema_change(temp_db, tmp_path):
    repos = AppRepositories(temp_db)

    state = repos.scheduler.update_settings(
        scheduler_enabled=True,
        target_record_count=25,
        max_runtime_minutes_per_session=30,
        max_tasks_per_session=10,
        max_records_processed_per_session=100,
    )
    export_id = repos.exports.create_record(
        "csv",
        str(tmp_path / "phase16.csv"),
        0,
        export_name="Phase 16 empty export",
        export_scope="current_run_only",
        exported_lead_ids=[],
    )
    exports = repos.exports.list()

    assert state["status"] == "ready"
    assert int(state["target_record_count"]) == 25
    assert exports[0]["export_id"] == export_id
    assert exports[0]["export_scope"] == "current_run_only"


def test_database_capability_report_documents_current_sqlite_engine(temp_db):
    report = get_database_capability_report(temp_db)

    assert report["engine"] == "sqlite"
    assert report["foreign_keys_enabled"] is True
    assert report["table_count"] >= 10
    assert "local single-operator" in report["intended_use"]
    assert any("Repository wrappers" in note for note in report["notes"])


def test_postgres_migration_checklist_is_explicitly_future_work():
    checklist = postgres_migration_checklist()
    joined = " ".join(checklist).lower()

    assert len(checklist) >= 6
    assert "sqlite as the source of truth" in joined
    assert "repository" in joined
    assert "jsonb" in joined
    assert "rollback" in joined


def test_repeated_init_db_migrations_are_idempotent(temp_db):
    before = {
        row["name"]: row["sql"]
        for row in temp_db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
        if not row["name"].startswith("sqlite_")
    }

    init_db(temp_db)
    init_db(temp_db)

    after = {
        row["name"]: row["sql"]
        for row in temp_db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
        if not row["name"].startswith("sqlite_")
    }

    assert before.keys() == after.keys()
    assert "leads" in after
    assert "research_runs" in after
    assert "scheduler_state" in after
