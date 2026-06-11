from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.agents.export_agent import ExportAgent
from app.core.database import create_export_record, get_lead, get_leads_for_export, get_full_lead_records, mark_domain_visited, record_lead_export, update_lead_fields, update_lead_status
from app.core.security_guard import SecurityGuard
from app.services.export_service import ExportService, SALES_ACTION_COLUMNS
from app.services.outreach_tracker_service import OutreachTrackerService
from app.services.run_visibility_service import build_export_preview_summary, build_run_export_filename
from tests.backend_test_utils import SECRET, assert_secret_not_present, csv_rows, insert_lead, make_run


def test_export_preview_current_run_excludes_old_runs(temp_db):
    old_run = make_run(temp_db, name="Old")
    current_run = make_run(temp_db, name="Current")
    old = insert_lead(temp_db, run_id=old_run, domain="oldpreview.example")
    current = insert_lead(temp_db, run_id=current_run, domain="currentpreview.example")

    candidate_records = get_full_lead_records(temp_db, lead_ids=[old, current])
    selected = get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=current_run)
    summary = build_export_preview_summary(candidate_records, selected, current_run)

    assert [record["lead"]["id"] for record in selected] == [current]
    assert summary["total_records_selected"] == 1


def test_export_scopes_select_never_exported_updated_and_selected_records(temp_db):
    run_id = make_run(temp_db)
    never = insert_lead(temp_db, run_id=run_id, domain="neverexport.example")
    updated = insert_lead(temp_db, run_id=run_id, domain="updatedexport.example", export_status="updated_after_export", updated_since_last_export=True)
    exported = insert_lead(temp_db, run_id=run_id, domain="alreadyexport.example")
    export_id = create_export_record(temp_db, "csv", "dummy.csv", 1, run_id=run_id)
    record_lead_export(temp_db, exported, export_id)

    assert never in {r["lead"]["id"] for r in get_leads_for_export(temp_db, "never_exported_only")}
    assert updated in {r["lead"]["id"] for r in get_leads_for_export(temp_db, "updated_since_last_export")}
    assert [r["lead"]["id"] for r in get_leads_for_export(temp_db, "selected_leads_only", selected_lead_ids=[never])] == [never]


def test_full_reexport_requires_confirmation(temp_db):
    make_run(temp_db)
    try:
        get_leads_for_export(temp_db, "all_approved_reexport")
    except PermissionError as exc:
        assert "confirmation" in str(exc).lower()
    else:
        raise AssertionError("Expected explicit confirmation requirement")


def test_sales_action_export_marks_records_and_uses_plain_columns(tmp_path, temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="salesexport.example",
        decision_maker_name="Jane Farrow",
        decision_maker_title="Founder",
        decision_maker_source_url="https://salesexport.example/press",
        decision_maker_confidence=90,
        decision_maker_confidence_score=90,
        primary_decision_maker_name="Jane Farrow",
        primary_decision_maker_title="Founder",
        primary_decision_maker_source_url="https://salesexport.example/press",
        primary_decision_maker_confidence="high",
    )
    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)

    path = agent.export_sales_action("csv", export_scope="current_run_only", selected_run_id=run_id)
    rows = csv_rows(path)
    lead = get_lead(temp_db, lead_id)

    assert path.name.startswith(build_run_export_filename("sales_action_export", {"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai"}, run_id)[:24])
    assert list(rows[0].keys()) == SALES_ACTION_COLUMNS
    assert lead["export_count"] == 1
    assert lead["last_export_id"]
    assert_secret_not_present(rows)
    assert "Contact Status" in rows[0]
    assert "Outreach Notes" in rows[0]
    assert rows[0]["Decision Maker Name"] == "Jane Farrow"
    assert rows[0]["Decision Maker Title"] == "Founder"
    assert rows[0]["Decision Maker Source"] == "https://salesexport.example/press"
    assert rows[0]["Suggested First Message"].startswith("Hi Jane Farrow,")


def test_sales_action_export_excludes_invalid_decision_maker_phrases(tmp_path, temp_db):
    run_id = make_run(temp_db)
    insert_lead(
        temp_db,
        run_id=run_id,
        domain="invaliddmexport.example",
        decision_maker_name="Admin Finance Sales Support",
        decision_maker_title="CEO",
        decision_maker_confidence=90,
        decision_maker_confidence_score=90,
        primary_decision_maker_name="Admin Finance Sales Support",
        primary_decision_maker_title="CEO",
        primary_decision_maker_confidence="high",
    )
    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)

    path = agent.export_sales_action("csv", export_scope="current_run_only", selected_run_id=run_id)
    rows = csv_rows(path)

    assert rows[0]["Decision Maker Name"] == ""
    assert not rows[0]["Suggested First Message"].startswith("Hi Admin Finance Sales Support,")


