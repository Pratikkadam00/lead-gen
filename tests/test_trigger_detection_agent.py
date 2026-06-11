from __future__ import annotations

from app.agents.trigger_detection_agent import TriggerDetectionAgent
from app.core.database import get_lead, insert_or_update_lead
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate, LeadStatus
from app.agents.account_intelligence_agent import AccountIntelligenceAgent


def _agent(conn) -> TriggerDetectionAgent:
    return TriggerDetectionAgent(SecurityGuard(conn))


def _lead(conn, **overrides) -> int:
    lead = LeadCreate(
        business_name=overrides.pop("business_name", "Demo Development"),
        website=overrides.pop("website", "https://demo.example"),
        official_website=overrides.pop("official_website", "https://demo.example"),
        official_website_confidence_score=overrides.pop("official_website_confidence_score", 90),
        real_estate_relevance_score=overrides.pop("real_estate_relevance_score", 90),
        location_match=overrides.pop("location_match", True),
        category=overrides.pop("category", "real estate developer"),
        business_category=overrides.pop("business_category", "real estate developer"),
        country=overrides.pop("country", "United Arab Emirates"),
        city=overrides.pop("city", "Dubai"),
        best_contact_path=overrides.pop("best_contact_path", "https://demo.example/contact"),
        best_contact_path_type=overrides.pop("best_contact_path_type", "contact_form"),
        best_contact_path_quality=overrides.pop("best_contact_path_quality", "strong"),
        has_contact_path=overrides.pop("has_contact_path", True),
        validation_status=overrides.pop("validation_status", "verified"),
        status=overrides.pop("status", LeadStatus.NEEDS_REVIEW),
        source_url=overrides.pop("source_url", "https://demo.example"),
        **overrides,
    )
    lead_id, _duplicate = insert_or_update_lead(conn, lead)
    return lead_id


def test_new_content_false_when_no_launch_pages_added(temp_db):
    lead_id = _lead(temp_db)
    agent = _agent(temp_db)
    agent.save_pages_observed_snapshot(lead_id, ["https://demo.example/projects"])

    result = agent.detect_new_content(lead_id, ["https://demo.example/projects", "https://demo.example/about"])

    assert result is False


def test_new_content_true_when_new_project_page_appears(temp_db):
    lead_id = _lead(temp_db)
    agent = _agent(temp_db)
    agent.save_pages_observed_snapshot(lead_id, ["https://demo.example/projects"])

    result = agent.detect_new_content(lead_id, ["https://demo.example/projects", "https://demo.example/new-project/marina"])

    assert result is True


def test_new_content_false_when_launch_page_already_seen(temp_db):
    lead_id = _lead(temp_db)
    agent = _agent(temp_db)
    agent.save_pages_observed_snapshot(lead_id, ["https://demo.example/new-project/marina"])

    result = agent.detect_new_content(lead_id, ["https://demo.example/new-project/marina"])

    assert result is False


def test_new_content_false_on_first_visit(temp_db):
    lead_id = _lead(temp_db)
    agent = _agent(temp_db)

    result = agent.detect_new_content(lead_id, ["https://demo.example/new-project/marina"])

    assert result is False


def test_account_intelligence_marks_reactivated_hot_when_new_launch_page_found(temp_db):
    lead_id = _lead(temp_db)
    agent = _agent(temp_db)
    agent.save_pages_observed_snapshot(lead_id, ["https://demo.example/projects"])

    result = AccountIntelligenceAgent(SecurityGuard(temp_db)).generate_for_lead(
        lead_id,
        html='<a href="/register-interest/new-project-marina">Register interest</a>',
    )
    lead = get_lead(temp_db, lead_id)
    trigger_types = {trigger["trigger_type"] for trigger in result["triggers"]}

    assert lead["reactivated_hot"] in {True, 1}
    assert "new_project_content_detected" in trigger_types
