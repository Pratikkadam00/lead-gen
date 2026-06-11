from __future__ import annotations

from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.core.database import get_connection, get_lead, init_db, insert_or_update_lead
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate, LeadStatus
from app.services.account_intelligence_service import AccountIntelligenceService


def _lead(**overrides):
    data = {
        "business_name": "Aurum Heights",
        "clean_company_name": "Aurum Heights",
        "company_name_confidence_score": 90,
        "category": "luxury real estate developer",
        "business_category": "luxury real estate developer",
        "target_type": "luxury real estate developer",
        "website": "https://aurumheights.example",
        "official_website": "https://aurumheights.example",
        "official_website_confidence_score": 88,
        "country": "United Arab Emirates",
        "city": "Dubai",
        "location_match": True,
        "real_estate_relevance_score": 88,
        "validation_status": "verified",
        "not_duplicate": True,
        "not_aggregator_only": True,
        "best_contact_path_quality": "strong",
        "best_contact_path": "https://aurumheights.example/register-interest",
        "best_contact_path_type": "inquiry_form",
        "inquiry_form_url": "https://aurumheights.example/register-interest",
        "lead_capture_gap": "No visible appointment booking after project inquiry.",
        "pitch_angle": "Improve speed-to-lead and project inquiry routing.",
        "status": LeadStatus.NEEDS_REVIEW,
    }
    data.update(overrides)
    return data


def test_new_launch_register_interest_and_payment_plan_triggers_detected():
    service = AccountIntelligenceService()
    html = """
    <h1>New launch residences coming soon</h1>
    <a href="/register-interest">Register your interest</a>
    <p>EOI now open with flexible payment plan for off-plan buyers.</p>
    """

    triggers = service.detect_triggers(_lead(), audit={"has_projects": True}, html=html)
    trigger_types = {trigger.trigger_type for trigger in triggers}

    assert "new_project_launch" in trigger_types
    assert "register_interest_path" in trigger_types
    assert "expression_of_interest" in trigger_types
    assert "payment_plan_offer" in trigger_types
    assert "coming_soon_launch" in trigger_types


def test_crm_form_tooling_changes_objection_context_and_offer():
    service = AccountIntelligenceService()
    lead = _lead(
        best_contact_path="https://forms.hsforms.com/project-lead",
        best_contact_path_type="crm_form",
        best_contact_path_quality="medium",
        crm_form_url="https://forms.hsforms.com/project-lead",
    )
    html = '<script src="https://js.hsforms.net/forms/embed/v2.js"></script><form action="https://forms.hsforms.com/project-lead"></form>'

    result = service.generate(lead, audit={"has_contact_form": True, "has_projects": True}, html=html)

    assert "hubspot" in result.observed_tooling
    assert "CRM" in result.strategy.likely_objection
    assert "existing CRM" in result.strategy.objection_response or "CRM" in result.strategy.objection_response
    assert result.objection_context
    assert any(trigger.trigger_type == "crm_form_tooling" for trigger in result.triggers)


def test_reachability_pre_score_ranks_sales_and_whatsapp_above_pr_email():
    service = AccountIntelligenceService()
    pr_score, pr_summary = service.reachability_pre_score(
        _lead(
            public_email="press@aurumheights.example",
            email_contact_intent="media_pr_contact",
            email_confidence_score=90,
            best_contact_path="press@aurumheights.example",
            best_contact_path_type="email",
        )
    )
    sales_score, _ = service.reachability_pre_score(
        _lead(
            public_email="sales@aurumheights.example",
            email_contact_intent="sales_contact",
            email_confidence_score=90,
            best_contact_path="sales@aurumheights.example",
            best_contact_path_type="email",
        )
    )
    whatsapp_score, _ = service.reachability_pre_score(
        _lead(
            whatsapp_url="https://wa.me/971555555555",
            best_contact_path="https://wa.me/971555555555",
            best_contact_path_type="whatsapp",
        )
    )

    assert pr_score < sales_score
    assert pr_score < whatsapp_score
    assert "Media/PR" in pr_summary


def test_account_intelligence_agent_saves_reachability_and_tooling(tmp_path):
    conn = get_connection(tmp_path / "phase12.db")
    init_db(conn)
    guard = SecurityGuard(conn=conn)
    lead_id, _ = insert_or_update_lead(conn, LeadCreate(**_lead()))

    AccountIntelligenceAgent(guard).generate_for_lead(
        lead_id,
        html='<script src="https://js.hsforms.net/forms/embed/v2.js"></script><a href="/register-interest">Register interest</a>',
    )
    saved = get_lead(conn, lead_id)

    assert int(saved["reachability_pre_score"] or 0) > 0
    assert saved["reachability_summary"]
    assert "hubspot" in saved["observed_tooling"]
    assert saved["objection_context"]
