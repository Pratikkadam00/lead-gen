from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

from app.core.database import create_research_run, insert_or_update_lead, update_lead_fields
from app.models.lead import LeadCreate, LeadStatus


SECRET = "BSA_TEST_SECRET_SHOULD_NOT_LEAK_123456"


def make_run(
    conn: sqlite3.Connection,
    *,
    country: str = "United Arab Emirates",
    city: str = "Dubai",
    niche: str = "real estate",
    target_type: str = "developer",
    status: str = "running",
    name: str = "Backend regression run",
) -> int:
    return create_research_run(
        conn,
        run_name=name,
        country=country,
        city=city,
        niche=niche,
        target_type=target_type,
        target_verified_leads=10,
        max_search_queries=20,
        max_pages_total=150,
        max_runtime_minutes=30,
        status=status,
    )


def lead_payload(
    *,
    name: str = "Backend Quality Estates",
    domain: str = "backendquality.example",
    run_id: int | None = None,
    status: LeadStatus | str = LeadStatus.NEEDS_REVIEW,
    country: str = "United Arab Emirates",
    city: str = "Dubai",
    email: str | None = None,
    phone: str | None = None,
    contact_form_url: str | None = None,
    contact_method: str = "email",
    contact_quality: str = "strong",
    **overrides: Any,
) -> dict[str, Any]:
    website = f"https://{domain}"
    if name == "Backend Quality Estates" and domain != "backendquality.example":
        name = " ".join(part.capitalize() for part in domain.split(".")[0].replace("-", " ").split())
    email = email if email is not None else f"sales@{domain}"
    if phone is None:
        phone_tail = str(sum(ord(ch) for ch in domain) % 9000 + 1000)
        phone = f"+971 4 555 {phone_tail}"
    contact_form_url = contact_form_url if contact_form_url is not None else f"{website}/contact"
    if contact_method == "email":
        best_contact = email or ""
    elif contact_method == "phone":
        best_contact = phone or ""
    elif contact_method == "contact_form":
        best_contact = contact_form_url or ""
    elif contact_method == "whatsapp":
        best_contact = overrides.get("whatsapp_url") or f"https://wa.me/971555557788"
    else:
        best_contact = ""
    payload: dict[str, Any] = {
        "business_name": name,
        "company_name": name,
        "clean_company_name": name,
        "company_name_confidence_score": 90,
        "category": "luxury real estate developer",
        "business_category": "luxury real estate developer",
        "target_type": "developer",
        "business_entity_type": "Real estate developer",
        "target_match_status": "Exact fit",
        "website": website,
        "official_website": website,
        "official_website_confidence_score": 90,
        "country": country,
        "city": city,
        "public_email": email or "",
        "email_source_url": contact_form_url or website,
        "email_confidence_score": 95,
        "email_contact_intent": "sales_contact",
        "public_phone": phone or "",
        "phone_status": "valid" if phone else "invalid_or_not_found",
        "phone_source_url": contact_form_url or website,
        "phone_confidence_score": 95 if phone else 0,
        "contact_form_url": contact_form_url or "",
        "best_contact_path": best_contact,
        "best_contact_path_type": contact_method,
        "best_contact_path_quality": contact_quality,
        "best_contact_source_url": contact_form_url or website,
        "contact_path": best_contact,
        "contact_path_type": contact_method,
        "contact_path_quality": contact_quality,
        "has_contact_path": bool(best_contact and contact_quality in {"strong", "medium"}),
        "company_linkedin_url": f"https://www.linkedin.com/company/{domain.split('.')[0]}",
        "company_linkedin_confidence": 90,
        "validation_status": "verified",
        "validation_sources": [website, contact_form_url or website],
        "validation_sources_count": 2,
        "confidence_score": 90,
        "real_estate_relevance_score": 90,
        "high_ticket_score": 88,
        "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
        "pitch_angle": "Improve speed-to-lead and route serious buyers into booked appointments.",
        "suggested_first_message": "",
        "first_outreach_message": "",
        "follow_up_message_1": "Happy to share a short workflow idea for your inquiry process.",
        "discovery_questions": ["How fast are new buyer inquiries routed?", "Where are site visits booked?"],
        "lead_tier": "Tier 1: Contact immediately",
        "account_brief": f"{name} is a real estate developer with public inquiry paths.",
        "safe_summary": "Public inquiry journey was reviewed from public business information.",
        "effort_level_reached": 5,
        "processing_completion_status": "complete",
        "location_match": True,
        "not_duplicate": True,
        "not_aggregator_only": True,
        "status": status,
        "export_status": "never_exported",
    }
    if run_id is not None:
        payload.update(
            {
                "first_seen_run_id": run_id,
                "last_seen_run_id": run_id,
                "current_run_id": run_id,
            }
        )
    payload.update(overrides)
    return payload


def insert_lead(conn: sqlite3.Connection, **kwargs: Any) -> int:
    payload = lead_payload(**kwargs)
    lead_id, _duplicate = insert_or_update_lead(conn, LeadCreate(**payload))
    if kwargs.get("run_id") is not None:
        update_lead_fields(
            conn,
            lead_id,
            {
                "first_seen_run_id": kwargs["run_id"],
                "last_seen_run_id": kwargs["run_id"],
                "current_run_id": kwargs["run_id"],
            },
        )
    return lead_id


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def assert_secret_not_present(value: Any, secret: str = SECRET) -> None:
    rendered = json.dumps(value, default=str, ensure_ascii=False)
    assert secret not in rendered
