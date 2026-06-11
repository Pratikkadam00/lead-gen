from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List

from app.core.database import get_full_lead_records, get_lead, init_db, utc_now


OUTREACH_STATUSES = {
    "not_contacted",
    "contacted",
    "replied_interested",
    "replied_not_interested",
    "meeting_booked",
    "meeting_done",
    "closed_won",
    "closed_lost",
    "dead",
}

CONTACT_CHANNELS = {"email", "whatsapp", "phone", "linkedin", "other", "multiple"}
CONTACTED_OR_LATER = OUTREACH_STATUSES - {"not_contacted"}


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _append_note(existing: str | None, note: str | None, *, prefix: str) -> str:
    clean_note = str(note or "").strip()
    if not clean_note:
        return str(existing or "")
    line = f"{utc_now()} - {prefix}: {clean_note}"
    return "\n".join(part for part in [str(existing or "").strip(), line] if part)


def _plain_lead_row(record: Dict[str, Any]) -> Dict[str, Any]:
    lead = record.get("lead", {})
    last_contacted = _parse_datetime(lead.get("last_contacted_at"))
    days_since = ""
    if last_contacted:
        days_since = max(0, (datetime.now(timezone.utc) - last_contacted).days)
    return {
        "lead_id": lead.get("id"),
        "company": lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "",
        "website": lead.get("official_website") or lead.get("website") or "",
        "location": " / ".join(str(lead.get(key) or "") for key in ("country", "city") if lead.get(key)),
        "contact_status": lead.get("contact_status") or "not_contacted",
        "contact_channel_used": lead.get("contact_channel_used") or "",
        "first_contacted_at": lead.get("first_contacted_at") or "",
        "last_contacted_at": lead.get("last_contacted_at") or "",
        "last_reply_at": lead.get("last_reply_at") or "",
        "next_follow_up_at": lead.get("next_follow_up_at") or "",
        "outreach_count": int(lead.get("outreach_count") or 0),
        "outreach_notes": lead.get("outreach_notes") or "",
        "days_since_contact": days_since,
    }


