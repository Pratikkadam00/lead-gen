from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Iterable, Sequence

from app.core.database import (
    get_full_lead_records,
    get_latest_research_run,
    get_leads_for_export,
    get_research_run,
    get_run_checkpoint,
    get_run_progress,
)
from app.models.lead import LeadStatus


EXPORT_SCOPE_LABELS = {
    "current_run_only": "Export this run only",
    "never_exported_only": "Export records never exported before",
    "updated_since_last_export": "Export records updated since last export",
    "selected_leads_only": "Export only selected records",
    "all_approved_reexport": "Re-export all approved records",
}

EXPORT_SCOPE_EXPLANATIONS = {
    "current_run_only": "Exports only records created or updated in the selected run.",
    "never_exported_only": "Exports qualified records that have never been exported in any previous file.",
    "updated_since_last_export": "Exports records that were exported before but improved later.",
    "selected_leads_only": "Exports only the rows you manually selected.",
    "all_approved_reexport": "Exports old approved records again. Use this only if you intentionally want duplicates across export files.",
}

RUN_RECORDS_HELP_TEXT = (
    "Your records are saved locally in SQLite under this Run ID. You can find them in: "
    "Leads tab: all saved records; Review tab: records needing action; Exports tab: export records from this run; "
    "Memory tab: history, duplicates, skipped records, and previous runs."
)

RUN_SAVED_NEXT_ACTION = "Go to Review tab, approve useful records, then export using 'Export this run only'."


def resolve_run_selection(conn: sqlite3.Connection, mode: str, specific_run_id: int | None = None) -> int | None:
    if mode == "All Runs":
        return None
    if mode == "Specific Run ID":
        return specific_run_id
    latest = get_latest_research_run(conn, include_legacy=False)
    return int(latest["run_id"]) if latest else None


def record_belongs_to_run(lead: dict, run_id: int | None) -> bool:
    if run_id is None:
        return True
    run_value = int(run_id)
    return run_value in {
        int(lead.get("first_seen_run_id") or 0),
        int(lead.get("last_seen_run_id") or 0),
        int(lead.get("current_run_id") or 0),
    }


def filter_records_by_run(records: Iterable[dict], run_id: int | None) -> list[dict]:
    return [record for record in records if record_belongs_to_run(record.get("lead", {}), run_id)]


def _run_item_lead_map(conn: sqlite3.Connection, run_id: int | None) -> dict[int, dict]:
    if not run_id:
        return {}
    rows = conn.execute(
        """
        SELECT lead_id, status, notes, normalized_domain, source_url, updated_at
        FROM research_run_items
        WHERE run_id = ?
          AND lead_id IS NOT NULL
        ORDER BY updated_at DESC
        """,
        (int(run_id),),
    ).fetchall()
    item_map: dict[int, dict] = {}
    for row in rows:
        data = dict(row)
        lead_id = int(data.get("lead_id") or 0)
        if lead_id and lead_id not in item_map:
            item_map[lead_id] = data
    return item_map


def records_for_run(conn: sqlite3.Connection, run_id: int | None) -> list[dict]:
    """Return records visible for a run, including saved records reused through memory.

    Reused/cooldown records are intentionally not always written back onto the
    lead's current_run_id because that could affect fresh-only export behavior.
    The run item checkpoint is therefore the source of truth for showing them in
    the operator's current-run results table.
    """

    records = get_full_lead_records(conn)
    if run_id is None:
        return records
    item_map = _run_item_lead_map(conn, int(run_id))
    visible: list[dict] = []
    seen_ids: set[int] = set()
    for record in records:
        lead = record.get("lead", {})
        lead_id = int(lead.get("id") or 0)
        item = item_map.get(lead_id)
        if not record_belongs_to_run(lead, run_id) and not item:
            continue
        copy = dict(record)
        if item:
            copy["result_status"] = item.get("status")
            copy["run_item_status"] = item.get("status")
            copy["run_item_notes"] = item.get("notes") or ""
            if item.get("status") == "existing_record_reused":
                copy["reuse_reason"] = item.get("notes") or "Existing saved record reused. Reprocessing skipped to save budget."
        visible.append(copy)
        if lead_id:
            seen_ids.add(lead_id)
    return visible


