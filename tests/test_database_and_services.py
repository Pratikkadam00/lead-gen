from __future__ import annotations

from pathlib import Path

from app.core.database import (
    get_full_lead_records,
    insert_or_update_lead,
    save_audit,
    save_pitch,
    save_score,
    update_lead_status,
)
from app.models.audit import WebsiteAuditResult
from app.models.lead import LeadCreate, LeadStatus
from app.services.export_service import ExportService, build_export_rows
from app.services.pitch_service import PitchAngleService
from app.services.scoring_service import ScoringService


def test_lead_dedupe_updates_existing_record(temp_db):
    lead = LeadCreate(
        business_name="Aurum Heights Developers",
        category="Luxury developer",
        website="https://example.com",
        public_phone="+91 98765 43210",
        source_url="manual_test",
    )
    first_id, first_duplicate = insert_or_update_lead(temp_db, lead)
    second_id, second_duplicate = insert_or_update_lead(temp_db, lead)

    assert first_id == second_id
    assert first_duplicate is False
    assert second_duplicate is True


def test_scoring_model_generates_hot_lead_for_strong_fit():
    lead = {
        "business_name": "Aurum Heights Developers",
        "company_name": "Aurum Heights Developers",
        "company_name_confidence_score": 90,
        "category": "Luxury real estate developer",
        "website": "https://example.com",
        "official_website": "https://example.com",
        "official_website_confidence_score": 90,
        "real_estate_relevance_score": 90,
        "city": "Mumbai",
        "area": "Worli",
        "location_match": True,
        "public_email": "sales@example.com",
        "email_confidence_score": 95,
        "contact_path": "sales@example.com",
        "not_duplicate": True,
        "validation_status": "verified",
        "audit_status": "completed",
        "source_url": "manual_test",
    }
    audit = {
        "premium_brand_signal": True,
        "has_above_fold_capture": False,
        "forms_too_basic": True,
        "has_contact_form": True,
        "has_live_chat": False,
        "has_chatbot": False,
        "has_automation_indicators": False,
        "has_booking": False,
        "has_projects": True,
        "load_status": "completed",
        "lead_capture_gap": "no visible appointment booking",
    }

    result = ScoringService().score(lead, audit, {"suggested_pitch_angle": "Improve response speed."})

    assert result.score >= 80
    assert result.category == "Hot lead"
    assert result.score <= 100


def test_pitch_generation_avoids_ai_bro_language():
    result = PitchAngleService().generate(
        {"business_name": "PrimeNest", "category": "Premium brokerage"},
        {"lead_capture_gap": "no visible appointment booking", "has_projects": True},
    )

    assert "AI automation" not in result.suggested_first_message
    assert "under 60 seconds" in result.suggested_first_message
    assert "appointments" in result.suggested_pitch_angle
    assert "respond to new buyer inquiries in under 60 seconds" not in result.suggested_pitch_angle


def test_pitch_generation_uses_specific_whatsapp_routing_gap():
    result = PitchAngleService().generate(
        {"business_name": "PrimeNest", "category": "Premium brokerage"},
        {"lead_capture_gap": "WhatsApp is visible, but structured qualification or appointment routing is not clearly shown."},
    )

    assert result.suggested_pitch_angle == "Qualify WhatsApp inquiries and route serious buyers into booked appointments."


def test_export_service_writes_csv_from_full_record(temp_db, tmp_path: Path):
    lead_id, _ = insert_or_update_lead(
        temp_db,
        LeadCreate(
            business_name="PrimeNest Signature Realty",
            category="Premium brokerage",
            website="https://example.org",
            city="Gurugram",
            area="Golf Course Road",
            public_email="hello@example.org",
            source_url="manual_test",
        ),
    )
    audit = WebsiteAuditResult(
        website="https://example.org",
        load_status="completed",
        has_contact_form=True,
        has_projects=True,
        lead_capture_gap="no visible booking automation",
        summary="Website has premium listings, but no visible booking automation.",
    )
    save_audit(temp_db, lead_id, audit)
    pitch = PitchAngleService().generate(
        {"business_name": "PrimeNest Signature Realty", "category": "Premium brokerage"},
        audit.model_dump() if hasattr(audit, "model_dump") else audit.dict(),
    )
    save_pitch(temp_db, lead_id, pitch)
    score = ScoringService().score(
        {"business_name": "PrimeNest Signature Realty", "website": "https://example.org", "source_url": "manual_test", "public_email": "hello@example.org"},
        audit.model_dump() if hasattr(audit, "model_dump") else audit.dict(),
        pitch.model_dump() if hasattr(pitch, "model_dump") else pitch.dict(),
    )
    save_score(temp_db, lead_id, score)

    records = get_full_lead_records(temp_db)
    rows = build_export_rows(records)
    path = ExportService(tmp_path).export(records, "csv", filename="unit_export")

    assert rows[0]["Business Name"] == "PrimeNest Signature Realty"
    assert path.exists()
    assert "Suggested First Message" in path.read_text(encoding="utf-8-sig")


def test_export_service_blocks_empty_exports(tmp_path: Path):
    service = ExportService(tmp_path)

    try:
        service.export([], "docx", filename="empty_export")
    except ValueError as exc:
        assert "No leads matched" in str(exc)
    else:
        raise AssertionError("Empty export should raise ValueError")


def test_docx_export_for_non_rejected_leads_is_not_empty(temp_db, tmp_path: Path):
    lead_id, _ = insert_or_update_lead(
        temp_db,
        LeadCreate(
            business_name="DAMAC Properties",
            category="luxury real estate developer",
            website="https://www.damacproperties.com",
            city="Dubai",
            location="United Arab Emirates",
            source_url="verified_seed_fallback",
            decision_maker_name="Public Leader",
            decision_maker_title="Founder",
        ),
    )
    update_lead_status(temp_db, lead_id, LeadStatus.NEEDS_REVIEW.value)
    records = get_full_lead_records(temp_db, status=LeadStatus.NEEDS_REVIEW.value)

    path = ExportService(tmp_path).export(records, "docx", filename="lead_document")

    assert path.exists()
    assert path.stat().st_size > 0
    assert path.suffix == ".docx"
