from __future__ import annotations

from typing import Any, Dict, Iterable, List

from app.models.lead import LeadStatus
from app.services.export_service import build_plain_sales_rows
from app.services.lead_validation_service import has_valid_contact_path


TIER_1 = "Tier 1: Contact immediately"
TIER_2 = "Tier 2: Good lead, review manually"


def is_active_canonical_record(record: Dict[str, Any]) -> bool:
    lead = record.get("lead", {})
    if not lead:
        return False
    if lead.get("is_archived") in {True, 1, "1", "true", "yes"}:
        return False
    if lead.get("export_status") in {"archived", "do_not_export"}:
        return False
    if lead.get("status") == LeadStatus.REJECTED.value:
        return False
    if lead.get("is_duplicate_of"):
        return False
    if lead.get("canonical_lead_id") not in {None, "", lead.get("id")}:
        return False
    if lead.get("rejection_type") in {"manual_rejected", "system_rejected", "do_not_export", "duplicate_merged"}:
        return False
    return True


def _plain_row(record: Dict[str, Any]) -> Dict[str, str]:
    rows = build_plain_sales_rows([record], include_do_not_contact=True)
    return rows[0] if rows else {}


def is_ready_tier_1_for_batch_approval(record: Dict[str, Any]) -> bool:
    lead = record.get("lead", {})
    if not is_active_canonical_record(record):
        return False
    if lead.get("status") != LeadStatus.NEEDS_REVIEW.value:
        return False
    if lead.get("manual_review_status") in {"approved", "rejected", "save_for_later", "do_not_export"}:
        return False
    if lead.get("lead_tier") != TIER_1:
        return False
    if lead.get("validation_status") not in {"verified", "partially_verified"}:
        return False
    if not has_valid_contact_path(lead):
        return False
    if _plain_row(record).get("Lead Usefulness") != "Ready to contact":
        return False
    return True


def eligible_batch_approval_records(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [record for record in records if is_ready_tier_1_for_batch_approval(record)]


def is_approved_tier_1_draft_record(record: Dict[str, Any]) -> bool:
    lead = record.get("lead", {})
    if not is_active_canonical_record(record):
        return False
    if lead.get("status") != LeadStatus.APPROVED.value:
        return False
    if lead.get("lead_tier") != TIER_1:
        return False
    return bool((_plain_row(record).get("Suggested First Message") or "").strip())


def draft_builder_rows(records: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    drafts: List[Dict[str, str]] = []
    for record in records:
        if not is_approved_tier_1_draft_record(record):
            continue
        lead = record.get("lead", {})
        row = _plain_row(record)
        drafts.append(
            {
                "Lead ID": str(lead.get("id") or ""),
                "Company": row.get("Company", ""),
                "Website": row.get("Website", ""),
                "Contact Method": row.get("Contact Method", ""),
                "Contact Details": row.get("Contact Details", ""),
                "Why Good": row.get("Why This Is A Good Lead", ""),
                "What To Check": row.get("What To Check Before Contacting", ""),
                "Suggested First Message": row.get("Suggested First Message", ""),
            }
        )
    return drafts


def tier_heatmap_summary(records: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    summary = {
        "Tier 1": 0,
        "Tier 2": 0,
        "Needs Review": 0,
        "Rejected": 0,
        "Export Ready": 0,
    }
    for record in records:
        lead = record.get("lead", {})
        if not lead:
            continue
        if lead.get("lead_tier") == TIER_1 and is_active_canonical_record(record):
            summary["Tier 1"] += 1
        if lead.get("lead_tier") == TIER_2 and is_active_canonical_record(record):
            summary["Tier 2"] += 1
        if lead.get("status") == LeadStatus.NEEDS_REVIEW.value and is_active_canonical_record(record):
            summary["Needs Review"] += 1
        if (
            lead.get("status") == LeadStatus.REJECTED.value
            or lead.get("export_status") in {"archived", "do_not_export"}
            or lead.get("is_archived") in {True, 1, "1", "true", "yes"}
        ):
            summary["Rejected"] += 1
        if (
            lead.get("status") in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}
            and is_active_canonical_record(record)
            and has_valid_contact_path(lead)
            and lead.get("validation_status") in {"verified", "partially_verified"}
        ):
            summary["Export Ready"] += 1
    return summary


def review_hotkey_labels(enabled: bool) -> Dict[str, str]:
    if not enabled:
        return {
            "enabled": "false",
            "message": "Hotkeys are off. Turn them on before using keyboard review actions.",
        }
    return {
        "enabled": "true",
        "approve": "A = Approve selected lead",
        "reject": "R = Reject selected lead",
        "save_for_later": "S = Save selected lead for later",
        "next": "N = Move to next lead",
    }