def freshness_label(lead: dict, selected_run_id: int | None = None, result_status: str | None = None) -> str:
    if lead.get("is_archived") in {True, 1, "1", "true"} or lead.get("export_status") == "archived":
        return "Not exportable"
    if lead.get("export_status") == "do_not_export":
        return "Not exportable"
    if lead.get("status") == LeadStatus.REJECTED.value:
        return "Not exportable"
    if lead.get("is_duplicate_of"):
        return "Duplicate merged"
    stale_label = str(lead.get("stale_lead_label") or "")
    if "stale" in stale_label.lower() or "re-research" in stale_label.lower():
        return "Stale, recheck"
    if result_status in {"existing_record_reused", "existing_lead_reused"}:
        return "Existing record reused"
    if selected_run_id:
        run_id = int(selected_run_id)
        first_seen = int(lead.get("first_seen_run_id") or 0)
        last_seen = int(lead.get("last_seen_run_id") or lead.get("current_run_id") or 0)
        current_run = int(lead.get("current_run_id") or 0)
        if first_seen == run_id:
            return "New in this run"
        if lead.get("updated_since_last_export") in {True, 1, "1", "true"} and run_id in {last_seen, current_run}:
            return "Updated in this run"
        if run_id in {last_seen, current_run} and first_seen != run_id:
            return "Existing record reused"
    if lead.get("updated_since_last_export") in {True, 1, "1", "true"}:
        return "Updated in this run"
    if lead.get("export_status") == "exported" or lead.get("last_exported_at"):
        return "Already exported before"
    if lead.get("status") == LeadStatus.NEEDS_REVIEW.value:
        return "Needs review"
    return "Not exportable"


def build_current_run_summary(conn: sqlite3.Connection, run_id: int | None) -> dict:
    if not run_id:
        return {
            "run_id": "",
            "run_name": "",
            "status": "No run selected",
            "note": "Select or create a run to see where records are saved.",
        }
    run = get_research_run(conn, int(run_id)) or {}
    progress = get_run_progress(conn, int(run_id))
    checkpoint = get_run_checkpoint(conn, int(run_id)) or {}
    records = records_for_run(conn, int(run_id))
    leads = [record.get("lead", {}) for record in records]
    try:
        export_ready = len(get_leads_for_export(conn, export_scope="current_run_only", selected_run_id=int(run_id)))
    except Exception:
        export_ready = 0
    new_records = [lead for lead in leads if int(lead.get("first_seen_run_id") or 0) == int(run_id)]
    reused_records = [
        record
        for record in records
        for lead in [record.get("lead", {})]
        if record.get("result_status") in {"existing_record_reused", "existing_lead_reused"}
        or (
            int(lead.get("first_seen_run_id") or 0) != int(run_id)
            and int(lead.get("last_seen_run_id") or lead.get("current_run_id") or 0) == int(run_id)
        )
    ]
    rejected_records = [lead for lead in leads if lead.get("status") == LeadStatus.REJECTED.value]
    needs_review_records = [lead for lead in leads if lead.get("status") == LeadStatus.NEEDS_REVIEW.value]
    duplicate_skipped = (
        progress.get("duplicates_skipped")
        or checkpoint.get("duplicate_records_skipped")
        or run.get("total_duplicates")
        or 0
    )
    return {
        "run_id": int(run_id),
        "run_name": run.get("run_name") or "",
        "country": run.get("country") or "",
        "city": run.get("city") or "",
        "niche": run.get("niche") or "",
        "target_type": run.get("target_type") or "",
        "status": run.get("status") or progress.get("run_status") or "",
        "started_at": run.get("started_at") or "",
        "completed_at": run.get("completed_at") or "",
        "new_records_saved": len(new_records),
        "existing_records_reused": len(reused_records),
        "duplicate_records_skipped": int(duplicate_skipped or 0),
        "rejected_records": len(rejected_records),
        "needs_review_records": len(needs_review_records),
        "export_ready_records": export_ready,
        "last_checkpoint_time": checkpoint.get("updated_at") or "",
        "records_saved": len(new_records) + len(reused_records),
        "note": "Records from this run are saved in the local database and linked to this Run ID.",
    }


