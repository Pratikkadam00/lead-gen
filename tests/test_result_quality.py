from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.agents.official_website_verification_agent import OfficialWebsiteVerificationAgent
from app.agents.export_agent import ExportAgent
from app.core.security_guard import SecurityGuard
from app.models.global_research import CandidateURL, ResearchTarget
from app.models.lead import LeadStatus
from app.services.export_service import build_plain_sales_rows, build_sales_action_rows, contact_trust_level
from app.services.website_audit_service import FetchResult, WebsiteAuditService
from app.services.lead_validation_service import (
    classify_business_entity_type,
    classify_target_match_status,
    clean_company_name,
    extract_company_name,
    institutional_rejection_reason,
    is_generic_company_name,
    choose_best_business_email,
    normalize_whatsapp_url,
)
from tests.backend_test_utils import insert_lead, make_run


def _records(conn, lead_id):
    from app.core.database import get_full_lead_records

    return get_full_lead_records(conn, lead_ids=[lead_id])


def test_valid_business_with_website_and_contact_route_becomes_reviewable(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="qualityready.example")
    record = _records(temp_db, lead_id)[0]

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(
        record,
        run_context={"country": "United Arab Emirates", "city": "Dubai"},
    )
    assert ok is True
    assert "passed" in reason.lower()


def test_no_contact_route_does_not_become_ready(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="nocontactquality.example",
        email="",
        phone="",
        contact_form_url="",
        contact_method="none",
        contact_quality="weak",
        has_contact_path=False,
        company_linkedin_url=None,
    )
    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(_records(temp_db, lead_id)[0])
    assert ok is False
    assert "contact" in reason.lower()


def test_wrong_market_and_article_style_records_are_not_ready(temp_db):
    run_id = make_run(temp_db)
    wrong_market_id = insert_lead(temp_db, run_id=run_id, domain="adelaidequality.example", country="Australia", city="Adelaide")
    article_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="articlequality.example",
    )
    from app.core.database import update_lead_fields, update_lead_status

    update_lead_status(temp_db, article_id, LeadStatus.REJECTED.value, review_notes="article_or_blog")
    update_lead_fields(
        temp_db,
        article_id,
        {"rejection_type": "system_rejected", "rejection_reason": "article_or_blog"},
    )
    agent = ExportAgent(SecurityGuard(temp_db))

    wrong_ok, wrong_reason = agent._passes_final_export_quality_check(
        _records(temp_db, wrong_market_id)[0],
        run_context={"country": "United Arab Emirates", "city": "Dubai"},
    )
    article_ok, article_reason = agent._passes_final_export_quality_check(_records(temp_db, article_id)[0])
    assert wrong_ok is False
    assert "market" in wrong_reason.lower()
    assert article_ok is False
    assert "rejected" in article_reason.lower() or "rejection" in article_reason.lower()


def test_institutional_domain_is_rejected_at_verification_stage(temp_db):
    agent = OfficialWebsiteVerificationAgent(SecurityGuard(temp_db))
    candidate = CandidateURL(
        title="City of Calgary - Planning and development",
        url="https://www.calgary.ca",
        snippet="Official municipal government planning and development permits.",
    )
    target = ResearchTarget(
        country="Canada",
        city="Calgary",
        niche="real estate",
        target_type="developer / premium brokerage",
    )
    html = "<html><title>City of Calgary</title><body>City of Calgary municipal government planning development permits</body></html>"

    result = agent.verify(candidate, target, html=html)

    assert result.rejected is True
    assert "government" in (result.rejection_reason or "").lower() or "municipal" in (result.rejection_reason or "").lower()
    assert result.business_entity_type == "Unknown / needs review"
    assert result.target_match_status == "Needs review"


def test_real_estate_board_is_rejected_as_industry_association_at_verification(temp_db):
    agent = OfficialWebsiteVerificationAgent(SecurityGuard(temp_db))
    candidate = CandidateURL(
        title="CREB - Calgary Real Estate Board",
        url="https://www.creb.com",
        snippet="Calgary Real Estate Board member association and MLS body.",
    )
    target = ResearchTarget(
        country="Canada",
        city="Calgary",
        niche="real estate",
        target_type="developer / premium brokerage",
    )

    result = agent.verify(candidate, target, html="<html><body>CREB Calgary Real Estate Board association of REALTORS MLS board.</body></html>")

    assert result.rejected is True
    assert "industry_association" in (result.rejection_reason or "")
    assert result.business_entity_type == "Unknown / needs review"


def test_markdown_url_company_name_is_not_exportable_identity():
    raw = "//[www.calgary.ca](https://www.calgary.ca)"

    assert is_generic_company_name(raw) is True
    cleaned = clean_company_name(raw, "https://www.calgary.ca")
    assert "[" not in cleaned
    assert "]" not in cleaned
    assert "http" not in cleaned.lower()
    assert "www" not in cleaned.lower()


