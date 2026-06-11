from __future__ import annotations

from app.core.database import get_connection, get_lead, init_db, insert_or_update_lead, list_evidence_records
from app.models.lead import LeadCreate, LeadStatus
from app.services.export_service import build_export_rows
from app.services.registry_verification_service import RegistryVerificationService
from app.services.scoring_service import ScoringService


def _lead(**overrides):
    data = {
        "business_name": "Emaar Properties",
        "clean_company_name": "Emaar Properties",
        "company_name_confidence_score": 90,
        "category": "real estate developer",
        "website": "https://www.emaar.com",
        "official_website": "https://www.emaar.com",
        "official_website_confidence_score": 72,
        "country": "United Arab Emirates",
        "city": "Dubai",
        "real_estate_relevance_score": 90,
        "location_match": True,
        "not_duplicate": True,
        "not_aggregator_only": True,
        "validation_status": "verified",
        "status": LeadStatus.NEEDS_REVIEW,
    }
    data.update(overrides)
    return LeadCreate(**data)


def _db(tmp_path):
    conn = get_connection(tmp_path / "registry.db")
    init_db(conn)
    return conn


def test_registry_match_increases_website_confidence_and_records_evidence(tmp_path):
    conn = _db(tmp_path)
    lead_id, _ = insert_or_update_lead(conn, _lead())

    result = RegistryVerificationService().apply_to_lead(
        conn,
        lead_id,
        registry_records=[
            {
                "registered_name": "Emaar Properties PJSC",
                "registration_id": "DLD-12345",
                "authority": "Dubai Land Department / RERA",
                "country": "United Arab Emirates",
                "city": "Dubai",
                "source_url": "https://dubailand.gov.ae/en/eservices/real-estate-license",
                "evidence_snippet": "Emaar Properties PJSC - Dubai real estate developer license DLD-12345",
            }
        ],
    )

    saved = get_lead(conn, lead_id)
    evidence = list_evidence_records(conn, lead_id)

    assert result.status == "verified"
    assert saved["registry_verification_status"] == "verified"
    assert saved["registry_confidence_score"] >= 85
    assert saved["official_website_confidence_score"] > 72
    assert saved["registry_record_id"] == "DLD-12345"
    assert any(item["field_name"] == "registry_verification" for item in evidence)


def test_ambiguous_registry_match_needs_manual_review_and_does_not_upgrade(tmp_path):
    conn = _db(tmp_path)
    lead_id, _ = insert_or_update_lead(conn, _lead(official_website_confidence_score=75))

    result = RegistryVerificationService().apply_to_lead(
        conn,
        lead_id,
        registry_records=[
            {
                "registered_name": "Emaar Property Services",
                "registration_id": "RERA-AMBIG",
                "authority": "Dubai Land Department / RERA",
                "country": "United Arab Emirates",
                "city": "Abu Dhabi",
                "source_url": "https://dubailand.gov.ae/en/eservices/real-estate-license",
                "evidence_snippet": "Similar name but different city.",
            }
        ],
    )

    saved = get_lead(conn, lead_id)

    assert result.status == "needs_manual_review"
    assert saved["registry_verification_status"] == "needs_manual_review"
    assert saved["official_website_confidence_score"] == 75
    assert "location" in saved["registry_review_note"].lower()


def test_unavailable_registry_records_mark_manual_review_without_crash(tmp_path):
    conn = _db(tmp_path)
    lead_id, _ = insert_or_update_lead(conn, _lead(country="India", state_region="Maharashtra", city="Pune"))

    result = RegistryVerificationService().apply_to_lead(conn, lead_id, registry_records=[])
    saved = get_lead(conn, lead_id)

    assert result.status == "manual_registry_review_needed"
    assert saved["registry_authority"] == "MahaRERA public registry"
    assert "manual registry review" in saved["registry_review_note"].lower()


def test_registry_verified_adds_scoring_points():
    lead_model = _lead()
    base_lead = lead_model.model_dump() if hasattr(lead_model, "model_dump") else lead_model.dict()
    verified_lead = {
        **base_lead,
        "public_email": "sales@emaar.com",
        "email_confidence_score": 90,
        "email_contact_intent": "sales_contact",
        "best_contact_path": "sales@emaar.com",
        "best_contact_path_quality": "strong",
        "registry_verification_status": "verified",
        "registry_confidence_score": 92,
    }

    result = ScoringService().score(verified_lead, audit={"load_status": "completed"})

    assert result.score_breakdown["official_registry_match"] == 5
    assert any("registry record" in reason.lower() for reason in result.reasons)


def test_internal_export_includes_registry_fields(tmp_path):
    conn = _db(tmp_path)
    lead_id, _ = insert_or_update_lead(conn, _lead())
    RegistryVerificationService().apply_to_lead(
        conn,
        lead_id,
        registry_records=[
            {
                "registered_name": "Emaar Properties PJSC",
                "registration_id": "DLD-12345",
                "authority": "Dubai Land Department / RERA",
                "country": "United Arab Emirates",
                "city": "Dubai",
                "source_url": "https://dubailand.gov.ae/en/eservices/real-estate-license",
                "evidence_snippet": "Emaar Properties PJSC official registry row.",
            }
        ],
    )

    row = build_export_rows([{"lead": get_lead(conn, lead_id), "audit": {}, "score": {}, "pitch": {}}])[0]

    assert row["Registry Verification Status"] == "verified"
    assert row["Registry Record ID"] == "DLD-12345"
    assert "dubailand.gov.ae" in row["Registry Source URL"]
