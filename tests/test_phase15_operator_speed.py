from __future__ import annotations

from app.models.lead import LeadStatus
from app.services.operator_speed_service import (
    TIER_1,
    TIER_2,
    draft_builder_rows,
    eligible_batch_approval_records,
    review_hotkey_labels,
    tier_heatmap_summary,
)


def _record(
    lead_id: int,
    *,
    status: str = LeadStatus.NEEDS_REVIEW.value,
    tier: str = TIER_1,
    contact_quality: str = "strong",
    validation_status: str = "verified",
    export_status: str = "never_exported",
    duplicate: bool = False,
    archived: bool = False,
) -> dict:
    return {
        "lead": {
            "id": lead_id,
            "business_name": f"Operator Speed {lead_id}",
            "clean_company_name": f"Operator Speed {lead_id}",
            "company_name_confidence_score": 90,
            "website": f"https://operator{lead_id}.example",
            "official_website": f"https://operator{lead_id}.example",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "business_category": "Premium brokerage",
            "business_entity_type": "Premium brokerage",
            "target_match_status": "Exact fit",
            "lead_tier": tier,
            "status": status,
            "manual_review_status": "needs_review" if status == LeadStatus.NEEDS_REVIEW.value else "approved",
            "validation_status": validation_status,
            "best_contact_path": f"sales{lead_id}@operator{lead_id}.example" if contact_quality != "none" else "",
            "best_contact_path_type": "email" if contact_quality != "none" else "none",
            "best_contact_path_quality": contact_quality,
            "public_email": f"sales{lead_id}@operator{lead_id}.example" if contact_quality != "none" else "",
            "email_contact_intent": "sales_contact",
            "email_confidence_score": 90,
            "has_contact_path": contact_quality in {"strong", "medium"},
            "lead_capture_gap": "No visible appointment booking after the public property inquiry path.",
            "pitch_angle": "Improve speed-to-lead for property inquiries.",
            "suggested_first_message": "Hey team, I was reviewing your public property inquiry journey and had a workflow idea.",
            "export_status": export_status,
            "is_duplicate_of": 99 if duplicate else None,
            "canonical_lead_id": lead_id,
            "is_archived": archived,
            "not_duplicate": not duplicate,
        },
        "audit": {},
        "pitch": {},
    }


def test_tier_heatmap_counts_operator_priorities():
    records = [
        _record(1, tier=TIER_1),
        _record(2, tier=TIER_2),
        _record(3, status=LeadStatus.REJECTED.value),
        _record(4, status=LeadStatus.APPROVED.value, tier=TIER_1),
    ]

    summary = tier_heatmap_summary(records)

    assert summary["Tier 1"] == 2
    assert summary["Tier 2"] == 1
    assert summary["Needs Review"] == 2
    assert summary["Rejected"] == 1
    assert summary["Export Ready"] == 3


def test_batch_approval_excludes_non_ready_records():
    records = [
        _record(1, tier=TIER_1),
        _record(2, tier=TIER_2),
        _record(3, contact_quality="medium"),
        _record(4, validation_status="weak"),
        _record(5, duplicate=True),
        _record(6, status=LeadStatus.APPROVED.value),
    ]

    eligible = eligible_batch_approval_records(records)

    assert [record["lead"]["id"] for record in eligible] == [1]


def test_draft_builder_returns_only_approved_tier_1_records():
    records = [
        _record(1, status=LeadStatus.APPROVED.value, tier=TIER_1),
        _record(2, status=LeadStatus.NEEDS_REVIEW.value, tier=TIER_1),
        _record(3, status=LeadStatus.APPROVED.value, tier=TIER_2),
        _record(4, status=LeadStatus.APPROVED.value, tier=TIER_1, archived=True),
    ]

    drafts = draft_builder_rows(records)

    assert [draft["Lead ID"] for draft in drafts] == ["1"]
    assert drafts[0]["Suggested First Message"]
    assert "send" not in drafts[0]["Suggested First Message"].lower()


def test_review_hotkeys_are_disabled_until_explicitly_enabled():
    disabled = review_hotkey_labels(False)
    enabled = review_hotkey_labels(True)

    assert disabled["enabled"] == "false"
    assert "off" in disabled["message"].lower()
    assert enabled["enabled"] == "true"
    assert "A = Approve" in enabled["approve"]
