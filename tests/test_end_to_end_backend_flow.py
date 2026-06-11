from __future__ import annotations

from app.agents.export_agent import ExportAgent
from app.core.database import (
    create_search_task,
    get_lead,
    get_leads_for_export,
    insert_or_update_lead,
    mark_domain_visited,
    record_api_usage,
    save_review,
)
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate, LeadStatus
from app.services.export_service import ExportService
from app.services.run_visibility_service import build_export_preview_summary
from tests.backend_test_utils import SECRET, assert_secret_not_present, csv_rows, insert_lead, lead_payload, make_run


def test_full_mocked_backend_flow_no_live_provider_or_secret_leak(tmp_path, temp_db):
    run_id = make_run(temp_db, name="E2E mocked run")
    task_id = create_search_task(temp_db, {"run_id": run_id, "final_query": "Dubai developer official website"})
    record_api_usage(temp_db, provider="brave", run_id=run_id, task_id=task_id, query="Dubai developer official website", requests_used=1, estimated_cost_usd=0.005)

    valid = insert_lead(temp_db, run_id=run_id, name="E2E Valid Developer", domain="e2evalid.example")
    bad = insert_lead(
        temp_db,
        run_id=run_id,
        name="E2E Blog Result",
        domain="e2eblog.example",
    )
    from app.core.database import update_lead_fields, update_lead_status

    update_lead_status(temp_db, bad, LeadStatus.REJECTED.value, review_notes="article_or_blog")
    update_lead_fields(temp_db, bad, {"rejection_reason": "article_or_blog"})
    reused = insert_lead(temp_db, run_id=run_id, name="E2E Reused Developer", domain="e2ereused.example")
    mark_domain_visited(temp_db, "https://e2ereused.example", run_id=run_id, lead_id=reused, cooldown_type="complete_lead_cooldown")
    duplicate_id, duplicate = insert_or_update_lead(
        temp_db,
        LeadCreate(**lead_payload(name="E2E Valid Developer", domain="e2evalid.example", run_id=run_id, phone="+971 4 555 1212")),
    )

    assert duplicate is True
    assert duplicate_id == valid
    assert get_lead(temp_db, valid)["public_phone"] == "+971 4 555 1212"
    assert get_lead(temp_db, bad)["status"] == LeadStatus.REJECTED.value

    save_review(temp_db, valid, status="approved", notes="Approved in mocked E2E.")
    candidates = get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=run_id)
    preview = build_export_preview_summary(candidates, candidates, run_id)

    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)
    path = agent.export_sales_action("csv", export_scope="current_run_only", selected_run_id=run_id)
    rows = csv_rows(path)
    exported_names = {row["Company"] for row in rows}

    assert preview["selected_run_id"] == run_id
    assert "E2E Valid Developer" in exported_names
    assert "E2E Blog Result" not in exported_names
    assert all("traceback" not in " ".join(row.values()).lower() for row in rows)
    assert_secret_not_present(rows)
