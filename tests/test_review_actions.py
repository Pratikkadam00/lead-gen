from __future__ import annotations

from app.core.database import get_lead, get_leads_for_export, save_review, update_lead_fields
from app.models.lead import LeadStatus
from tests.backend_test_utils import insert_lead, make_run


def test_approve_moves_record_out_of_needs_review_and_into_exportable(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, status=LeadStatus.NEEDS_REVIEW)

    save_review(temp_db, lead_id, status="approved", notes="Approved by backend test.")
    lead = get_lead(temp_db, lead_id)

    assert lead["status"] == LeadStatus.APPROVED.value
    assert lead["manual_review_status"] == "approved"
    ids = {record["lead"]["id"] for record in get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=run_id)}
    assert lead_id in ids


def test_reject_archive_and_do_not_export_hide_from_active_export(temp_db):
    run_id = make_run(temp_db)
    rejected = insert_lead(temp_db, run_id=run_id, status=LeadStatus.NEEDS_REVIEW)
    archived = insert_lead(temp_db, run_id=run_id, domain="archiveaction.example")
    blocked = insert_lead(temp_db, run_id=run_id, domain="blockaction.example")

    save_review(temp_db, rejected, status="rejected", notes="Wrong company.")
    update_lead_fields(temp_db, archived, {"is_archived": True})
    update_lead_fields(temp_db, blocked, {"export_status": "do_not_export"})
    ids = {record["lead"]["id"] for record in get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=run_id)}
    assert rejected not in ids
    assert archived not in ids
    assert blocked not in ids


def test_save_for_later_group_state_is_distinct_from_rejected(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id)
    update_lead_fields(temp_db, lead_id, {"manual_review_status": "save_for_later", "status": LeadStatus.NEEDS_REVIEW.value})
    lead = get_lead(temp_db, lead_id)
    assert lead["manual_review_status"] == "save_for_later"
    assert lead["status"] != LeadStatus.REJECTED.value


def test_removing_do_not_export_restores_only_quality_eligible_record(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, export_status="do_not_export")
    update_lead_fields(temp_db, lead_id, {"export_status": "never_exported"})
    ids = {record["lead"]["id"] for record in get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=run_id)}
    assert lead_id in ids
