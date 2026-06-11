from __future__ import annotations

from datetime import datetime, timedelta, timezone

import app.main as main_module
from app.core.database import (
    assign_lead_to_run,
    create_research_run,
    get_connection,
    init_db,
    insert_or_update_lead,
    save_evidence_records,
    save_review,
    save_trigger_records,
    update_lead_fields,
)
from app.models.lead import LeadCreate, LeadStatus
from fastapi.testclient import TestClient
from tests.backend_test_utils import insert_lead


def test_backend_health_and_permission_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        health = client.get("/health")
        permission = client.get("/permission/manual_csv")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert permission.status_code == 200
    assert permission.json()["connector_name"] == "manual_csv"


def test_backend_review_endpoint_updates_lead_status(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"
    seed_conn = get_connection(db_path)
    init_db(seed_conn)
    lead_id, _ = insert_or_update_lead(
        seed_conn,
        LeadCreate(
            business_name="Aurum Heights Developers",
            website="https://example.com",
            source_url="manual_test",
        ),
    )
    seed_conn.close()

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        response = client.post(f"/review/{lead_id}/approve", json={"notes": "Looks relevant."})
        leads = client.get("/leads", params={"status": "approved"})

    assert response.status_code == 200
    assert leads.status_code == 200
    assert leads.json()[0]["lead"]["id"] == lead_id


def test_backend_control_layer_creates_run_plan_and_reads_results(tmp_path, monkeypatch):
    db_path = tmp_path / "api_control.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        created = client.post(
            "/runs",
            json={
                "run_name": "API Dubai run",
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "target_verified_leads": 3,
                "max_search_queries": 5,
                "max_pages_total": 30,
                "max_runtime_minutes": 10,
                "use_brave_search": True,
                "use_portal_directories": True,
                "use_meta_ad_library": False,
                "status": "created",
            },
        )
        run_id = created.json()["run_id"]
        planned = client.post(f"/runs/{run_id}/plan", json={})
        tasks = client.get(f"/runs/{run_id}/tasks")
        summary = client.get(f"/runs/{run_id}/summary")
        results = client.get(f"/runs/{run_id}/results")

    assert created.status_code == 200
    assert created.json()["run"]["use_brave_search"] == 1
    assert created.json()["run"]["use_portal_directories"] == 1
    assert created.json()["run"]["use_meta_ad_library"] == 0
    assert planned.status_code == 200
    assert planned.json()["tasks_created"] > 0
    assert tasks.status_code == 200
    assert tasks.json()["tasks"]
    assert summary.status_code == 200
    assert summary.json()["run_id"] == run_id
    assert results.status_code == 200
    assert results.json()["selected_run_id"] == run_id


def test_backend_start_run_endpoint_wraps_runner(tmp_path, monkeypatch):
    db_path = tmp_path / "api_start.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    def fake_start_run_job(run_id: int, *, confirmed: bool = True, connection_factory=None):
        return {
            "job_id": f"run-{run_id}-fake",
            "run_id": run_id,
            "status": "running",
            "run_status": "created",
            "confirmed": confirmed,
            "already_running": False,
        }

    monkeypatch.setattr(main_module, "get_connection", connection_factory)
    monkeypatch.setattr(main_module, "start_run_job", fake_start_run_job)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API start run", status="created")
    seed_conn.close()

    with TestClient(main_module.app) as client:
        blocked = client.post(f"/runs/{run_id}/start", json={"confirmed": False})
        started = client.post(f"/runs/{run_id}/start", json={"confirmed": True})

    assert blocked.status_code == 400
    assert started.status_code == 200
    assert started.json()["accepted"] is True
    assert started.json()["job"]["status"] == "running"


def test_backend_run_job_state_and_cancel_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "api_job.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    def fake_job_state(run_id: int, *, connection_factory=None):
        return {"job_id": f"run-{run_id}-fake", "run_id": run_id, "status": "running", "run_status": "running"}

    def fake_job_progress(run_id: int, *, connection_factory=None):
        return {
            "job": fake_job_state(run_id),
            "progress": {"run_id": run_id, "run_status": "running", "tasks_completed": 1},
        }

    def fake_cancel(run_id: int, *, connection_factory=None):
        return {"job_id": f"run-{run_id}-fake", "run_id": run_id, "status": "cancel_requested", "run_status": "stopped_by_user"}

    monkeypatch.setattr(main_module, "get_connection", connection_factory)
    monkeypatch.setattr(main_module, "get_run_job_state", fake_job_state)
    monkeypatch.setattr(main_module, "get_run_job_progress", fake_job_progress)
    monkeypatch.setattr(main_module, "request_cancel_run_job", fake_cancel)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API job run", status="running")
    seed_conn.close()

    with TestClient(main_module.app) as client:
        state = client.get(f"/runs/{run_id}/job")
        progress = client.get(f"/runs/{run_id}/job/progress")
        cancel = client.post(f"/runs/{run_id}/job/cancel")

    assert state.status_code == 200
    assert state.json()["status"] == "running"
    assert progress.status_code == 200
    assert progress.json()["progress"]["tasks_completed"] == 1
    assert cancel.status_code == 200
    assert cancel.json()["job"]["status"] == "cancel_requested"