def test_sales_action_export_excludes_title_fragment_decision_maker_name(tmp_path, temp_db):
    run_id = make_run(temp_db)
    insert_lead(
        temp_db,
        run_id=run_id,
        domain="titlefragmentdm.example",
        decision_maker_name="Mr. Paul Palmer Chief",
        decision_maker_title="CEO",
        decision_maker_confidence=90,
        decision_maker_confidence_score=90,
        primary_decision_maker_name="Mr. Paul Palmer Chief",
        primary_decision_maker_title="CEO",
        primary_decision_maker_confidence="high",
    )
    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)

    path = agent.export_sales_action("csv", export_scope="current_run_only", selected_run_id=run_id)
    rows = csv_rows(path)

    assert rows[0]["Decision Maker Name"] == ""
    assert rows[0]["Decision Maker Title"] == ""


def test_sales_action_export_can_hide_already_contacted_records(tmp_path, temp_db):
    run_id = make_run(temp_db)
    fresh = insert_lead(temp_db, run_id=run_id, domain="notcontactedexport.example")
    contacted = insert_lead(temp_db, run_id=run_id, domain="alreadycontactedexport.example")
    OutreachTrackerService(temp_db).log_contact(contacted, "email", "Initial pitch sent manually.")
    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)
    selected_before_export = {
        record["lead"]["id"]
        for record in get_leads_for_export(temp_db, "current_run_only", selected_run_id=run_id, only_not_contacted=True)
    }

    path = agent.export_sales_action(
        "csv",
        export_scope="current_run_only",
        selected_run_id=run_id,
        only_not_contacted=True,
    )
    rows = csv_rows(path)

    assert selected_before_export == {fresh}
    assert len(rows) == 1
    assert rows[0]["Website"] == "https://notcontactedexport.example"


def test_sales_action_export_skips_stale_reused_records_until_rechecked(tmp_path, temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="stalereusedexport.example")
    update_lead_fields(
        temp_db,
        lead_id,
        {"last_researched_at": (datetime.now(timezone.utc) - timedelta(hours=8)).replace(microsecond=0).isoformat()},
    )
    mark_domain_visited(
        temp_db,
        "https://stalereusedexport.example",
        run_id=run_id,
        lead_id=lead_id,
        last_status="needs_review",
        cooldown_type="complete_lead_cooldown",
        cooldown_until=(datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat(),
    )
    agent = ExportAgent(SecurityGuard(temp_db))
    agent.service = ExportService(tmp_path)

    with pytest.raises(ValueError, match="No leads matched"):
        agent.export_sales_action("csv", export_scope="current_run_only", selected_run_id=run_id)
    lead = get_lead(temp_db, lead_id)

    assert lead["export_count"] in {0, None}
    assert "stale" in (lead.get("export_quality_notes") or "").lower()


def test_rejected_archived_duplicate_and_bad_contact_rows_are_excluded(temp_db):
    run_id = make_run(temp_db)
    good = insert_lead(temp_db, run_id=run_id, domain="goodexport.example")
    rejected = insert_lead(temp_db, run_id=run_id, domain="rejectedexport.example")
    update_lead_status(temp_db, rejected, "rejected", review_notes="system rejected")
    archived = insert_lead(temp_db, run_id=run_id, domain="archivedexport.example")
    update_lead_fields(temp_db, archived, {"is_archived": True})
    duplicate = insert_lead(temp_db, run_id=run_id, domain="dupexport.example", is_duplicate_of=good)
    bad_contact = insert_lead(
        temp_db,
        run_id=run_id,
        domain="badcontactexport.example",
        email="enquiries@oaic.gov.au",
        phone="",
        contact_form_url="",
        company_linkedin_url=None,
    )

    selected = {record["lead"]["id"] for record in get_leads_for_export(temp_db, "current_run_only", selected_run_id=run_id)}
    assert good in selected
    assert rejected not in selected
    assert archived not in selected
    assert duplicate not in selected
    # get_leads_for_export is scope filtering; final export quality handles bad contact.
    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(get_full_lead_records(temp_db, lead_ids=[bad_contact])[0])
    assert ok is False
    assert "contact" in reason.lower() or "email" in reason.lower()