def test_business_entity_requires_developer_evidence():
    entity = classify_business_entity_type(
        url="https://www.calgary.ca",
        title="City of Calgary planning permits",
        html="<html><body>Property tax city services planning permits building applications.</body></html>",
        business_category="real estate",
        target_type="developer / premium brokerage",
        company_name="Calgary",
    )

    assert entity == "Unknown / needs review"
    assert classify_target_match_status(entity, "developer / premium brokerage") == "Needs review"
    assert institutional_rejection_reason("https://www.calgary.ca", "City of Calgary") != ""


def test_off_plan_listing_site_is_not_classified_as_developer():
    entity = classify_business_entity_type(
        url="https://buyoffplanproperty.com",
        title="Buy Off Plan Property in Dubai | New Projects from Top Developers",
        html="""
        <html><body>
        <h1>Off plan properties for sale in Dubai</h1>
        <p>Browse apartments, villas, and properties from top developers including Emaar, Damac, and Sobha.</p>
        <a href="/properties">Search properties</a>
        </body></html>
        """,
        business_category="real estate",
        target_type="developer / premium brokerage",
        company_name="Buy Off Plan Property",
    )

    assert entity == "Real estate company - needs review"
    assert classify_target_match_status(entity, "developer / premium brokerage") == "Needs review"


def test_brokerage_or_consultancy_terms_do_not_become_developer_from_off_plan_terms():
    brokerage = classify_business_entity_type(
        url="https://topluxuryproperty.example",
        title="Top Luxury Property Dubai",
        html="""
        <html><body>
        <h1>Luxury properties and off-plan homes in Dubai</h1>
        <p>Our real estate brokerage helps buyers compare listings from multiple developers.</p>
        <p>Speak to our property consultants about apartments and villas for sale.</p>
        </body></html>
        """,
        business_category="real estate",
        target_type="developer",
        company_name="Top Luxury Property",
    )

    assert brokerage in {"Premium brokerage", "Property consultant"}
    assert classify_target_match_status(brokerage, "developer") == "Good adjacent fit"


def test_real_developer_requires_builder_or_owned_project_evidence():
    entity = classify_business_entity_type(
        url="https://aurumheights.example",
        title="Aurum Heights Developments",
        html="""
        <html><body>
        <h1>Aurum Heights Developments</h1>
        <p>We are a real estate developer in Dubai.</p>
        <p>Our projects include branded residences, master communities, construction progress updates, and handover schedules.</p>
        <a href="/our-projects">Our projects</a>
        </body></html>
        """,
        business_category="real estate developer",
        target_type="developer",
        company_name="Aurum Heights Developments",
    )

    assert entity == "Real estate developer"
    assert classify_target_match_status(entity, "developer") == "Exact fit"


def test_estate_agency_with_lettings_is_not_classified_as_developer():
    entity = classify_business_entity_type(
        url="https://www.benhams.example",
        title="Benham and Reeves Estate Agents | Property Sales and Lettings",
        html="""
        <html><body>
        <h1>London estate agents</h1>
        <p>We provide property sales, lettings, property management, and investment services across London.</p>
        <p>Browse new homes and properties from leading developers.</p>
        </body></html>
        """,
        business_category="real estate",
        target_type="developer / premium brokerage",
        company_name="Benham and Reeves",
    )

    assert entity == "Estate agency"
    assert classify_target_match_status(entity, "developer / premium brokerage") == "Good adjacent fit"


def test_developer_claim_without_owned_project_evidence_is_not_enough():
    entity = classify_business_entity_type(
        url="https://claimsonly.example",
        title="Leading Real Estate Developer",
        html="""
        <html><body>
        <h1>Leading real estate developer in Dubai</h1>
        <p>Search properties, buy off plan homes, and compare options from top developers.</p>
        </body></html>
        """,
        business_category="real estate developer",
        target_type="developer",
        company_name="Claims Only",
    )

    assert entity != "Real estate developer"
    assert classify_target_match_status(entity, "developer") != "Exact fit"


def test_listing_inventory_with_handover_language_is_not_developer_without_owner_evidence():
    entity = classify_business_entity_type(
        url="https://mhrealestate.example",
        title="Leading Real Estate Company in Dubai",
        html="""
        <html><body>
        <h1>Dubai real estate company</h1>
        <p>Browse premium projects, apartments, villas, handover dates, completion schedules, and listings.</p>
        <p>Our agents help buyers compare properties from multiple developers.</p>
        </body></html>
        """,
        business_category="real estate",
        target_type="developer / premium brokerage",
        company_name="MH Real Estate",
    )

    assert entity != "Real estate developer"
    assert classify_target_match_status(entity, "developer / premium brokerage") != "Exact fit"


