from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

import app.main as main_module
from app.core.database import create_research_run, insert_or_update_lead, update_lead_fields
from app.models.lead import LeadCreate
from app.services.health_report_service import generate_full_health_report


def _seed_health_records(conn):
    run_id = create_research_run(conn, run_name="Health report run", status="completed")
    approved_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(
            business_name="Health Ready Estates",
            website="https://health-ready.example",
            source_url="https://health-ready.example",
        ),
    )
    rejected_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(
            business_name="Health Rejected Blog",
            website="https://health-rejected.example",
            source_url="https://health-rejected.example",
        ),
    )
    update_lead_fields(
        conn,
        approved_id,
        {
            "lead_tier": "Tier 1",
            "icp_fit_score": 88,
            "source_type": "brave",
            "public_email": "sales@health-ready.example",
            "email_verification_status": "deliverable",
            "primary_decision_maker_name": "Asha Mehta",
        },
    )
    update_lead_fields(
        conn,
        rejected_id,
        {
            "source_type": "portal_seed",
            "public_email": "bad@invalid.example",
            "email_verification_status": "no_mx",
        },
    )
    conn.execute("UPDATE leads SET status = ? WHERE id = ?", ("approved", approved_id))
    conn.execute("UPDATE leads SET status = ? WHERE id = ?", ("rejected", rejected_id))
    conn.execute(
        """
        INSERT INTO activity_logs (event_type, message, source, lead_id, metadata, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "runner_timeout_error",
            "Task failed and was skipped.",
            "pytest",
            approved_id,
            json.dumps({"safe": True}),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    return run_id


def test_generate_full_health_report_counts_core_operating_metrics(temp_db):
    run_id = _seed_health_records(temp_db)

    report = generate_full_health_report(temp_db, run_id=run_id)

    assert report["backend"]["status"] == "ok"
    assert report["selected_run"]["run_id"] == run_id
    assert report["total_leads"] == 2
    assert {"status": "approved", "count": 1} in report["lead_status_counts"]
    assert report["email_verification"]["deliverable"] == 1
    assert report["email_verification"]["bad"] == 1
    assert report["decision_maker_coverage"]["tier_1_with_decision_maker"] == 1
    assert report["database"]["size_bytes"] > 0
    assert report["recent_errors"][0]["event_type"] == "runner_timeout_error"


def test_generate_full_health_report_channel_success_rates(temp_db):
    _seed_health_records(temp_db)

    report = generate_full_health_report(temp_db)
    channels = {row["channel"]: row for row in report["discovery_channel_performance"]}

    assert channels["brave"]["total_records"] == 1
    assert channels["brave"]["success_rate_percent"] == 100.0
    assert channels["portal_seed"]["rejected_records"] == 1


def test_full_health_report_endpoint_returns_ui_safe_report(tmp_path, monkeypatch):
    db_path = tmp_path / "health_api.db"

    def connection_factory():
        from app.core.database import get_connection, init_db

        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)
    seed_conn = connection_factory()
    run_id = _seed_health_records(seed_conn)
    seed_conn.close()

    with TestClient(main_module.app) as client:
        response = client.get(f"/health/full-report?run_id={run_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["selected_run"]["run_id"] == run_id
    serialized = json.dumps(payload)
    assert "BRAVE_SEARCH_API_KEY" not in serialized
    assert "api key" not in serialized.lower()
