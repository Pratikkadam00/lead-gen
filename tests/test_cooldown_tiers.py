from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.database import (
    create_research_run,
    get_domain_memory,
    insert_or_update_lead,
    mark_domain_visited,
    should_run_low_effort_freshness_check,
    should_skip_domain,
)
from app.models.lead import LeadCreate, LeadStatus
from app.services.lead_yield_report_service import generate_lead_yield_report


def _iso(days_from_now: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days_from_now)).replace(microsecond=0).isoformat()


def _lead(**overrides) -> LeadCreate:
    data = {
        "business_name": "Cooldown Towers",
        "clean_company_name": "Cooldown Towers",
        "category": "luxury real estate developer",
        "website": "https://cooldown.example",
        "official_website": "https://cooldown.example",
        "official_website_confidence_score": 90,
        "country": "United Arab Emirates",
        "city": "Dubai",
        "real_estate_relevance_score": 90,
        "company_name_confidence_score": 90,
        "validation_status": "verified",
        "location_match": True,
        "not_duplicate": True,
        "not_aggregator_only": True,
        "public_email": "sales@cooldown.example",
        "email_confidence_score": 90,
        "email_contact_intent": "sales_contact",
        "best_contact_path": "sales@cooldown.example",
        "best_contact_path_type": "email",
        "best_contact_path_quality": "strong",
        "export_quality_status": "candidate",
        "status": LeadStatus.NEEDS_REVIEW,
    }
    data.update(overrides)
    return LeadCreate(**data)


def test_wrong_country_is_never_requeued_regardless_of_time(temp_db):
    run_id = create_research_run(temp_db, "Cooldown test", country="United Arab Emirates", city="Dubai")
    mark_domain_visited(
        temp_db,
        "https://wrongcountry.example",
        run_id=run_id,
        last_status="rejected",
        is_rejected_source=True,
        rejection_reason="wrong_country",
    )
    temp_db.execute(
        "UPDATE visited_domains SET cooldown_until = ? WHERE normalized_domain = ?",
        (_iso(-200), "wrongcountry.example"),
    )
    temp_db.commit()

    skip, reason = should_skip_domain(temp_db, "https://wrongcountry.example")

    assert skip is True
    assert "permanently skipped" in reason


def test_no_contact_path_requeues_after_14_day_cooldown(temp_db):
    mark_domain_visited(
        temp_db,
        "https://nocontact-tier.example",
        last_status="rejected",
        is_rejected_source=True,
        rejection_reason="no_contact_path",
    )
    temp_db.execute(
        "UPDATE visited_domains SET last_visited_at = ?, cooldown_until = ? WHERE normalized_domain = ?",
        (_iso(-15), _iso(-1), "nocontact-tier.example"),
    )
    temp_db.commit()

    skip, reason = should_skip_domain(temp_db, "https://nocontact-tier.example")

    assert skip is False
    assert "cooldown expired" in reason


def test_no_contact_path_stays_skipped_inside_14_day_cooldown(temp_db):
    mark_domain_visited(
        temp_db,
        "https://nocontact-wait.example",
        last_status="rejected",
        is_rejected_source=True,
        rejection_reason="no_contact_path",
    )
    temp_db.execute(
        "UPDATE visited_domains SET last_visited_at = ?, cooldown_until = ? WHERE normalized_domain = ?",
        (_iso(-10), _iso(4), "nocontact-wait.example"),
    )
    temp_db.commit()

    skip, reason = should_skip_domain(temp_db, "https://nocontact-wait.example")

    assert skip is True
    assert "no_contact_path cooldown" in reason


def test_aggregator_is_permanently_skipped(temp_db):
    mark_domain_visited(
        temp_db,
        "https://aggregator.example",
        last_status="rejected",
        is_rejected_source=True,
        rejection_reason="aggregator",
    )

    skip, reason = should_skip_domain(temp_db, "https://aggregator.example")
    memory = get_domain_memory(temp_db, "https://aggregator.example")

    assert skip is True
    assert memory["cooldown_type"] == "permanent_skip"
    assert memory["cooldown_until"] is None
    assert "aggregator" in reason


def test_tier_1_exported_requeues_as_low_effort_only_after_60_days(temp_db):
    lead_id, _ = insert_or_update_lead(
        temp_db,
        _lead(lead_tier="Tier 1: Contact immediately", export_status="exported", updated_since_last_export=False),
    )
    mark_domain_visited(
        temp_db,
        "https://cooldown.example",
        lead_id=lead_id,
        last_status="approved",
        rejection_reason="tier_1_exported",
    )
    temp_db.execute(
        "UPDATE visited_domains SET cooldown_until = ? WHERE normalized_domain = ?",
        (_iso(-1), "cooldown.example"),
    )
    temp_db.commit()

    skip, reason = should_skip_domain(temp_db, "https://cooldown.example")

    assert skip is False
    assert "low-effort freshness check only" in reason
    assert should_run_low_effort_freshness_check(temp_db, "https://cooldown.example") is True


def test_rejection_breakdown_in_yield_report_counts_reasons(temp_db):
    run_id = create_research_run(temp_db, "Cooldown breakdown", country="United Arab Emirates", city="Dubai")
    mark_domain_visited(temp_db, "https://agg.example", run_id=run_id, last_status="rejected", is_rejected_source=True, rejection_reason="aggregator")
    mark_domain_visited(temp_db, "https://weak.example", run_id=run_id, last_status="rejected", is_rejected_source=True, rejection_reason="weak_confidence")
    mark_domain_visited(temp_db, "https://weak2.example", run_id=run_id, last_status="rejected", is_rejected_source=True, rejection_reason="weak_confidence")

    report = generate_lead_yield_report(temp_db, run_id)

    assert report["rejection_breakdown"]["aggregator"] == 1
    assert report["rejection_breakdown"]["weak_confidence"] == 2
