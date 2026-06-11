from __future__ import annotations

from app.core.database import get_lead, get_leads_for_export, get_reusable_existing_lead_for_domain, insert_or_update_lead, mark_domain_visited, update_lead_fields
from app.models.lead import LeadCreate, LeadStatus
from tests.backend_test_utils import insert_lead, lead_payload, make_run


def test_same_normalized_domain_merges_into_one_canonical_record(temp_db):
    run_id = make_run(temp_db)
    first = insert_lead(temp_db, run_id=run_id, name="Dedupe One", domain="dedupe.example")
    second_id, duplicate = insert_or_update_lead(
        temp_db,
        LeadCreate(**lead_payload(name="Dedupe One Updated", domain="www.dedupe.example", run_id=run_id, public_phone="+971 4 555 9900")),
    )

    assert duplicate is True
    assert second_id == first
    assert get_lead(temp_db, first)["public_phone"] == "+971 4 555 9900"


def test_duplicate_child_rows_are_not_exported(temp_db):
    run_id = make_run(temp_db)
    canonical = insert_lead(temp_db, run_id=run_id, name="Canonical Export", domain="canonicalexport.example")
    child = insert_lead(temp_db, run_id=run_id, name="Duplicate Child", domain="duplicatechild.example", is_duplicate_of=canonical)

    ids = {record["lead"]["id"] for record in get_leads_for_export(temp_db, export_scope="current_run_only", selected_run_id=run_id)}
    assert canonical in ids
    assert child not in ids


def test_system_rejected_record_upgrades_when_stronger_duplicate_fixes_issue(temp_db):
    run_id = make_run(temp_db)
    old = insert_lead(
        temp_db,
        run_id=run_id,
        name="Upgrade Canonical",
        domain="upgradecanonical.example",
        status=LeadStatus.REJECTED,
        email="",
        phone="",
        contact_form_url="",
        contact_method="none",
        contact_quality="weak",
        has_contact_path=False,
        rejection_type="system_rejected",
        rejection_reason="no_contact_path",
    )
    upgraded_id, duplicate = insert_or_update_lead(
        temp_db,
        LeadCreate(**lead_payload(name="Upgrade Canonical", domain="upgradecanonical.example", run_id=run_id, email="sales@upgradecanonical.example")),
    )
    upgraded = get_lead(temp_db, upgraded_id)

    assert duplicate is True
    assert upgraded_id == old
    assert upgraded["status"] == LeadStatus.NEEDS_REVIEW.value
    assert upgraded["rejection_reason"] in {None, ""}


def test_manual_archived_and_do_not_export_decisions_are_preserved(temp_db):
    run_id = make_run(temp_db)
    manual = insert_lead(temp_db, run_id=run_id, domain="manualpreserve.example", status=LeadStatus.REJECTED, rejection_type="manual_rejected")
    archived = insert_lead(temp_db, run_id=run_id, domain="archivedpreserve.example")
    update_lead_fields(temp_db, archived, {"is_archived": True})
    blocked = insert_lead(temp_db, run_id=run_id, domain="blockedpreserve.example", export_status="do_not_export")

    for lead_id in [manual, archived, blocked]:
        before = get_lead(temp_db, lead_id)
        insert_or_update_lead(temp_db, LeadCreate(**lead_payload(name=before["clean_company_name"], domain=before["normalized_domain"], run_id=run_id)))
        after = get_lead(temp_db, lead_id)
        assert after["id"] == lead_id
    assert get_lead(temp_db, manual)["status"] == LeadStatus.REJECTED.value
    assert get_lead(temp_db, archived)["is_archived"]
    assert get_lead(temp_db, blocked)["export_status"] == "do_not_export"


def test_reusable_known_record_is_returned_from_memory(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="knownmemory.example")
    mark_domain_visited(temp_db, "https://knownmemory.example", run_id=run_id, lead_id=lead_id, cooldown_type="complete_lead_cooldown")

    reused = get_reusable_existing_lead_for_domain(temp_db, "https://knownmemory.example")
    assert reused["result_status"] == "existing_record_reused"
    assert reused["canonical_lead_id"] == lead_id
