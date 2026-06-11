from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.export_agent import ExportAgent
from app.core.database import create_research_run, get_connection, get_lead, init_db, insert_or_update_lead, save_review
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate, LeadStatus


def lead_payload(name: str, domain: str, run_id: int, **overrides) -> dict:
    data = {
        "business_name": name,
        "company_name": name,
        "clean_company_name": name,
        "company_name_confidence_score": 90,
        "category": "luxury real estate developer",
        "business_category": "luxury real estate developer",
        "target_type": "developer",
        "website": f"https://{domain}",
        "official_website": f"https://{domain}",
        "official_website_confidence_score": 90,
        "country": "United Arab Emirates",
        "city": "Dubai",
        "public_email": f"sales@{domain}",
        "email_source_url": f"https://{domain}/contact",
        "email_confidence_score": 95,
        "email_contact_intent": "sales_contact",
        "contact_form_url": f"https://{domain}/contact",
        "best_contact_path": f"sales@{domain}",
        "best_contact_path_type": "email",
        "best_contact_path_quality": "strong",
        "best_contact_source_url": f"https://{domain}/contact",
        "contact_path": f"sales@{domain}",
        "contact_path_type": "email",
        "contact_path_quality": "strong",
        "validation_status": "verified",
        "validation_sources": [f"https://{domain}", f"https://{domain}/contact"],
        "validation_sources_count": 2,
        "confidence_score": 90,
        "real_estate_relevance_score": 90,
        "high_ticket_score": 88,
        "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
        "pitch_angle": "Improve speed-to-lead and appointment routing for project inquiries.",
        "suggested_first_message": (
            f"Hey {name} team, I was reviewing your public property inquiry journey and thought there "
            "may be an opportunity to improve speed-to-lead and appointment routing."
        ),
        "lead_tier": "Tier 1: Contact immediately",
        "account_brief": f"{name} is a premium Dubai developer-style account with public inquiry paths.",
        "safe_summary": "Public inquiry journey was reviewed from public business information.",
        "effort_level_reached": 5,
        "processing_completion_status": "complete",
        "location_match": True,
        "not_duplicate": True,
        "not_aggregator_only": True,
        "status": LeadStatus.APPROVED,
        "first_seen_run_id": run_id,
        "last_seen_run_id": run_id,
        "current_run_id": run_id,
    }
    data.update(overrides)
    return data


def main() -> None:
    conn = get_connection()
    init_db(conn)
    guard = SecurityGuard(conn=conn)
    run_id = create_research_run(
        conn,
        run_name="Canonical merge sample run",
        country="United Arab Emirates",
        city="Dubai",
        niche="luxury real estate developer",
        target_type="developer",
        high_ticket_mode=True,
        research_depth="deep",
        target_verified_leads=3,
        status="running",
    )

    system_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(
            **lead_payload(
                "Emaar Style Canonical",
                "emaarcanonical-sample.example",
                run_id,
                status=LeadStatus.REJECTED,
                validation_status="weak",
                public_email="",
                contact_form_url="",
                best_contact_path="",
                best_contact_path_type="none",
                best_contact_path_quality="none",
                contact_path="",
                contact_path_type="none",
                contact_path_quality="none",
                has_contact_path=False,
                rejection_type="system_rejected",
                rejection_reason="no contact path",
                export_quality_status="rejected",
                lead_tier="Reject: do not contact",
            )
        ),
    )
    upgraded_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(**lead_payload("Emaar Style Canonical", "emaarcanonical-sample.example", run_id)),
    )

    manual_id, _ = insert_or_update_lead(
        conn,
        LeadCreate(**lead_payload("Manual Reject Canonical", "manualreject-sample.example", run_id)),
    )
    save_review(conn, manual_id, status="rejected", notes="User manually rejected this sample lead.")
    insert_or_update_lead(
        conn,
        LeadCreate(**lead_payload("Manual Reject Canonical", "manualreject-sample.example", run_id)),
    )

    path = ExportAgent(guard).export_simple_sales(
        "csv",
        export_scope="current_run_only",
        selected_run_id=run_id,
        filename="canonical_merge_sample_export",
    )
    upgraded = get_lead(conn, upgraded_id)
    manual = get_lead(conn, manual_id)
    print(path)
    print(f"Emaar-style status: {upgraded.get('status')}; merge notes: {upgraded.get('merge_notes')}")
    print(f"Manual rejected status: {manual.get('status')}; rejection type: {manual.get('rejection_type')}")
    conn.close()


if __name__ == "__main__":
    main()
