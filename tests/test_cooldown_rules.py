from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.database import (
    get_domain_memory,
    get_reusable_existing_lead_for_domain,
    mark_domain_visited,
    should_run_low_effort_freshness_check,
    should_skip_domain,
    update_lead_fields,
)
from app.services.lead_yield_report_service import generate_lead_yield_report
from app.services.memory_service import clear_memory_cooldown
from tests.backend_test_utils import insert_lead, make_run


def test_recent_complete_record_is_reused_not_blank_skipped(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="cooldownreuse.example")
    mark_domain_visited(temp_db, "https://cooldownreuse.example", run_id=run_id, lead_id=lead_id, cooldown_type="complete_lead_cooldown")

    skip, _reason = should_skip_domain(temp_db, "https://cooldownreuse.example", run_id=run_id)
    reused = get_reusable_existing_lead_for_domain(temp_db, "https://cooldownreuse.example")
    assert skip is True
    assert reused["clean_company_name"]


def test_stale_complete_record_is_researched_instead_of_reused(temp_db):
    previous_run_id = make_run(temp_db)
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=previous_run_id, domain="stalecontactreuse.example")
    update_lead_fields(
        temp_db,
        lead_id,
        {"last_researched_at": (datetime.now(timezone.utc) - timedelta(hours=8)).replace(microsecond=0).isoformat()},
    )
    mark_domain_visited(
        temp_db,
        "https://stalecontactreuse.example",
        run_id=previous_run_id,
        lead_id=lead_id,
        cooldown_type="complete_lead_cooldown",
        cooldown_until=(datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat(),
    )

    skip, reason = should_skip_domain(temp_db, "https://stalecontactreuse.example", run_id=run_id)
    reused = get_reusable_existing_lead_for_domain(temp_db, "https://stalecontactreuse.example")

    assert skip is False
    assert "recheck" in reason.lower()
    assert reused is None


def test_cross_domain_contact_complete_record_is_researched_instead_of_reused(temp_db):
    previous_run_id = make_run(temp_db)
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=previous_run_id, domain="dirtycontactreuse.example")
    temp_db.execute(
        """
        UPDATE leads
        SET best_contact_path_type = 'email',
            best_contact_path = ?,
            contact_path_type = 'email',
            contact_path = ?,
            public_email = ?,
            email_verification_status = 'unverifiable',
            last_researched_at = ?
        WHERE id = ?
        """,
        (
            "info@other-brand.example",
            "info@other-brand.example",
            "info@other-brand.example",
            datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            lead_id,
        ),
    )
    temp_db.commit()
    mark_domain_visited(
        temp_db,
        "https://dirtycontactreuse.example",
        run_id=previous_run_id,
        lead_id=lead_id,
        cooldown_type="complete_lead_cooldown",
        cooldown_until=(datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat(),
    )

    skip, reason = should_skip_domain(temp_db, "https://dirtycontactreuse.example", run_id=run_id)
    reused = get_reusable_existing_lead_for_domain(temp_db, "https://dirtycontactreuse.example")

    assert skip is False
    assert "email domain" in reason.lower()
    assert reused is None


def test_recoverable_and_permanent_rejection_cooldowns(temp_db):
    mark_domain_visited(temp_db, "https://recoverable.example", is_rejected_source=True, rejection_reason="no_contact_path")
    mark_domain_visited(temp_db, "https://permanent.example", is_rejected_source=True, rejection_reason="wrong_country")

    recoverable = get_domain_memory(temp_db, "https://recoverable.example")
    permanent = get_domain_memory(temp_db, "https://permanent.example")
    assert recoverable["cooldown_until"]
    assert permanent["cooldown_until"] is None
    assert permanent["cooldown_type"] == "permanent_skip"
    assert should_skip_domain(temp_db, "https://permanent.example")[0] is True


def test_clearing_cooldown_preserves_saved_record(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="clearcooldown.example")
    mark_domain_visited(temp_db, "https://clearcooldown.example", run_id=run_id, lead_id=lead_id, cooldown_type="complete_lead_cooldown")

    clear_memory_cooldown(temp_db, "domain", "clearcooldown.example")
    memory = get_domain_memory(temp_db, "https://clearcooldown.example")
    reused = get_reusable_existing_lead_for_domain(temp_db, "https://clearcooldown.example")
    assert memory["cooldown_until"] is None
    assert reused["canonical_lead_id"] == lead_id


def test_tier_one_exported_uses_low_effort_freshness_check_after_cooldown(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="tierfreshness.example", export_status="exported", updated_since_last_export=False)
    expired = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    mark_domain_visited(
        temp_db,
        "https://tierfreshness.example",
        run_id=run_id,
        lead_id=lead_id,
        rejection_reason="tier_1_exported",
        cooldown_until=expired,
        cooldown_type="complete_lead_cooldown",
    )
    assert should_run_low_effort_freshness_check(temp_db, "https://tierfreshness.example") is True


def test_yield_summary_includes_rejection_breakdown(temp_db):
    run_id = make_run(temp_db)
    mark_domain_visited(temp_db, "https://breakdown1.example", run_id=run_id, is_rejected_source=True, rejection_reason="aggregator")
    mark_domain_visited(temp_db, "https://breakdown2.example", run_id=run_id, is_rejected_source=True, rejection_reason="no_contact_path")

    report = generate_lead_yield_report(temp_db, run_id)
    assert report["rejection_breakdown"]["aggregator"] == 1
    assert report["rejection_breakdown"]["no_contact_path"] == 1