def test_backend_review_queue_refreshes_after_action(tmp_path, monkeypatch):
    db_path = tmp_path / "api_review_queue.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API review run", status="running")
    lead_id, _ = insert_or_update_lead(
        seed_conn,
        LeadCreate(
            business_name="API Review Estates",
            clean_company_name="API Review Estates",
            website="https://apireview.example",
            official_website="https://apireview.example",
            country="United Arab Emirates",
            city="Dubai",
            category="Real estate developer",
            source_url="manual_test",
        ),
    )
    save_review(seed_conn, lead_id, status="needs_more_research", notes="Needs review seed.")
    update_lead_fields(
        seed_conn,
        lead_id,
        {
            "manual_review_status": "needs_review",
            "current_run_id": run_id,
            "last_seen_run_id": run_id,
        },
    )
    seed_conn.close()

    with TestClient(main_module.app) as client:
        before = client.get("/review/queue", params={"run_id": run_id})
        action = client.post(f"/leads/{lead_id}/review-action", json={"action": "approve"})
        after = client.get("/review/queue", params={"run_id": run_id})

    assert before.status_code == 200
    assert before.json()["needs_review"]["total"] == 1
    assert action.status_code == 200
    assert action.json()["lead"]["status"] == LeadStatus.APPROVED.value
    assert after.status_code == 200
    assert after.json()["needs_review"]["total"] == 0
    assert after.json()["approved_ready_to_export"]["total"] == 1


def test_backend_export_memory_and_yield_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "api_export_memory.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API report run", country="UAE", city="Dubai", status="completed")
    seed_conn.close()

    with TestClient(main_module.app) as client:
        system = client.get("/system/check")
        brave = client.get("/brave/status", params={"run_id": run_id})
        preview = client.post("/exports/preview", json={"export_scope": "current_run_only", "selected_run_id": run_id})
        missing_run_preview = client.post("/exports/preview", json={"export_scope": "current_run_only"})
        memory = client.post("/memory", json={"run_id": run_id})
        yield_report = client.get(f"/runs/{run_id}/yield-report")

    assert system.status_code == 200
    assert brave.status_code == 200
    assert "provider_configured" in brave.json()
    assert "masked_api_key" not in brave.json()
    assert "api_key_configured" not in brave.json()
    assert preview.status_code == 200
    assert preview.json()["preview"]["selected_run_id"] == run_id
    assert missing_run_preview.status_code == 400
    assert "Select a run" in missing_run_preview.json()["detail"]
    assert memory.status_code == 200
    assert {"researched_domains", "search_task_history", "export_history", "duplicate_merge_history", "skipped_records"}.issubset(memory.json())
    assert yield_report.status_code == 200
    assert yield_report.json()["run_id"] == run_id


def test_export_preview_uses_sales_action_quality_gate(tmp_path, monkeypatch):
    db_path = tmp_path / "api_export_preview_gate.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="Preview gate run", country="UAE", city="Dubai", status="completed")
    lead_id = insert_lead(
        seed_conn,
        run_id=run_id,
        domain="previewgate.example",
        business_entity_type="Real estate company - needs review",
        target_match_status="Needs review",
    )
    seed_conn.close()

    with TestClient(main_module.app) as client:
        preview = client.post(
            "/exports/preview",
            json={
                "export_type": "sales_action_csv",
                "export_scope": "current_run_only",
                "selected_run_id": run_id,
                "only_not_contacted": True,
            },
        )
        generated = client.post(
            "/exports/generate",
            json={
                "export_type": "sales_action_csv",
                "export_scope": "current_run_only",
                "selected_run_id": run_id,
                "only_not_contacted": True,
            },
        )

    assert preview.status_code == 200
    payload = preview.json()
    assert payload["candidate_count"] == 1
    assert payload["selected_count"] == 0
    assert payload["selected_lead_ids"] == []
    assert payload["skipped_count"] == 1
    assert payload["preview"]["total_records_selected"] == 0
    assert str(lead_id) not in str(payload["selected_lead_ids"])
    assert generated.status_code == 400
    assert "No leads matched" in generated.json()["detail"]


