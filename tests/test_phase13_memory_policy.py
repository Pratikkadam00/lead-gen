from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.database import (
    calculate_domain_cooldown_policy,
    get_connection,
    get_domain_memory,
    get_lead,
    init_db,
    insert_or_update_lead,
    mark_domain_visited,
    mark_lead_research_signal,
    refresh_lead_freshness,
    should_skip_domain,
    update_lead_fields,
)
from app.models.lead import LeadCreate, LeadStatus
from app.services.export_service import build_export_rows, build_plain_sales_rows
from app.services.run_visibility_service import freshness_label


def _conn(tmp_path):
    conn = get_connection(tmp_path / "phase13.db")
    init_db(conn)
    return conn


def _lead(**overrides):
    data = {
        "business_name": "Fresh Towers",
        "clean_company_name": "Fresh Towers",
        "category": "luxury real estate developer",
        "website": "https://freshtowers.example",
        "official_website": "https://freshtowers.example",
        "official_website_confidence_score": 90,
        "country": "United Arab Emirates",
        "city": "Dubai",
        "real_estate_relevance_score": 90,
        "company_name_confidence_score": 90,
        "validation_status": "verified",
        "location_match": True,
        "not_duplicate": True,
        "not_aggregator_only": True,
        "public_email": "sales@freshtowers.example",
        "email_confidence_score": 90,
        "email_contact_intent": "sales_contact",
        "best_contact_path": "sales@freshtowers.example",
        "best_contact_path_type": "email",
        "best_contact_path_quality": "strong",
        "export_quality_status": "candidate",
        "status": LeadStatus.NEEDS_REVIEW,
    }
    data.update(overrides)
    return LeadCreate(**data)


def test_cooldown_policy_no_contact_retries_in_30_days(tmp_path):
    conn = _conn(tmp_path)
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(
            website="https://nocontact.example",
            official_website="https://nocontact.example",
            public_email=None,
            best_contact_path=None,
            best_contact_path_type="none",
            best_contact_path_quality="none",
            has_contact_path=False,
            status=LeadStatus.REJECTED,
        ),
    )

    mark_domain_visited(conn, "https://nocontact.example", lead_id=lead_id, is_rejected_source=True, rejection_reason="No contact path found.")
    memory = get_domain_memory(conn, "https://nocontact.example")
    cooldown = datetime.fromisoformat(memory["cooldown_until"])

    assert memory["cooldown_type"] == "incomplete_data_retry_cooldown"
    assert 29 <= (cooldown - datetime.now(timezone.utc)).days <= 30
    assert "30 days" in memory["cooldown_reason"]


def test_cooldown_policy_exported_tier1_rechecks_in_60_days(tmp_path):
    conn = _conn(tmp_path)
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(lead_tier="Tier 1: Contact immediately", export_status="exported", updated_since_last_export=False),
    )

    mark_domain_visited(conn, "https://freshtowers.example", lead_id=lead_id, last_status="approved")
    memory = get_domain_memory(conn, "https://freshtowers.example")
    cooldown = datetime.fromisoformat(memory["cooldown_until"])

    assert memory["cooldown_type"] == "complete_lead_cooldown"
    assert 59 <= (cooldown - datetime.now(timezone.utc)).days <= 60
    assert "60 days" in memory["cooldown_reason"]


def test_wrong_location_has_no_automatic_recheck(tmp_path):
    conn = _conn(tmp_path)
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(
            website="https://wrongplace.example",
            official_website="https://wrongplace.example",
            location_match=False,
            status=LeadStatus.REJECTED,
            rejection_reason="Wrong location.",
        ),
    )

    mark_domain_visited(conn, "https://wrongplace.example", lead_id=lead_id, is_rejected_source=True, rejection_reason="Wrong location.")
    memory = get_domain_memory(conn, "https://wrongplace.example")
    skip, reason = should_skip_domain(conn, "https://wrongplace.example")

    assert memory["cooldown_until"] is None
    assert "no automatic recheck" in memory["cooldown_reason"].lower()
    assert skip is True
    assert "wrong location" in reason.lower()


def test_stale_lead_freshness_decays_and_allows_research(tmp_path):
    conn = _conn(tmp_path)
    old_date = (datetime.now(timezone.utc) - timedelta(days=100)).replace(microsecond=0).isoformat()
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(
            website="https://staletowers.example",
            official_website="https://staletowers.example",
            export_status="exported",
            updated_since_last_export=False,
        ),
    )
    update_lead_fields(conn, lead_id, {"last_researched_at": old_date})

    freshness = refresh_lead_freshness(conn, lead_id)
    skip, reason = should_skip_domain(conn, "https://staletowers.example")
    saved = get_lead(conn, lead_id)

    assert freshness["freshness_score"] <= 40
    assert "stale" in saved["stale_lead_label"].lower()
    assert skip is False
    assert "stale" in reason.lower() or "due" in reason.lower()
    assert freshness_label(saved) == "Stale, recheck"


def test_research_trigger_marks_exported_lead_updated_after_export(tmp_path):
    conn = _conn(tmp_path)
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(export_status="exported", updated_since_last_export=False),
    )

    changed = mark_lead_research_signal(
        conn,
        lead_id,
        ["register_interest_path", "new_project_launch"],
        source_url="https://freshtowers.example/register-interest",
        evidence_snippet="Register interest for new launch.",
    )
    saved = get_lead(conn, lead_id)

    assert changed is True
    assert saved["export_status"] == "updated_after_export"
    assert saved["updated_since_last_export"] in {1, True}
    assert saved["freshness_score"] == 100
    assert saved["stale_lead_label"] == "Fresh signal"


def test_freshness_fields_appear_in_internal_and_plain_review_notes(tmp_path):
    conn = _conn(tmp_path)
    lead_id, _ = insert_or_update_lead(
        conn,
        _lead(stale_lead_label="Stale: re-research recommended", freshness_score=40, re_research_reason="No fresh signal in 90+ days."),
    )
    lead = get_lead(conn, lead_id)
    internal_row = build_export_rows([{"lead": lead, "audit": {}, "score": {}, "pitch": {}}])[0]
    plain_row = build_plain_sales_rows([{"lead": lead, "audit": {}, "score": {}, "pitch": {}}], include_do_not_contact=True)[0]

    assert internal_row["Freshness Score"] == "40"
    assert internal_row["Stale Lead Label"] == "Stale: re-research recommended"
    assert "stale" in plain_row["What To Check Before Contacting"].lower()
