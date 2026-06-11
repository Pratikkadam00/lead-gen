from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.export_agent import ExportAgent
from app.agents.pitch_angle_agent import PitchAngleAgent
from app.agents.qualification_agent import QualificationAgent
from app.agents.review_agent import HumanReviewAgent
from app.core.database import get_connection, init_db, insert_or_update_lead, save_audit
from app.core.security_guard import SecurityGuard
from app.models.audit import WebsiteAuditResult
from app.models.lead import LeadCreate


def main() -> None:
    conn = get_connection()
    init_db(conn)
    guard = SecurityGuard(conn=conn)

    lead = LeadCreate(
        business_name="Aurum Heights Developers",
        company_name="Aurum Heights Developers",
        company_name_confidence_score=90,
        category="Luxury real estate developer",
        website="https://example.com",
        official_website="https://example.com",
        official_website_confidence_score=90,
        real_estate_relevance_score=90,
        validation_status="verified",
        validation_sources=["https://example.com", "manual_sample"],
        validation_sources_count=2,
        location_match=True,
        not_duplicate=True,
        city="Mumbai",
        area="Worli",
        public_email="sales@aurumheights.example",
        email_source_url="manual_sample",
        email_confidence_score=95,
        public_phone="+91 22 4000 1000",
        phone_source_url="manual_sample",
        phone_confidence_score=90,
        contact_path="sales@aurumheights.example",
        source_url="manual_sample",
        source_name="manual_csv",
        notes="Fictional smoke-test lead.",
    )
    lead_id, _duplicate = insert_or_update_lead(conn, lead)
    save_audit(
        conn,
        lead_id,
        WebsiteAuditResult(
            website="https://example.com",
            load_status="completed",
            http_status=200,
            response_time_ms=1200,
            has_contact_form=True,
            has_whatsapp=True,
            has_projects=True,
            has_clear_ctas=True,
            premium_brand_signal=True,
            mobile_friendly=True,
            lead_capture_gap="basic contact capture, no visible booking automation, no visible instant response system",
            summary=(
                "Website has project content, premium positioning signals, a contact form, and a WhatsApp CTA, "
                "but no visible appointment booking or instant response system."
            ),
        ),
    )
    PitchAngleAgent(guard).generate_for_lead(lead_id)
    QualificationAgent(guard).score_lead(lead_id)
    HumanReviewAgent(guard).approve(lead_id, "Approved by smoke test.")
    csv_path = ExportAgent(guard).export_approved("csv", lead_ids=[lead_id], filename="smoke_test_export")
    print(f"Smoke workflow completed. Export: {csv_path}")


if __name__ == "__main__":
    main()