def test_export_preview_defaults_to_only_not_contacted(tmp_path, monkeypatch):
    db_path = tmp_path / "api_export_not_contacted_default.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="Not contacted default", country="UAE", city="Dubai", status="completed")
    insert_lead(seed_conn, run_id=run_id, domain="notcontacteddefault.example", name="Not Contacted Default")
    contacted_id = insert_lead(seed_conn, run_id=run_id, domain="contacteddefault.example", name="Contacted Default")
    update_lead_fields(seed_conn, contacted_id, {"contact_status": "contacted"})
    seed_conn.close()

    with TestClient(main_module.app) as client:
        preview = client.post(
            "/exports/preview",
            json={
                "export_type": "sales_action_csv",
                "export_scope": "current_run_only",
                "selected_run_id": run_id,
            },
        )

    assert preview.status_code == 200
    payload = preview.json()
    assert payload["selected_count"] == 1
    assert payload["preview"]["already_contacted_records_skipped"] == 1


def test_backend_outreach_tracker_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "api_outreach.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API outreach run", country="UAE", city="Dubai", status="completed")
    lead_id, _ = insert_or_update_lead(
        seed_conn,
        LeadCreate(
            business_name="API Outreach Estates",
            clean_company_name="API Outreach Estates",
            website="https://apioutreach.example",
            official_website="https://apioutreach.example",
            country="United Arab Emirates",
            city="Dubai",
            category="Real estate developer",
            current_run_id=run_id,
            first_seen_run_id=run_id,
            last_seen_run_id=run_id,
            source_url="manual_test",
            status=LeadStatus.APPROVED,
        ),
    )
    seed_conn.close()

    with TestClient(main_module.app) as client:
        contact = client.post(
            f"/leads/{lead_id}/outreach/log-contact",
            json={"channel": "email", "notes": "Initial manual contact logged."},
        )
        reply = client.post(
            f"/leads/{lead_id}/outreach/log-reply",
            json={"interested": True, "notes": "Asked for workflow details."},
        )
        follow_up = client.post(
            f"/leads/{lead_id}/outreach/set-follow-up",
            json={"date": (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat(), "notes": "Follow up next week."},
        )
        pipeline = client.get("/outreach/pipeline")
        due = client.get("/outreach/due-follow-ups", params={"within_days": 30})
        stale = client.get("/outreach/stale-no-reply")

    assert contact.status_code == 200
    assert contact.json()["lead"]["contact_status"] == "contacted"
    assert reply.status_code == 200
    assert reply.json()["lead"]["contact_status"] == "replied_interested"
    assert follow_up.status_code == 200
    assert follow_up.json()["lead"]["next_follow_up_at"]
    assert pipeline.status_code == 200
    assert pipeline.json()["summary"]["counts"]["replied_interested"] == 1
    assert due.status_code == 200
    assert due.json()["rows"][0]["lead_id"] == lead_id
    assert stale.status_code == 200


def test_backend_result_rows_surface_priority_signals(tmp_path, monkeypatch):
    db_path = tmp_path / "api_priority.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    seed_conn = connection_factory()
    run_id = create_research_run(seed_conn, run_name="API priority run", country="UAE", city="Dubai", status="running")
    lead_id, _ = insert_or_update_lead(
        seed_conn,
        LeadCreate(
            business_name="Priority Developers",
            clean_company_name="Priority Developers",
            website="https://priority.example",
            official_website="https://priority.example",
            country="United Arab Emirates",
            city="Dubai",
            category="Real estate developer",
            source_url="manual_test",
        ),
    )
    assign_lead_to_run(seed_conn, lead_id, run_id)
    save_review(seed_conn, lead_id, status="needs_more_research", notes="Needs review priority seed.")
    update_lead_fields(seed_conn, lead_id, {"reactivated_hot": True, "manual_review_status": "needs_review"})
    save_trigger_records(
        seed_conn,
        lead_id,
        [
            {
                "trigger_type": "currently_running_meta_ads",
                "trigger_summary": "Active public Meta ads found.",
                "source_url": "https://www.facebook.com/ads/library/?q=Priority%20Developers&country=AE",
                "confidence_score": 80,
            }
        ],
    )
    save_evidence_records(
        seed_conn,
        lead_id,
        [
            {
                "field_name": "meta_ad_check",
                "value": '{"active_ads_found": true}',
                "source_url": "https://www.facebook.com/ads/library/?q=Priority%20Developers&country=AE",
                "evidence_snippet": "active_ads_found=true",
                "confidence_score": 80,
                "evidence_type": "meta_ad_check",
            }
        ],
    )
    seed_conn.close()

    with TestClient(main_module.app) as client:
        results = client.get(f"/runs/{run_id}/results")
        queue = client.get("/review/queue", params={"run_id": run_id})

    assert results.status_code == 200
    row = results.json()["rows"][0]
    assert row["Priority"] == "Reactivated Hot | Active Meta Ads"
    assert row["Meta Ads"] == "Active ads found"
    assert queue.status_code == 200
    assert queue.json()["needs_review"]["rows"][0]["Lead ID"] == lead_id