def test_institutional_existing_record_blocked_by_export_safety(temp_db):
    run_id = make_run(temp_db, country="Canada", city="Calgary")
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="calgary.ca",
        name="Calgary",
        country="Canada",
        city="Calgary",
        contact_method="contact_form",
        contact_form_url="https://www.calgary.ca/contact",
        public_email="",
        phone="",
        raw_company_title="City of Calgary - Planning and development",
        business_category="real estate developer",
        business_entity_type="Real estate developer",
        target_match_status="Exact fit",
    )

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(
        _records(temp_db, lead_id)[0],
        run_context={"country": "Canada", "city": "Calgary"},
    )

    assert ok is False
    assert "government" in reason.lower() or "municipal" in reason.lower() or "institution" in reason.lower()


def test_generic_name_invalid_phone_and_unrelated_email_are_downgraded(temp_db):
    assert is_generic_company_name("Lead") is True
    assert clean_company_name("Lead", "https://leaddevelopment.ae") == "Lead Development"
    assert is_generic_company_name("Top New York Real Estate Agents") is True
    assert clean_company_name("Top New York Real Estate Agents", "https://nobleblackandpartners.com") == "Noble Black & Partners"
    assert is_generic_company_name("Leading Real Estate Agency") is True
    assert clean_company_name("Leading Real Estate Agency", "https://aeontrisl.com") == "Aeon Trisl"

    gov_email_lead = {
        "official_website": "https://belleproperty.example",
        "public_email": "enquiries@oaic.gov.au",
        "email_source_url": "https://belleproperty.example/contact",
        "best_contact_path_type": "email",
        "best_contact_path": "enquiries@oaic.gov.au",
    }
    assert contact_trust_level(gov_email_lead) == "untrusted"


def test_brand_name_extraction_prefers_logo_footer_about_and_og_over_seo_title():
    logo_result = extract_company_name(
        "https://nobleblackandpartners.com",
        """
        <html><head>
        <meta property="og:site_name" content="Top New York Real Estate Agents">
        <title>Top New York Real Estate Agents</title>
        </head><body><img src="/assets/logo.svg" alt="Noble Black & Partners Logo"></body></html>
        """,
        fallback_title="Top New York Real Estate Agents",
        target_terms=["New York", "real estate"],
    )
    footer_result = extract_company_name(
        "https://leaddevelopment.ae",
        """
        <html><head><title>Buy Property In UAE</title></head>
        <body><footer>© 2026 LEAD Development. All Rights Reserved.</footer></body></html>
        """,
        fallback_title="Buy Property In UAE",
        target_terms=["United Arab Emirates", "Dubai", "property"],
    )
    about_result = extract_company_name(
        "https://omniyat.com",
        """
        <html><head><title>Off Plan Property in Dubai</title></head>
        <body><h2>About OMNIYAT</h2></body></html>
        """,
        fallback_title="Off Plan Property in Dubai",
        target_terms=["Dubai", "off plan"],
    )
    og_result = extract_company_name(
        "https://select-group.ae",
        """
        <html><head>
        <meta property="og:site_name" content="Select Group">
        <title>Property in UAE</title>
        </head><body></body></html>
        """,
        fallback_title="Property in UAE",
        target_terms=["UAE", "property"],
    )

    assert logo_result.name == "Noble Black & Partners"
    assert logo_result.reason == "logo alt text"
    assert footer_result.name == "LEAD Development"
    assert footer_result.reason == "footer copyright line"
    assert about_result.name == "OMNIYAT"
    assert about_result.reason == "about heading"
    assert og_result.name == "Select Group"
    assert og_result.reason == "Open Graph site name"


def test_keyword_phrase_company_name_is_low_confidence_and_flagged():
    for raw in ["Buy Property In UAE", "Off Plan Property in Dubai", "Property in UAE", "Offplan Dubai"]:
        assert is_generic_company_name(raw, ["Dubai", "UAE"]) is True

    result = extract_company_name(
        "https://buyoffplanproperty.com",
        "<html><head><title>Buy Property In UAE</title></head><body><h1>Offplan Dubai</h1></body></html>",
        fallback_title="Buy Property In UAE",
        target_terms=["Dubai", "UAE"],
    )

    assert result.confidence < 60
    assert result.needs_manual_review is True
    assert "verify company name before outreach" in result.reason