class OutreachTrackerService:
    """Manual CRM-lite tracking for leads.

    This service records operator notes and status only. It never sends email,
    WhatsApp, forms, DMs, or any other outreach.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        init_db(conn)

    def _require_lead(self, lead_id: int) -> Dict[str, Any]:
        lead = get_lead(self.conn, int(lead_id))
        if not lead:
            raise ValueError(f"Lead {lead_id} was not found.")
        return lead

    def log_contact(self, lead_id: int, channel: str, notes: str = "") -> Dict[str, Any]:
        lead = self._require_lead(lead_id)
        clean_channel = (channel or "").strip().lower() or "other"
        if clean_channel not in CONTACT_CHANNELS:
            raise ValueError("Unsupported contact channel.")
        previous_channel = str(lead.get("contact_channel_used") or "").strip().lower()
        channel_to_store = clean_channel
        if previous_channel and previous_channel != clean_channel:
            channel_to_store = "multiple"
        now = utc_now()
        self.conn.execute(
            """
            UPDATE leads
            SET contact_status = ?,
                first_contacted_at = COALESCE(first_contacted_at, ?),
                last_contacted_at = ?,
                contact_channel_used = ?,
                outreach_count = COALESCE(outreach_count, 0) + 1,
                outreach_notes = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                "contacted",
                now,
                now,
                channel_to_store,
                _append_note(lead.get("outreach_notes"), notes, prefix=f"Contact logged via {clean_channel}"),
                now,
                int(lead_id),
            ),
        )
        self.conn.commit()
        return get_lead(self.conn, int(lead_id)) or {}

    def log_reply(self, lead_id: int, interested: bool, notes: str = "") -> Dict[str, Any]:
        lead = self._require_lead(lead_id)
        status = "replied_interested" if bool(interested) else "replied_not_interested"
        now = utc_now()
        self.conn.execute(
            """
            UPDATE leads
            SET contact_status = ?,
                last_reply_at = ?,
                outreach_notes = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                now,
                _append_note(lead.get("outreach_notes"), notes, prefix="Reply logged"),
                now,
                int(lead_id),
            ),
        )
        self.conn.commit()
        return get_lead(self.conn, int(lead_id)) or {}

    def set_next_follow_up(self, lead_id: int, date: str, notes: str = "") -> Dict[str, Any]:
        lead = self._require_lead(lead_id)
        parsed = _parse_datetime(date)
        if parsed is None:
            try:
                parsed = datetime.fromisoformat(str(date)).replace(tzinfo=timezone.utc)
            except ValueError as exc:
                raise ValueError("Follow-up date must be an ISO date or datetime.") from exc
        value = parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()
        now = utc_now()
        self.conn.execute(
            """
            UPDATE leads
            SET next_follow_up_at = ?,
                outreach_notes = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                value,
                _append_note(lead.get("outreach_notes"), notes, prefix="Follow-up set"),
                now,
                int(lead_id),
            ),
        )
        self.conn.commit()
        return get_lead(self.conn, int(lead_id)) or {}

    def update_status(self, lead_id: int, new_status: str, notes: str = "") -> Dict[str, Any]:
        lead = self._require_lead(lead_id)
        clean_status = (new_status or "").strip().lower()
        if clean_status not in OUTREACH_STATUSES:
            raise ValueError("Unsupported outreach status.")
        now = utc_now()
        self.conn.execute(
            """
            UPDATE leads
            SET contact_status = ?,
                outreach_notes = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                clean_status,
                _append_note(lead.get("outreach_notes"), notes, prefix=f"Status changed to {clean_status}"),
                now,
                int(lead_id),
            ),
        )
        self.conn.commit()
        return get_lead(self.conn, int(lead_id)) or {}

    def _active_records(self) -> List[Dict[str, Any]]:
        records = get_full_lead_records(self.conn)
        return [
            record
            for record in records
            if record.get("lead", {}).get("is_archived") not in {True, 1, "1", "true"}
            and record.get("lead", {}).get("export_status") != "do_not_export"
            and not record.get("lead", {}).get("is_duplicate_of")
        ]

    def get_pipeline_summary(self) -> Dict[str, Any]:
        records = self._active_records()
        counts = {status: 0 for status in OUTREACH_STATUSES}
        for record in records:
            status = record.get("lead", {}).get("contact_status") or "not_contacted"
            counts[status if status in counts else "not_contacted"] += 1
        grouped = {
            "not_contacted": [_plain_lead_row(record) for record in records if (record.get("lead", {}).get("contact_status") or "not_contacted") == "not_contacted"],
            "contacted": [_plain_lead_row(record) for record in records if (record.get("lead", {}).get("contact_status") or "") == "contacted"],
            "replied": [
                _plain_lead_row(record)
                for record in records
                if (record.get("lead", {}).get("contact_status") or "") in {"replied_interested", "replied_not_interested"}
            ],
            "meetings": [
                _plain_lead_row(record)
                for record in records
                if (record.get("lead", {}).get("contact_status") or "") in {"meeting_booked", "meeting_done"}
            ],
            "closed": [
                _plain_lead_row(record)
                for record in records
                if (record.get("lead", {}).get("contact_status") or "") in {"closed_won", "closed_lost", "dead"}
            ],
        }
        return {"total": len(records), "counts": counts, "groups": grouped}

    def get_due_follow_ups(self, within_days: int = 7) -> List[Dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) + timedelta(days=max(0, int(within_days)))
        rows: List[Dict[str, Any]] = []
        for record in self._active_records():
            lead = record.get("lead", {})
            follow_up = _parse_datetime(lead.get("next_follow_up_at"))
            if not follow_up or follow_up > cutoff:
                continue
            if (lead.get("contact_status") or "not_contacted") in {"closed_won", "closed_lost", "dead"}:
                continue
            rows.append(_plain_lead_row(record))
        rows.sort(key=lambda row: str(row.get("next_follow_up_at") or ""))
        return rows

    def get_recently_contacted(self, days: int = 14) -> List[Dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, int(days)))
        rows: List[Dict[str, Any]] = []
        for record in self._active_records():
            last_contacted = _parse_datetime(record.get("lead", {}).get("last_contacted_at"))
            if last_contacted and last_contacted >= cutoff:
                rows.append(_plain_lead_row(record))
        rows.sort(key=lambda row: str(row.get("last_contacted_at") or ""), reverse=True)
        return rows

    def get_stale_no_reply(self, days: int = 14) -> List[Dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, int(days)))
        rows: List[Dict[str, Any]] = []
        for record in self._active_records():
            lead = record.get("lead", {})
            if (lead.get("contact_status") or "") != "contacted":
                continue
            last_contacted = _parse_datetime(lead.get("last_contacted_at"))
            if last_contacted and last_contacted <= cutoff and not lead.get("last_reply_at"):
                rows.append(_plain_lead_row(record))
        rows.sort(key=lambda row: str(row.get("last_contacted_at") or ""))
        return rows


def is_not_contacted_for_export(lead: Dict[str, Any]) -> bool:
    return (lead.get("contact_status") or "not_contacted") == "not_contacted"


def contacted_or_later_statuses() -> Iterable[str]:
    return CONTACTED_OR_LATER
