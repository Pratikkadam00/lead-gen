from __future__ import annotations

from typing import Dict, Iterable, List

import pandas as pd

from app.services.export_service import build_plain_sales_rows
from app.services.run_visibility_service import freshness_label as run_freshness_label


def freshness_label(lead: Dict, selected_run_id: int | None = None, result_status: str | None = None) -> str:
    return run_freshness_label(lead, selected_run_id=selected_run_id, result_status=result_status)


def records_to_dataframe(records: Iterable[Dict], selected_run_id: int | None = None) -> pd.DataFrame:
    record_list = list(records)
    rows = build_plain_sales_rows(record_list, include_do_not_contact=True)
    for row, record in zip(rows, record_list):
        row["Record Status"] = freshness_label(
            record.get("lead", {}),
            selected_run_id=selected_run_id,
            result_status=record.get("result_status"),
        )
    if rows:
        ordered = ["Record Status", *[key for key in rows[0].keys() if key != "Record Status"]]
        return pd.DataFrame(rows)[ordered]
    return pd.DataFrame(rows)


def records_to_advanced_dataframe(records: Iterable[Dict], selected_run_id: int | None = None) -> pd.DataFrame:
    rows: List[Dict] = []
    for record in records:
        lead = record.get("lead", {})
        audit = record.get("audit", {})
        score = record.get("score", {})
        pitch = record.get("pitch", {})
        flags = lead.get("do_not_contact_flags") or []
        if isinstance(flags, str):
            flags = [] if flags.strip() in {"", "[]"} else [flags]
        rows.append(
            {
                "id": lead.get("id"),
                "business_name": lead.get("business_name"),
                "category": lead.get("category"),
                "target_type": lead.get("target_type"),
                "country": lead.get("country") or lead.get("location"),
                "state_region": lead.get("state_region"),
                "city": lead.get("city"),
                "area": lead.get("area"),
                "website": lead.get("official_website") or lead.get("website"),
                "official_confidence": lead.get("official_website_confidence_score"),
                "relevance": lead.get("real_estate_relevance_score"),
                "icp_fit": lead.get("icp_fit_score"),
                "icp_grade": lead.get("icp_fit_grade"),
                "lead_tier": lead.get("lead_tier"),
                "freshness": freshness_label(lead, selected_run_id=selected_run_id, result_status=record.get("result_status")),
                "current_run_id": lead.get("current_run_id"),
                "export_status": lead.get("export_status"),
                "data_confidence": lead.get("data_confidence_score"),
                "contact_confidence": lead.get("contact_confidence_score"),
                "opportunity_confidence": lead.get("sales_opportunity_confidence_score"),
                "validation": lead.get("validation_status"),
                "best_contact_path": lead.get("best_contact_path") or lead.get("contact_path"),
                "best_contact_path_type": lead.get("best_contact_path_type") or lead.get("contact_path_type"),
                "best_contact_path_quality": lead.get("best_contact_path_quality") or lead.get("contact_path_quality"),
                "public_email": lead.get("public_email"),
                "public_phone": lead.get("public_phone"),
                "best_offer": lead.get("best_offer_match"),
                "why_good_lead": lead.get("why_good_lead"),
                "strongest_trigger": lead.get("strongest_trigger"),
                "do_not_contact_flags": ", ".join(str(flag) for flag in flags),
                "company_linkedin": lead.get("company_linkedin_url"),
                "company_instagram": lead.get("company_instagram_url"),
                "decision_linkedin": lead.get("decision_maker_linkedin_url"),
                "social_status": lead.get("social_enrichment_status"),
                "decision_maker": lead.get("decision_maker_name"),
                "decision_title": lead.get("decision_maker_title"),
                "decision_email": lead.get("decision_maker_public_email"),
                "decision_phone": lead.get("decision_maker_public_phone"),
                "decision_status": lead.get("decision_maker_status"),
                "status": lead.get("status"),
                "export_quality": lead.get("export_quality_status"),
                "audit_status": lead.get("audit_status"),
                "score": lead.get("high_ticket_score") or score.get("score"),
                "score_category": score.get("category"),
                "gap": audit.get("lead_capture_gap"),
                "pitch_angle": pitch.get("suggested_pitch_angle"),
            }
        )
    return pd.DataFrame(rows)