def test_sales_action_uses_title_brand_when_saved_name_is_logo_artifact_or_project_name():
    base_lead = {
        "country": "United Arab Emirates",
        "city": "Dubai",
        "business_category": "real estate",
        "target_type": "developer / premium brokerage",
        "business_entity_type": "Real estate developer",
        "target_match_status": "Exact fit",
        "validation_status": "verified",
        "official_website_confidence_score": 95,
        "real_estate_relevance_score": 90,
        "company_name_confidence_score": 92,
        "best_contact_path_type": "email",
        "best_contact_path_quality": "strong",
        "has_contact_path": True,
        "location_match": True,
        "not_duplicate": True,
        "status": "needs_review",
        "lead_tier": "Tier 1: Contact immediately",
        "effort_level_reached": 5,
        "processing_completion_status": "complete",
        "lead_capture_gap": "No visible appointment booking flow was found in the audit.",
        "pitch_angle": "Add appointment booking for serious buyer inquiries.",
    }
    rows = build_sales_action_rows(
        [
            {
                "lead": {
                    **base_lead,
                    "clean_company_name": "dolsevitalogo",
                    "company_name": "dolsevitalogo",
                    "raw_company_title": "Leading Luxury Real Estate Developer in Dubai - Vincitore Realty",
                    "website": "https://vincitorerealty.com",
                    "official_website": "https://vincitorerealty.com",
                    "best_contact_path": "enquiry@vincitorerealty.com",
                    "public_email": "enquiry@vincitorerealty.com",
                    "email_verification_status": "unverifiable",
                }
            },
            {
                "lead": {
                    **base_lead,
                    "clean_company_name": "Radisson Blu",
                    "company_name": "Radisson Blu",
                    "raw_company_title": "BNW Developments: Luxury Real Estate Developer in Dubai",
                    "website": "https://bnw.ae",
                    "official_website": "https://bnw.ae",
                    "best_contact_path": "info@bnw.ae",
                    "public_email": "info@bnw.ae",
                    "email_verification_status": "unverifiable",
                }
            },
            {
                "lead": {
                    **base_lead,
                    "clean_company_name": "Nabni_Logo_Footer-img",
                    "company_name": "Nabni_Logo_Footer-img",
                    "raw_company_title": "Best Off Plan Developments in Dubai | Payment Plan Properties Dubai",
                    "website": "https://nabnidevelopments.com",
                    "official_website": "https://nabnidevelopments.com",
                    "best_contact_path": "https://wa.me/971525060271",
                    "best_contact_path_type": "whatsapp",
                    "whatsapp_url": "https://wa.me/971525060271",
                    "public_email": "",
                    "email_verification_status": "not_checked",
                }
            },
        ]
    )

    assert rows[0]["Company"] == "Vincitore Realty"
    assert rows[1]["Company"] == "BNW Developments"
    assert rows[1]["Business Entity Type"] == "Real estate developer"
    assert rows[2]["Company"] == "Nabni Developments"


def test_clear_developer_title_upgrades_needs_review_entity_for_sales_action(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="h-h.ae",
        name="H&H Development LLC",
        email="sales@h-h.ae",
        business_entity_type="Real estate company - needs review",
        target_match_status="Needs review",
        raw_company_title="Luxury Real Estate Developer in Dubai, UAE | H&H Development",
        lead_capture_gap="Project or property pages are visible, but no appointment booking path is clear.",
        pitch_angle="Add a clear appointment-booking path for serious property inquiries.",
    )
    record = _records(temp_db, lead_id)[0]

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(
        record,
        run_context={"country": "United Arab Emirates", "city": "Dubai"},
    )
    rows = build_sales_action_rows([record])

    assert classify_business_entity_type(
        url="https://www.h-h.ae",
        title="Luxury Real Estate Developer in Dubai, UAE | H&H Development",
        company_name="H&H Development LLC",
    ) == "Real estate developer"
    assert ok is True, reason
    assert rows[0]["Business Entity Type"] == "Real estate developer"
    assert rows[0]["Target Match"] == "Exact fit"


def test_company_name_must_match_domain_or_title_for_final_sales_export(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="offplan-dubai.com",
        name="Emaar Properties",
        contact_method="contact_form",
        contact_form_url="https://www.offplan-dubai.com/contact-us/",
        raw_company_title="Find Top Off-Plan Projects, Apartments & Villas for Sale in Dubai",
        website="https://www.offplan-dubai.com",
        official_website="https://www.offplan-dubai.com",
        business_entity_type="Premium brokerage",
        target_match_status="Exact fit",
        lead_capture_gap="No visible appointment booking was found on the inquiry path.",
        pitch_angle="Add appointment booking for serious buyer inquiries.",
    )
    record = _records(temp_db, lead_id)[0]

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(
        record,
        run_context={"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai"},
    )

    assert ok is False
    assert "company identity" in reason.lower()


def test_generic_old_company_name_stays_review_only_even_with_old_high_confidence():
    record = {
        "lead": {
            "clean_company_name": "Uae Offplan",
            "company_name": "Uae Offplan",
            "business_name": "Uae Offplan",
            "official_website": "https://uae-offplan.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.me/971524474422",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.me/971524474422",
            "validation_status": "verified",
            "status": "needs_review",
            "lead_capture_gap": "No visible appointment booking.",
            "company_name_confidence_score": 95,
        },
        "pitch": {},
    }

    row = build_plain_sales_rows([record], include_do_not_contact=True)[0]

    assert row["Company"] == "UAE Offplan"
    assert row["Lead Usefulness"] == "Review before contact"
    assert "Verify company name before outreach" in row["What To Check Before Contacting"]


