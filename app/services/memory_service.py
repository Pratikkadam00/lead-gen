from __future__ import annotations

import sqlite3
from typing import Any, Dict, Iterable, List

from app.core.database import init_db, row_to_dict, update_lead_fields
from app.core.logger import utc_now


MemoryFilters = Dict[str, Any]


def get_memory_snapshot(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> Dict[str, List[Dict[str, Any]]]:
    """Return dashboard-ready memory/history tables from existing persistence only."""

    init_db(conn)
    filters = filters or {}
    return {
        "researched_domains": list_researched_domains(conn, filters),
        "search_task_history": list_search_task_history(conn, filters),
        "export_history": list_export_history(conn, filters),
        "duplicate_merge_history": list_duplicate_merge_history(conn, filters),
        "skipped_records": list_skipped_records(conn, filters),
    }


def list_researched_domains(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> List[Dict[str, Any]]:
    filters = filters or {}
    rows = conn.execute(
        """
        SELECT
            vd.domain_id,
            vd.normalized_domain,
            vd.first_seen_run_id,
            vd.last_seen_run_id,
            vd.last_visited_at,
            vd.total_visits,
            vd.last_status,
            vd.lead_id,
            vd.rejection_reason,
            vd.cooldown_until,
            vd.cooldown_type,
            vd.cooldown_reason,
            vd.last_quality_status,
            vd.last_canonical_lead_id,
            vd.source_type,
            vd.notes,
            rr.country,
            rr.city,
            l.status AS lead_status,
            l.export_status,
            l.is_archived,
            l.is_duplicate_of,
            l.canonical_lead_id
        FROM visited_domains vd
        LEFT JOIN research_runs rr ON rr.run_id = vd.last_seen_run_id
        LEFT JOIN leads l ON l.id = vd.lead_id
        ORDER BY vd.last_visited_at DESC, vd.domain_id DESC
        """
    ).fetchall()
    records = []
    for row in rows:
        item = row_to_dict(row)
        output = {
            "domain": item.get("normalized_domain"),
            "first_seen_run_id": item.get("first_seen_run_id"),
            "last_seen_run_id": item.get("last_seen_run_id"),
            "last_visited_at": item.get("last_visited_at"),
            "total_visits": item.get("total_visits"),
            "last_status": item.get("last_status"),
            "lead_id": item.get("lead_id"),
            "rejection_reason": item.get("rejection_reason"),
            "cooldown_until": item.get("cooldown_until"),
            "cooldown_type": item.get("cooldown_type"),
            "cooldown_reason": item.get("cooldown_reason"),
            "last_quality_status": item.get("last_quality_status"),
            "last_canonical_lead_id": item.get("last_canonical_lead_id"),
            "source_type": item.get("source_type") or "search",
            "notes": item.get("notes"),
            "_domain_id": item.get("domain_id"),
            "_country": item.get("country"),
            "_city": item.get("city"),
            "_status": item.get("lead_status") or item.get("last_status"),
            "_export_status": item.get("export_status"),
            "_is_archived": item.get("is_archived"),
            "_is_duplicate": bool(item.get("is_duplicate_of") or item.get("canonical_lead_id")),
        }
        if _matches_filters(output, filters, run_keys=("first_seen_run_id", "last_seen_run_id")):
            records.append(output)
    return records


def list_search_task_history(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> List[Dict[str, Any]]:
    filters = filters or {}
    records: List[Dict[str, Any]] = []
    task_rows = conn.execute(
        """
        SELECT
            st.task_id,
            st.final_query,
            st.country,
            st.state_region,
            st.city,
            st.target_type,
            st.run_id,
            st.status,
            st.quality_score,
            st.verified_leads_found,
            st.duplicate_count,
            st.rejected_count,
            st.timeout_count,
            st.last_error,
            st.cooldown_until
        FROM search_tasks st
        ORDER BY st.created_at DESC, st.task_id DESC
        """
    ).fetchall()
    for row in task_rows:
        item = row_to_dict(row)
        output = {
            "task/query label": item.get("final_query"),
            "country": item.get("country"),
            "state/region": item.get("state_region"),
            "city": item.get("city"),
            "target type": item.get("target_type"),
            "run_id": item.get("run_id"),
            "status": item.get("status"),
            "quality_score": item.get("quality_score"),
            "useful records found": item.get("verified_leads_found") or 0,
            "duplicate count": item.get("duplicate_count") or 0,
            "rejected count": item.get("rejected_count") or 0,
            "failure count": int(item.get("timeout_count") or 0) + (1 if item.get("status") == "failed" else 0),
            "cooldown_until": item.get("cooldown_until"),
            "_history_type": "task",
            "_history_id": item.get("task_id"),
            "_last_error": item.get("last_error"),
        }
        if _matches_filters(output, filters):
            records.append(output)

    query_rows = conn.execute(
        """
        SELECT
            query_id,
            raw_query,
            country,
            state_region,
            city,
            target_type,
            run_id,
            result_count,
            useful_leads_found,
            duplicate_count,
            rejected_count,
            timeout_count,
            quality_score,
            cooldown_until
        FROM searched_queries
        ORDER BY searched_at DESC, query_id DESC
        """
    ).fetchall()
    for row in query_rows:
        item = row_to_dict(row)
        output = {
            "task/query label": item.get("raw_query"),
            "country": item.get("country"),
            "state/region": item.get("state_region"),
            "city": item.get("city"),
            "target type": item.get("target_type"),
            "run_id": item.get("run_id"),
            "status": "searched",
            "quality_score": item.get("quality_score"),
            "useful records found": item.get("useful_leads_found") or 0,
            "duplicate count": item.get("duplicate_count") or 0,
            "rejected count": item.get("rejected_count") or 0,
            "failure count": item.get("timeout_count") or 0,
            "cooldown_until": item.get("cooldown_until"),
            "_history_type": "query",
            "_history_id": item.get("query_id"),
        }
        if _matches_filters(output, filters):
            records.append(output)
    return records


def list_export_history(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> List[Dict[str, Any]]:
    filters = filters or {}
    rows = conn.execute(
        """
        SELECT
            export_id,
            run_id,
            export_scope,
            file_path,
            total_exported,
            includes_previously_exported,
            created_at
        FROM exports
        ORDER BY created_at DESC, export_id DESC
        """
    ).fetchall()
    records = []
    for row in rows:
        item = row_to_dict(row)
        output = {
            "export_id": item.get("export_id"),
            "run_id": item.get("run_id"),
            "export_scope": item.get("export_scope"),
            "file_path": item.get("file_path"),
            "total_exported": item.get("total_exported"),
            "includes_previously_exported": item.get("includes_previously_exported"),
            "created_at": item.get("created_at"),
            "_status": item.get("export_scope"),
        }
        if _matches_filters(output, filters, allow_missing_location=True):
            records.append(output)
    return records


def list_duplicate_merge_history(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> List[Dict[str, Any]]:
    filters = filters or {}
    rows = conn.execute(
        """
        SELECT
            l.id,
            l.canonical_lead_id,
            l.merged_from_lead_ids,
            l.clean_company_name,
            l.business_name,
            l.normalized_domain,
            l.merge_notes,
            l.quality_recalculated_at,
            l.status,
            l.export_status,
            l.is_archived,
            l.is_duplicate_of,
            l.first_seen_run_id,
            l.last_seen_run_id,
            l.current_run_id,
            l.country,
            l.city
        FROM leads l
        WHERE l.is_duplicate_of IS NOT NULL
           OR l.canonical_lead_id IS NOT NULL
           OR (l.merge_notes IS NOT NULL AND l.merge_notes != '')
           OR (l.merged_from_lead_ids IS NOT NULL AND l.merged_from_lead_ids NOT IN ('', '[]'))
        ORDER BY COALESCE(l.quality_recalculated_at, l.updated_at) DESC, l.id DESC
        """
    ).fetchall()
    records = []
    for row in rows:
        item = row_to_dict(row)
        output = {
            "canonical_lead_id": item.get("canonical_lead_id") or item.get("is_duplicate_of") or item.get("id"),
            "merged_from": _format_list(item.get("merged_from_lead_ids")) or str(item.get("is_duplicate_of") or ""),
            "clean company name": item.get("clean_company_name") or item.get("business_name"),
            "domain": item.get("normalized_domain"),
            "merge notes": item.get("merge_notes"),
            "quality recalculated at": item.get("quality_recalculated_at"),
            "current status": item.get("status"),
            "_lead_id": item.get("id"),
            "_run_id": item.get("current_run_id") or item.get("last_seen_run_id") or item.get("first_seen_run_id"),
            "_country": item.get("country"),
            "_city": item.get("city"),
            "_status": item.get("status"),
            "_export_status": item.get("export_status"),
            "_is_archived": item.get("is_archived"),
            "_is_duplicate": True,
        }
        if _matches_filters(output, filters, run_keys=("_run_id",)):
            records.append(output)
    return records


def list_skipped_records(conn: sqlite3.Connection, filters: MemoryFilters | None = None) -> List[Dict[str, Any]]:
    filters = filters or {}
    rows = conn.execute(
        """
        SELECT
            rri.item_key,
            rri.normalized_domain,
            rri.run_id,
            rri.status,
            rri.notes,
            rri.last_error,
            rri.updated_at,
            rr.country,
            rr.city,
            l.clean_company_name,
            l.business_name,
            l.export_status,
            l.is_archived,
            l.is_duplicate_of,
            l.canonical_lead_id
        FROM research_run_items rri
        LEFT JOIN research_runs rr ON rr.run_id = rri.run_id
        LEFT JOIN leads l ON l.id = rri.lead_id
        WHERE rri.status LIKE 'skipped%'
           OR rri.status IN ('failed', 'partial')
        ORDER BY rri.updated_at DESC, rri.item_id DESC
        """
    ).fetchall()
    records = []
    for row in rows:
        item = row_to_dict(row)
        output = {
            "item key/domain/company": item.get("clean_company_name")
            or item.get("business_name")
            or item.get("normalized_domain")
            or item.get("item_key"),
            "run_id": item.get("run_id"),
            "skip reason": item.get("notes") or item.get("last_error") or item.get("status"),
            "status": item.get("status"),
            "timestamp": item.get("updated_at"),
            "_country": item.get("country"),
            "_city": item.get("city"),
            "_export_status": item.get("export_status"),
            "_is_archived": item.get("is_archived"),
            "_is_duplicate": bool(item.get("is_duplicate_of") or item.get("canonical_lead_id")),
        }
        if _matches_filters(output, filters):
            records.append(output)
    return records


def clear_memory_cooldown(conn: sqlite3.Connection, memory_type: str, identifier: Any) -> None:
    init_db(conn)
    memory_type = str(memory_type or "").lower()
    if memory_type == "domain":
        conn.execute(
            "UPDATE visited_domains SET cooldown_until = NULL WHERE normalized_domain = ? OR domain_id = ?",
            (str(identifier), _safe_int(identifier)),
        )
    elif memory_type == "task":
        conn.execute("UPDATE search_tasks SET cooldown_until = NULL WHERE task_id = ?", (_safe_int(identifier),))
    elif memory_type == "query":
        conn.execute("UPDATE searched_queries SET cooldown_until = NULL WHERE query_id = ?", (_safe_int(identifier),))
    else:
        raise ValueError(f"Unsupported cooldown memory type: {memory_type}")
    conn.commit()


def set_lead_archive_status(conn: sqlite3.Connection, lead_id: int, archived: bool) -> None:
    update_lead_fields(
        conn,
        int(lead_id),
        {
            "is_archived": bool(archived),
            "export_status": "archived" if archived else "never_exported",
            "notes": "Archived from Memory page." if archived else "Unarchived from Memory page.",
        },
    )


def set_lead_do_not_export_status(conn: sqlite3.Connection, lead_id: int, enabled: bool) -> None:
    update_lead_fields(
        conn,
        int(lead_id),
        {
            "export_status": "do_not_export" if enabled else "never_exported",
            "notes": "Marked do_not_export from Memory page." if enabled else "Removed do_not_export from Memory page.",
        },
    )


def _matches_filters(
    row: Dict[str, Any],
    filters: MemoryFilters,
    *,
    run_keys: Iterable[str] = ("run_id",),
    allow_missing_location: bool = False,
) -> bool:
    run_id = filters.get("run_id")
    if run_id not in (None, "", 0, "0", "All"):
        allowed_runs = {str(row.get(key) or "") for key in run_keys}
        if str(run_id) not in allowed_runs:
            return False
    for filter_key, row_key in [("country", "country"), ("city", "city")]:
        expected = str(filters.get(filter_key) or "").strip().lower()
        if not expected:
            continue
        actual = str(row.get(row_key) or row.get(f"_{filter_key}") or "").strip().lower()
        if not actual and allow_missing_location:
            continue
        if expected not in actual:
            return False
    status = str(filters.get("status") or "").strip().lower()
    if status and status != "all":
        actual_status = str(row.get("status") or row.get("last_status") or row.get("current status") or row.get("_status") or "").lower()
        if status not in actual_status:
            return False
    exported = str(filters.get("exported") or "all").strip().lower()
    export_status = str(row.get("export_status") or row.get("_export_status") or "").lower()
    if exported == "exported" and export_status != "exported":
        return False
    if exported == "not_exported" and export_status == "exported":
        return False
    duplicate = str(filters.get("duplicate") or "all").strip().lower()
    if duplicate == "merged_only" and not row.get("_is_duplicate"):
        return False
    if duplicate == "non_duplicates" and row.get("_is_duplicate"):
        return False
    cooldown = str(filters.get("cooldown") or "all").strip().lower()
    has_cooldown = bool(row.get("cooldown_until"))
    if cooldown == "on_cooldown" and not has_cooldown:
        return False
    if cooldown == "no_cooldown" and has_cooldown:
        return False
    if cooldown == "permanent_skip" and str(row.get("cooldown_type") or "").lower() != "permanent_skip":
        return False
    return True


def _format_list(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value or "")


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
