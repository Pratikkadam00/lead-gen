from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.ceo_report_service import CeoReportService


SAMPLE_RECORD = {
    "lead": {
        "id": 1,
        "business_name": "Aurum Heights Developments",
        "clean_company_name": "Aurum Heights Developments",
        "category": "Luxury real estate developer",
        "official_website": "https://aurumheights.example",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "status": "approved",
        "lead_tier": "Tier 1: Contact immediately",
        "icp_fit_score": 92,
        "icp_fit_grade": "A+",
        "data_confidence_score": 88,
        "contact_confidence_score": 95,
        "sales_opportunity_confidence_score": 90,
        "contact_path": "sales@aurumheights.example",
        "account_brief": (
            "Aurum Heights Developments is a luxury real estate developer in Dubai with premium project "
            "positioning. The website shows high-intent inquiry paths but no obvious instant buyer "
            "qualification or appointment routing."
        ),
        "pitch_angle": "Improve speed-to-lead and qualify project inquiries before handoff to sales.",
        "first_outreach_message": (
            "Hi Aurum Heights team, I noticed your premium project pages rely on public inquiry paths. "
            "I help real estate teams respond to new buyer inquiries quickly and route serious prospects "
            "into qualified appointments."
        ),
        "discovery_questions": [
            "How quickly are new buyer inquiries usually contacted after submission?",
            "Which inquiries should go directly to sales versus needing qualification first?",
            "Where do leads most often get delayed: response, qualification, routing, or appointment booking?",
        ],
    },
    "score": {
        "score": 92,
        "score_breakdown": {
            "website_confidence_points": 20,
            "relevance_points": 15,
            "location_points": 10,
            "contact_points": 20,
            "validation_points": 10,
            "final_score": 92,
        },
    },
    "triggers": [
        {
            "trigger_type": "active_project_pages",
            "trigger_summary": "Website shows active project or development pages.",
            "source_url": "https://aurumheights.example/projects",
            "evidence_snippet": "Luxury residences and new project launch pages.",
            "confidence_score": 85,
        }
    ],
    "evidence": [
        {
            "field_name": "email",
            "value": "sales@aurumheights.example",
            "source_url": "https://aurumheights.example/contact",
            "evidence_snippet": "Public sales email on contact page.",
            "confidence_score": 95,
        }
    ],
}


def main() -> None:
    path = CeoReportService().export([SAMPLE_RECORD], filename="ceo_research_report_sample.docx")
    print(path)


if __name__ == "__main__":
    main()