def test_low_confidence_company_name_adds_plain_english_sales_check_note():
    record = {
        "lead": {
            "clean_company_name": "Buy Off Plan Property",
            "official_website": "https://buyoffplanproperty.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "contact_form",
            "best_contact_path": "https://buyoffplanproperty.com/contact",
            "best_contact_path_quality": "strong",
            "contact_form_url": "https://buyoffplanproperty.com/contact",
            "validation_status": "verified",
            "company_name_confidence_score": 30,
            "status": "needs_review",
            "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
        },
        "pitch": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert "Verify company name before outreach" in row["What To Check Before Contacting"]


def test_cross_domain_review_and_same_domain_trusted_user_facing_rows(temp_db):
    run_id = make_run(temp_db)
    cross_id = insert_lead(temp_db, run_id=run_id, domain="grdoffplan.example", email="info@ghaderiestate.com")
    same_id = insert_lead(temp_db, run_id=run_id, domain="samedomain.example", email="sales@samedomain.example", phone="")

    cross = build_sales_action_rows(_records(temp_db, cross_id))[0]
    same = build_sales_action_rows(_records(temp_db, same_id))[0]

    assert cross["Lead Usefulness"] == "Review before contact"
    assert cross["Contact Method"] != "Email"
    assert cross["Contact Details"] != "info@ghaderiestate.com"
    assert "verify company identity" in cross["What To Check Before Contacting"].lower()
    assert same["Lead Usefulness"] == "Ready to contact"
    assert "validation_status" not in " ".join(same.values())


def test_cross_domain_email_without_same_domain_fallback_is_not_sales_action_exported(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="palm-jumeirah.properties",
        name="Navigation Home Real Estate",
        email="info@primocapital.ae",
        phone="",
        contact_form_url="",
        company_linkedin_url="",
    )

    rows = build_sales_action_rows(_records(temp_db, lead_id))
    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(_records(temp_db, lead_id)[0])

    assert rows == []
    assert ok is False
    assert "untrusted" in reason.lower() or "contact" in reason.lower()


def test_cross_domain_email_from_official_page_is_rejected_during_email_selection():
    result = choose_best_business_email(
        ["info@primocapital.ae"],
        "https://palm-jumeirah.properties",
        "https://palm-jumeirah.properties/contact",
    )

    assert result.email is None
    assert result.status == "not_found_publicly"


def test_ready_to_contact_requires_automation_pain_signal():
    record = {
        "lead": {
            "clean_company_name": "Phone Only Brokerage",
            "official_website": "https://phonebrokerage.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+971 4 555 1212",
            "best_contact_path_quality": "strong",
            "public_phone": "+971 4 555 1212",
            "phone_status": "found_public_business_phone",
            "phone_confidence_score": 95,
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "status": "needs_review",
        },
        "pitch": {},
        "audit": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert "automation pain signal" in row["What To Check Before Contacting"].lower()
    assert "Automation opportunity" not in row["Why This Is A Good Lead"]


def test_same_domain_unverifiable_email_can_be_ready_without_audit_gap():
    record = {
        "lead": {
            "clean_company_name": "Knight Example",
            "official_website": "https://knightexample.com",
            "country": "United Kingdom",
            "city": "London",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Good adjacent fit",
            "best_contact_path_type": "email",
            "best_contact_path": "sales@knightexample.com",
            "best_contact_path_quality": "strong",
            "public_email": "sales@knightexample.com",
            "email_verification_status": "unverifiable",
            "email_verification_mx_host": "mx.knightexample.com",
            "email_confidence_score": 95,
            "email_contact_intent": "sales_contact",
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "official_website_confidence_score": 90,
            "real_estate_relevance_score": 90,
            "location_match": True,
            "not_aggregator_only": True,
            "status": "needs_review",
        },
        "pitch": {},
        "audit": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Email Status"] == "Unverifiable"
    assert row["Lead Usefulness"] == "Ready to contact"
    assert "deliverability not confirmed" in row["What To Check Before Contacting"].lower()


def test_generic_pitch_angle_alone_does_not_make_ready_to_contact():
    record = {
        "lead": {
            "clean_company_name": "Generic Pitch Brokerage",
            "official_website": "https://genericpitch.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+971 4 555 1212",
            "best_contact_path_quality": "strong",
            "best_contact_source_url": "https://genericpitch.example/contact",
            "public_phone": "+971 4 555 1212",
            "phone_source_url": "https://genericpitch.example/contact",
            "phone_status": "found_public_business_phone",
            "phone_confidence_score": 95,
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "pitch_angle": "Help the team respond to new buyer inquiries in under 60 seconds, qualify serious leads, and route them into booked appointments.",
            "status": "needs_review",
        },
        "pitch": {
            "suggested_pitch_angle": "Improve speed-to-lead and route serious buyers into booked appointments.",
        },
        "audit": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert "Automation opportunity" not in row["Why This Is A Good Lead"]
    assert "automation pain signal" in row["What To Check Before Contacting"].lower()


def test_final_export_quality_requires_automation_pain_signal(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="nopainsignal.example",
        lead_capture_gap="",
        pitch_angle="",
        website_audit_summary="",
        safe_outreach_summary="",
    )

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(_records(temp_db, lead_id)[0])

    assert ok is False
    assert "automation pain signal" in reason.lower()


def test_final_export_quality_allows_same_domain_unverifiable_email_without_audit_gap(temp_db):
    run_id = make_run(temp_db, country="United Kingdom", city="London")
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="londonagency.example",
        country="United Kingdom",
        city="London",
        business_category="premium brokerage",
        business_entity_type="Premium brokerage",
        target_match_status="Good adjacent fit",
        lead_capture_gap="",
        pitch_angle="",
        website_audit_summary="",
        safe_outreach_summary="",
        email="sales@londonagency.example",
        email_verification_status="unverifiable",
        email_verification_mx_host="mx.londonagency.example",
        contact_method="email",
    )

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(
        _records(temp_db, lead_id)[0],
        run_context={"country": "United Kingdom", "city": "London"},
    )

    assert ok is True
    assert "passed" in reason.lower()


def test_final_export_quality_rejects_generic_pitch_without_audit_gap(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="genericpitchquality.example",
        lead_capture_gap="",
        website_audit_summary="",
        safe_outreach_summary="",
        pitch_angle="Help the team respond to new buyer inquiries in under 60 seconds, qualify serious leads, and route them into booked appointments.",
    )

    ok, reason = ExportAgent(SecurityGuard(temp_db))._passes_final_export_quality_check(_records(temp_db, lead_id)[0])

    assert ok is False
    assert "automation pain signal" in reason.lower()


def test_ready_to_contact_carries_automation_pain_signal():
    record = {
        "lead": {
            "clean_company_name": "Signal Brokerage",
            "official_website": "https://signalbrokerage.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+971 4 555 3434",
            "best_contact_path_quality": "strong",
            "public_phone": "+971 4 555 3434",
            "phone_status": "found_public_business_phone",
            "phone_source_url": "https://signalbrokerage.example/contact",
            "best_contact_source_url": "https://signalbrokerage.example/contact",
            "phone_confidence_score": 95,
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "lead_capture_gap": "No visible appointment booking after public buyer inquiry.",
            "pitch_angle": "Improve speed-to-lead and route serious buyers into booked appointments.",
            "status": "needs_review",
        },
        "pitch": {},
        "audit": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Ready to contact"
    assert "Automation opportunity" in row["Why This Is A Good Lead"]
    assert "appointment booking" in row["Why This Is A Good Lead"]


def test_concrete_audit_gap_can_make_ready_even_when_pitch_is_generic():
    record = {
        "lead": {
            "clean_company_name": "Audit Gap Brokerage",
            "official_website": "https://auditgap.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+971 4 555 3434",
            "best_contact_path_quality": "strong",
            "public_phone": "+971 4 555 3434",
            "phone_status": "found_public_business_phone",
            "phone_source_url": "https://auditgap.example/contact",
            "best_contact_source_url": "https://auditgap.example/contact",
            "phone_confidence_score": 95,
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "pitch_angle": "Improve speed-to-lead and route serious buyers into booked appointments.",
            "status": "needs_review",
        },
        "pitch": {
            "suggested_pitch_angle": "Help the team respond to new buyer inquiries in under 60 seconds.",
        },
        "audit": {
            "lead_capture_gap": "No strong above-the-fold lead capture and no visible appointment booking.",
        },
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Ready to contact"
    assert "No strong above-the-fold lead capture" in row["Why This Is A Good Lead"]


def test_website_audit_detects_launch_inquiry_gap(temp_db):
    service = WebsiteAuditService(SecurityGuard(temp_db))
    audit = service._parse_audit(
        "https://aurumheights.example",
        """
        <html>
          <head><title>Aurum Heights New Launch Dubai</title></head>
          <body>
            <h1>New launch residences in Dubai</h1>
            <a href="/register-interest">Register your interest</a>
            <p>EOI now open with a flexible payment plan for off-plan buyers.</p>
          </body>
        </html>
        """,
        FetchResult(url="https://aurumheights.example", html="", status_code=200, elapsed_ms=420),
    )

    assert audit.has_projects is True
    assert audit.raw_signals["launch_signal"] is True
    assert "new-launch or register-interest content is visible" in audit.lead_capture_gap
    assert "appointment booking" in audit.lead_capture_gap


def test_trigger_evidence_can_make_whatsapp_lead_ready_with_specific_pain():
    record = {
        "lead": {
            "clean_company_name": "Trigger Signal Realty",
            "official_website": "https://triggersignal.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.me/971555555555",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.me/971555555555",
            "whatsapp_source_url": "https://triggersignal.example/contact",
            "best_contact_source_url": "https://triggersignal.example/contact",
            "validation_status": "verified",
            "company_name_confidence_score": 90,
            "official_website_confidence_score": 90,
            "real_estate_relevance_score": 90,
            "location_match": True,
            "not_aggregator_only": True,
            "status": "needs_review",
        },
        "audit": {},
        "pitch": {},
        "triggers": [
            {
                "trigger_type": "whatsapp_without_structured_qualification",
                "trigger_summary": "WhatsApp exists, but no structured qualification/routing flow is visible.",
                "confidence_score": 72,
            }
        ],
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Ready to contact"
    assert "Automation opportunity" in row["Why This Is A Good Lead"]
    assert "structured qualification" in row["Why This Is A Good Lead"]


def test_sales_action_row_uses_domain_brand_for_seo_title_and_method_relevant_warnings():
    record = {
        "lead": {
            "clean_company_name": "Top New York Real Estate Agents",
            "company_name": "Top New York Real Estate Agents",
            "business_name": "Top New York Real Estate Agents",
            "official_website": "https://nobleblackandpartners.com",
            "website": "https://nobleblackandpartners.com",
            "country": "United States",
            "city": "New York",
            "business_category": "real estate",
            "business_entity_type": "Individual luxury agent",
            "target_match_status": "Good adjacent fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+1 212-909-8460",
            "best_contact_path_quality": "strong",
            "best_contact_source_url": "https://nobleblackandpartners.com/contact",
            "public_phone": "+1 212-909-8460",
            "phone_source_url": "https://nobleblackandpartners.com/contact",
            "phone_status": "found_public_business_phone",
            "public_email": "info@related-brand.example",
            "email_source_url": "https://nobleblackandpartners.com/contact",
            "email_contact_intent": "general_contact",
            "validation_status": "verified",
            "status": "needs_review",
            "last_researched_at": "2026-05-15",
        },
        "pitch": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Company"] == "Noble Black & Partners"
    assert row["Contact Method"] == "Phone"
    assert row["Contact Details"] == "+1 212-909-8460"
    assert "email" not in row["What To Check Before Contacting"].lower()
    assert "use only if no better contact exists" not in row["What To Check Before Contacting"].lower()
    assert "Verify the phone number and company fit before outreach" in row["What To Check Before Contacting"]


def test_sales_action_email_row_drops_cross_domain_email_without_fallback():
    record = {
        "lead": {
            "clean_company_name": "Example Realty",
            "company_name": "Example Realty",
            "official_website": "https://examplerealty.com",
            "website": "https://examplerealty.com",
            "country": "United States",
            "city": "New York",
            "business_category": "real estate",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "email",
            "best_contact_path": "info@related-brand.example",
            "best_contact_path_quality": "strong",
            "best_contact_source_url": "https://examplerealty.com/contact",
            "public_email": "info@related-brand.example",
            "email_source_url": "https://examplerealty.com/contact",
            "email_contact_intent": "general_contact",
            "validation_status": "verified",
            "status": "needs_review",
            "last_researched_at": "2026-05-15",
        },
        "pitch": {},
    }

    rows = build_sales_action_rows([record])

    assert rows == []


def test_property_specific_whatsapp_requires_review():
    record = {
        "lead": {
            "clean_company_name": "Provident Estate",
            "official_website": "https://providentestate.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.provident.ae/inquire?phone=971505389860&text=Reference%3A%20PS-14052613%20Apartment%20Price%3A%20AED%20630%2C000&resp_name=Agent",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.provident.ae/inquire?phone=971505389860&text=Reference%3A%20PS-14052613%20Apartment%20Price%3A%20AED%20630%2C000&resp_name=Agent",
            "validation_status": "verified",
            "status": "needs_review",
        },
        "pitch": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert "specific property or agent" in row["What To Check Before Contacting"].lower()


def test_malformed_whatsapp_link_is_cleaned_to_one_url():
    dirty = (
        "https://wa.me/971524474422?text=Hi%20There,%20How%20can%20I%20buy,%20sell,%20"
        "a%20residence%20in%20Dubai?%20Thank%20you!%20 https://uae-offplan.com"
    )

    assert normalize_whatsapp_url(dirty) == "https://wa.me/971524474422"


def test_whatsapp_scheme_link_is_normalized_to_wa_me_url():
    assert normalize_whatsapp_url("whatsapp://send?phone=971507958000&text=Hi,I") == "https://wa.me/971507958000"


def test_sales_action_contact_details_cleans_concatenated_whatsapp_url():
    dirty = (
        "https://wa.me/971524474422?text=Hi%20There,%20How%20can%20I%20buy,%20sell,%20"
        "a%20residence%20in%20Dubai?%20Thank%20you!%20 https://uae-offplan.com"
    )
    record = {
        "lead": {
            "clean_company_name": "Uae Offplan",
            "official_website": "https://uae-offplan.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": dirty,
            "best_contact_path_quality": "strong",
            "whatsapp_url": dirty,
            "validation_status": "verified",
            "status": "needs_review",
            "lead_capture_gap": "No visible appointment booking.",
        },
        "pitch": {},
    }

    row = build_sales_action_rows([record])[0]

    assert row["Contact Method"] == "WhatsApp"
    assert row["Contact Details"] == "https://wa.me/971524474422"
    assert "uae-offplan.com" not in row["Contact Details"]


def test_whatsapp_without_number_is_excluded_from_sales_action_export():
    record = {
        "lead": {
            "clean_company_name": "Off Plan Property in Dubai",
            "official_website": "https://buyoffplanproperty.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.me/?text=Fior%20at%20Rashid%20Yachts%20Marina",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.me/?text=Fior%20at%20Rashid%20Yachts%20Marina",
            "validation_status": "verified",
            "status": "needs_review",
        },
        "pitch": {},
    }

    assert build_sales_action_rows([record]) == []


def test_stale_reused_record_is_excluded_from_sales_action_export():
    old_checked_at = (datetime.now(timezone.utc) - timedelta(hours=8)).replace(microsecond=0).isoformat()
    record = {
        "result_status": "existing_record_reused",
        "lead": {
            "clean_company_name": "Uae Offplan",
            "official_website": "https://uae-offplan.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.me/971524474422",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.me/971524474422",
            "validation_status": "verified",
            "status": "needs_review",
            "lead_capture_gap": "No visible appointment booking.",
            "last_researched_at": old_checked_at,
        },
        "pitch": {},
    }

    assert build_sales_action_rows([record]) == []


def test_do_not_contact_record_is_excluded_from_sales_action_export():
    record = {
        "lead": {
            "clean_company_name": "Off Plan Properties",
            "official_website": "https://off-planproperties.ae",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "phone",
            "best_contact_path": "+971 52 670 0578",
            "best_contact_path_quality": "strong",
            "public_phone": "+971 52 670 0578",
            "phone_status": "valid",
            "phone_confidence_score": 95,
            "validation_status": "verified",
            "status": "needs_review",
            "manual_review_status": "do_not_contact",
            "lead_capture_gap": "No visible appointment booking.",
            "last_researched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        },
        "pitch": {},
    }

    assert build_sales_action_rows([record]) == []


def test_stale_reused_record_shows_review_not_ready_in_user_table():
    old_checked_at = (datetime.now(timezone.utc) - timedelta(hours=8)).replace(microsecond=0).isoformat()
    record = {
        "result_status": "existing_record_reused",
        "lead": {
            "clean_company_name": "Uae Offplan",
            "official_website": "https://uae-offplan.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": "https://wa.me/971524474422",
            "best_contact_path_quality": "strong",
            "whatsapp_url": "https://wa.me/971524474422",
            "validation_status": "verified",
            "status": "needs_review",
            "lead_capture_gap": "No visible appointment booking.",
            "last_researched_at": old_checked_at,
        },
        "pitch": {},
    }

    row = build_plain_sales_rows([record], include_do_not_contact=True)[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert "Recheck contact details" in row["What To Check Before Contacting"]


def test_reused_record_with_malformed_whatsapp_is_review_only_and_not_sales_action_exported():
    dirty = (
        "https://wa.me/971524474422?text=Hi%20There,%20How%20can%20I%20buy,%20sell,%20"
        "a%20residence%20in%20Dubai?%20Thank%20you!%20 https://uae-offplan.com"
    )
    record = {
        "result_status": "existing_record_reused",
        "lead": {
            "clean_company_name": "Uae Offplan",
            "official_website": "https://uae-offplan.com",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "real estate",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "best_contact_path_type": "whatsapp",
            "best_contact_path": dirty,
            "best_contact_path_quality": "strong",
            "whatsapp_url": dirty,
            "validation_status": "verified",
            "status": "needs_review",
            "lead_capture_gap": "No visible appointment booking.",
            "last_researched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        },
        "pitch": {},
    }

    row = build_plain_sales_rows([record], include_do_not_contact=True)[0]

    assert row["Lead Usefulness"] == "Review before contact"
    assert build_sales_action_rows([record]) == []