def build_run_saved_confirmation(summary: dict) -> dict:
    return {
        "title": "Run Saved Successfully",
        "run_id": summary.get("run_id"),
        "records_saved": summary.get("records_saved", 0),
        "records_ready_for_review": summary.get("needs_review_records", 0),
        "export_ready_records": summary.get("export_ready_records", 0),
        "suggested_next_action": RUN_SAVED_NEXT_ACTION,
    }


def candidate_records_for_export_scope(
    conn: sqlite3.Connection,
    export_scope: str,
    selected_run_id: int | None = None,
    selected_lead_ids: Sequence[int] | None = None,
) -> list[dict]:
    records = get_full_lead_records(conn)
    if export_scope == "current_run_only":
        return filter_records_by_run(records, selected_run_id)
    if export_scope == "selected_leads_only":
        selected = {int(lead_id) for lead_id in selected_lead_ids or []}
        return [record for record in records if int(record.get("lead", {}).get("id") or 0) in selected]
    return records


def build_export_preview_summary(
    candidate_records: Iterable[dict],
    selected_records: Iterable[dict],
    selected_run_id: int | None = None,
) -> dict:
    candidates = list(candidate_records)
    selected = list(selected_records)
    selected_ids = {int(record.get("lead", {}).get("id") or 0) for record in selected}
    candidate_leads = [record.get("lead", {}) for record in candidates]
    selected_leads = [record.get("lead", {}) for record in selected]
    skipped = [lead for lead in candidate_leads if int(lead.get("id") or 0) not in selected_ids]
    return {
        "selected_run_id": selected_run_id or "",
        "total_records_selected": len(selected),
        "new_records": sum(1 for lead in selected_leads if freshness_label(lead, selected_run_id) == "New in this run"),
        "existing_reused_records": sum(1 for lead in selected_leads if freshness_label(lead, selected_run_id) == "Existing record reused"),
        "updated_records": sum(1 for lead in selected_leads if freshness_label(lead, selected_run_id) == "Updated in this run"),
        "already_exported_records_skipped": sum(1 for lead in skipped if lead.get("export_status") == "exported" or lead.get("last_exported_at")),
        "rejected_records_skipped": sum(1 for lead in skipped if lead.get("status") == LeadStatus.REJECTED.value),
        "duplicate_child_rows_skipped": sum(1 for lead in skipped if bool(lead.get("is_duplicate_of"))),
        "archived_do_not_export_skipped": sum(
            1
            for lead in skipped
            if lead.get("is_archived") in {True, 1, "1", "true"}
            or lead.get("export_status") in {"archived", "do_not_export"}
        ),
        "deliverable_email_records": sum(
            1 for lead in selected_leads if str(lead.get("email_verification_status") or "").lower() == "deliverable"
        ),
        "already_contacted_records_skipped": sum(
            1 for lead in skipped if str(lead.get("contact_status") or "not_contacted") != "not_contacted"
        ),
    }


def export_scope_includes_old_records(export_scope: str) -> bool:
    return export_scope in {
        "never_exported_only",
        "updated_since_last_export",
        "selected_leads_only",
        "all_approved_reexport",
    }


def export_scope_includes_previously_exported(export_scope: str, allow_reexport: bool = False) -> bool:
    return export_scope == "all_approved_reexport" or (export_scope == "selected_leads_only" and allow_reexport)


def safe_slug(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "", str(value or "").strip())
    return text or "All"


def build_run_export_filename(prefix: str, run: dict | None, run_id: int | None, date_str: str | None = None) -> str:
    date_value = date_str or datetime.now().strftime("%Y-%m-%d")
    run_data = run or {}
    country = safe_slug(run_data.get("country") or "All")
    city = safe_slug(run_data.get("city") or "All")
    return f"{prefix}_run_{run_id or 'none'}_{country}_{city}_{date_value}"
