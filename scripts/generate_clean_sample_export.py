from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.export_service import ExportService


APPROVED_RECORD = {
    "lead": {
        "id": 1,
        "business_name": "Aurum Heights Developments",
        "company_name": "Aurum Heights Developments",
        "category": "Luxury real estate developer",
        "target_type": "developer / premium brokerage",
        "country": "United Arab Emirates",
        "state_region": "Dubai",
        "city": "Dubai",
        "area": "Downtown Dubai",
        "website": "https://aurumheights.example",
        "official_website": "https://aurumheights.example",
        "company_name_confidence_score": 90,
        "official_website_confidence_score": 88,
        "real_estate_relevance_score": 92,
        "validation_status": "verified",
        "validation_sources_count": 2,
        "contact_form_url": "https://aurumheights.example/contact",
        "public_email": "sales@aurumheights.example",
        "email_status": "found_same_domain_business_email",
        "email_source_url": "https://aurumheights.example/contact",
        "email_confidence_score": 95,
        "public_phone": "+971 4 555 1000",
        "phone_status": "found_public_business_phone",
        "phone_source_url": "https://aurumheights.example/contact",
        "phone_confidence_score": 90,
        "whatsapp_url": "https://wa.me/971501112222",
        "contact_path": "sales@aurumheights.example",
        "company_linkedin_url": "https://www.linkedin.com/company/aurum-heights",
        "company_linkedin_confidence": 95,
        "company_instagram_url": "https://www.instagram.com/aurumheights",
        "company_instagram_confidence": 95,
        "company_facebook_url": "https://www.facebook.com/aurumheights",
        "company_facebook_confidence": 92,
        "decision_maker_linkedin_url": "https://www.linkedin.com/in/riya-sharma-aurum",
        "decision_maker_linkedin_confidence": 88,
        "decision_maker_profile_source_url": "https://aurumheights.example/team",
        "decision_maker_profile_status": "verified",
        "public_leadership_page_url": "https://aurumheights.example/team",
        "social_enrichment_status": "found_verified",
        "social_enrichment_notes": (
            "Company LinkedIn and Instagram were linked from the official website. "
            "Decision-maker LinkedIn was verified from the public leadership page."
        ),
        "decision_maker_contact_status": "not_found_from_compliant_public_sources",
        "source_name": "sample_verified_public_sources",
        "website_audit_summary": (
            "Website has premium project pages and public contact paths, but no visible instant response "
            "or appointment booking flow."
        ),
        "lead_capture_gap": "No visible instant response or booking automation after inquiry submission.",
        "lost_opportunity_angle": "Buyer inquiries may wait for manual follow-up before a sales conversation starts.",
        "pitch_angle": "Help the sales team respond to new buyer inquiries faster and route serious leads into booked site visits.",
        "suggested_first_message": (
            "Hey Aurum Heights team, I noticed your project pages look premium, but the inquiry flow appears "
            "to depend mostly on manual follow-up. I help real estate teams respond to new buyer inquiries in "
            "under 60 seconds and route serious leads into booked appointments."
        ),
        "status": "approved",
        "export_quality_status": "passed",
        "not_duplicate": True,
        "location_match": True,
        "created_at": "2026-05-13",
    },
    "audit": {
        "summary": "Premium project pages with basic inquiry capture and no visible booking automation.",
        "lead_capture_gap": "No visible instant response or booking automation after inquiry submission.",
    },
    "score": {
        "score": 90,
        "category": "Hot lead",
        "score_breakdown": {
            "website_confidence_points": 20,
            "relevance_points": 15,
            "location_points": 10,
            "contact_points": 20,
            "audit_points": 10,
            "validation_points": 10,
            "penalties": 0,
            "final_score": 90,
        },
    },
    "pitch": {},
}

NEEDS_REVIEW_RECORD = {
    "lead": {
        **APPROVED_RECORD["lead"],
        "id": 2,
        "business_name": "Form Only Estates",
        "company_name": "Form Only Estates",
        "company_name_confidence_score": 55,
        "website": "https://formonly.example",
        "official_website": "https://formonly.example",
        "public_email": "",
        "email_status": "not_found_publicly",
        "email_confidence_score": "",
        "public_phone": "",
        "phone_status": "not_found_publicly",
        "phone_confidence_score": "",
        "contact_path": "https://formonly.example/contact",
        "status": "needs_review",
        "export_quality_status": "needs_manual_review",
        "pitch_angle": "Manual review needed before outreach because company-name confidence is low.",
    },
    "audit": {},
    "score": {"score": 62, "category": "Warm lead", "score_breakdown": {"final_score": 62}},
    "pitch": {},
}

REJECTED_RECORD = {
    "lead": {
        **APPROVED_RECORD["lead"],
        "id": 3,
        "business_name": "Random Property Blog",
        "company_name": "Random Property Blog",
        "website": "https://blog.example/top-real-estate-websites",
        "official_website_confidence_score": 20,
        "real_estate_relevance_score": 35,
        "validation_status": "rejected",
        "contact_path": "",
        "status": "rejected",
        "export_quality_status": "rejected",
        "export_quality_notes": "Rejected because this is a blog/listicle, not an official business website.",
    },
    "audit": {},
    "score": {"score": 10, "category": "Reject unless manually approved", "score_breakdown": {"final_score": 10}},
    "pitch": {},
}


def main() -> None:
    service = ExportService()
    paths = [
        service.export([APPROVED_RECORD], "csv", filename="approved_leads_sample"),
        service.export([APPROVED_RECORD], "docx", filename="approved_leads_sample"),
        service.export([NEEDS_REVIEW_RECORD], "csv", filename="needs_manual_review_sample"),
        service.export([REJECTED_RECORD], "csv", filename="rejected_leads_sample"),
    ]
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
