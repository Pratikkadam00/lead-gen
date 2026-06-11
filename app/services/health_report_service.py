from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from app.core.config import DATA_DIR, EXPORTS_DIR
from app.core.database import get_latest_research_run, get_research_run, list_logs
from app.services.brave_search_service import BraveSearchService
from app.services.decision_maker_extractor import is_valid_decision_maker_name


def _row_count(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    if row is None:
        return 0
    return int(row[0] or 0)


def _money(value: Any) -> float:
    try:
        return round(float(value or 0), 4)
    except (TypeError, ValueError):
        return 0.0


def _percent(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100, 1)


def _database_path(conn: sqlite3.Connection) -> Path | None:
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    try:
        path_value = row["file"]
    except (TypeError, KeyError, IndexError):
        path_value = row[2] if len(row) > 2 else ""
    return Path(path_value) if path_value else None


def _database_size(conn: sqlite3.Connection) -> Dict[str, Any]:
    path = _database_path(conn)
    if path and path.exists():
        size_bytes = path.stat().st_size
        return {
            "path": str(path),
            "size_bytes": size_bytes,
            "size_mb": round(size_bytes / (1024 * 1024), 2),
        }
    return {"path": str(path or ""), "size_bytes": 0, "size_mb": 0.0}


def _last_backup_timestamp() -> str:
    candidates: List[Path] = []
    for folder in (DATA_DIR, EXPORTS_DIR):
        if not folder.exists():
            continue
        for pattern in ("*backup*", "*.bak", "*.sqlite", "*.db"):
            candidates.extend(path for path in folder.glob(pattern) if path.is_file())
    if not candidates:
        return ""
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    return datetime.fromtimestamp(latest.stat().st_mtime, tz=timezone.utc).isoformat()


def _leads_by_status(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT COALESCE(NULLIF(status, ''), 'unknown') AS status, COUNT(*) AS count
        FROM leads
        GROUP BY COALESCE(NULLIF(status, ''), 'unknown')
        ORDER BY count DESC, status ASC
        """
    ).fetchall()
    return [{"status": row["status"], "count": int(row["count"] or 0)} for row in rows]


def _discovery_channel_performance(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            COALESCE(NULLIF(source_type, ''), NULLIF(source_name, ''), 'unknown') AS channel,
            COUNT(*) AS total_records,
            SUM(CASE WHEN status IN ('approved', 'needs_review') THEN 1 ELSE 0 END) AS useful_records,
            SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejected_records
        FROM leads
        GROUP BY COALESCE(NULLIF(source_type, ''), NULLIF(source_name, ''), 'unknown')
        ORDER BY total_records DESC, channel ASC
        """
    ).fetchall()
    result: List[Dict[str, Any]] = []
    for row in rows:
        total = int(row["total_records"] or 0)
        useful = int(row["useful_records"] or 0)
        result.append(
            {
                "channel": row["channel"],
                "total_records": total,
                "useful_records": useful,
                "rejected_records": int(row["rejected_records"] or 0),
                "success_rate_percent": _percent(useful, total),
            }
        )
    return result


def _email_verification_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    total = _row_count(conn, "SELECT COUNT(*) FROM leads WHERE COALESCE(public_email, '') != ''")
    deliverable = _row_count(
        conn,
        "SELECT COUNT(*) FROM leads WHERE LOWER(COALESCE(email_verification_status, '')) = 'deliverable'",
    )
    bad = _row_count(
        conn,
        """
        SELECT COUNT(*) FROM leads
        WHERE LOWER(COALESCE(email_verification_status, '')) IN ('undeliverable', 'invalid_syntax', 'no_mx')
        """,
    )
    risky = _row_count(
        conn,
        "SELECT COUNT(*) FROM leads WHERE LOWER(COALESCE(email_verification_status, '')) = 'risky_catchall'",
    )
    unknown = max(0, total - deliverable - bad - risky)
    return {
        "emails_found": total,
        "deliverable": deliverable,
        "bad": bad,
        "risky": risky,
        "unknown": unknown,
        "deliverable_percent": _percent(deliverable, total),
        "bad_percent": _percent(bad, total),
        "unknown_percent": _percent(unknown, total),
    }


def _decision_maker_coverage(conn: sqlite3.Connection) -> Dict[str, Any]:
    tier_where = """
        (
            LOWER(COALESCE(lead_tier, '')) IN ('tier 1', 'tier_1', 't1')
            OR COALESCE(icp_fit_score, 0) >= 80
        )
    """
    total_tier_1 = _row_count(conn, f"SELECT COUNT(*) FROM leads WHERE {tier_where}")
    rows = conn.execute(
        f"""
        SELECT COALESCE(NULLIF(primary_decision_maker_name, ''), NULLIF(decision_maker_name, '')) AS name
        FROM leads
        WHERE {tier_where}
        AND COALESCE(NULLIF(primary_decision_maker_name, ''), NULLIF(decision_maker_name, '')) IS NOT NULL
        """,
    ).fetchall()
    with_named = sum(1 for row in rows if is_valid_decision_maker_name(row["name"]))
    return {
        "tier_1_records": total_tier_1,
        "tier_1_with_decision_maker": with_named,
        "coverage_percent": _percent(with_named, total_tier_1),
    }


def _recent_errors(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT *
        FROM activity_logs
        WHERE LOWER(event_type || ' ' || message) LIKE '%error%'
           OR LOWER(event_type || ' ' || message) LIKE '%fail%'
           OR LOWER(event_type || ' ' || message) LIKE '%timeout%'
        ORDER BY created_at DESC, id DESC
        LIMIT 10
        """
    ).fetchall()
    if not rows:
        return list_logs(conn, limit=10)
    return [dict(row) for row in rows]


def generate_full_health_report(conn: sqlite3.Connection, run_id: int | None = None) -> Dict[str, Any]:
    """Build a read-only operational health report for the React dashboard."""

    latest_run = get_latest_research_run(conn, include_legacy=False)
    selected_run = get_research_run(conn, run_id) if run_id else latest_run
    selected_run_id = int(selected_run["run_id"]) if selected_run and selected_run.get("run_id") else None
    brave = BraveSearchService(conn).status(run_id=selected_run_id)
    leads_by_status = _leads_by_status(conn)
    total_leads = sum(item["count"] for item in leads_by_status)
    error_rows = _recent_errors(conn)
    email_stats = _email_verification_stats(conn)
    decision_maker = _decision_maker_coverage(conn)
    channel_performance = _discovery_channel_performance(conn)
    db_size = _database_size(conn)
    failure_count = len(error_rows)

    if brave.get("run_start_blocked") or failure_count >= 10:
        status = "Needs attention"
    elif total_leads == 0:
        status = "Needs data"
    else:
        status = "Ready"

    return {
        "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "backend": {"status": "ok", "mode": "local"},
        "selected_run": dict(selected_run) if selected_run else {},
        "brave_usage": {
            "enabled": bool(brave.get("brave_enabled")),
            "requests_today": int(brave.get("requests_used_today") or 0),
            "cost_today": _money(brave.get("estimated_cost_today")),
            "requests_this_month": int(brave.get("requests_used_this_month") or 0),
            "cost_this_month": _money(brave.get("estimated_cost_this_month")),
            "requests_in_run": int(brave.get("requests_used_in_run") or 0),
            "cost_in_run": _money(brave.get("estimated_cost_in_run")),
            "monthly_budget_usd": _money(brave.get("monthly_budget_usd")),
            "monthly_warning": brave.get("monthly_warning") or "",
            "run_start_blocked": bool(brave.get("run_start_blocked")),
        },
        "lead_status_counts": leads_by_status,
        "total_leads": total_leads,
        "discovery_channel_performance": channel_performance,
        "email_verification": email_stats,
        "decision_maker_coverage": decision_maker,
        "recent_errors": error_rows,
        "database": {
            **db_size,
            "last_backup_at": _last_backup_timestamp(),
        },
    }
