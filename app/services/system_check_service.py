from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import ENV_PATH, EXPORTS_DIR
from app.core.database import get_latest_research_run
from app.services.api_client import backend_health
from app.services.brave_search_service import BraveSearchService


def _check(label: str, ok: bool, message: str, *, kind: str | None = None) -> dict[str, Any]:
    if kind:
        status = kind
    else:
        status = "ready" if ok else "failed"
    return {"label": label, "ok": bool(ok), "status": status, "message": message}


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _export_folder_writable() -> bool:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="system_check_", suffix=".tmp", dir=EXPORTS_DIR, delete=False) as handle:
        path = Path(handle.name)
        handle.write(b"ok")
    path.unlink(missing_ok=True)
    return True


def run_system_check(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return a UI-safe readiness summary without changing lead/search/export records."""

    checks: list[dict[str, Any]] = []

    health = backend_health()
    checks.append(
        _check(
            "Backend",
            bool(health.get("ok")),
            "Backend is reachable." if health.get("ok") else "Backend is not reachable.",
        )
    )

    try:
        conn.execute("SELECT 1").fetchone()
        checks.append(_check("Database", True, "Local SQLite database is reachable."))
    except Exception as exc:
        checks.append(_check("Database", False, f"Database check failed: {exc}"))

    checks.append(
        _check(
            ".env",
            ENV_PATH.exists(),
            ".env file found." if ENV_PATH.exists() else ".env file not found.",
            kind="ready" if ENV_PATH.exists() else "attention",
        )
    )

    try:
        brave = BraveSearchService(conn).status()
        brave_ready = bool(brave.get("brave_enabled") and brave.get("provider_configured"))
        checks.append(
            _check(
                "Brave Search",
                brave_ready,
                "Brave is enabled and ready." if brave_ready else "Brave is disabled or missing its key.",
                kind="ready" if brave_ready else "attention",
            )
        )
        checks.append(
            _check(
                "Brave Budget",
                not bool(brave.get("run_start_blocked")),
                brave.get("monthly_warning") or "Brave request budget is available.",
                kind="failed" if brave.get("run_start_blocked") else "ready",
            )
        )
        brave_summary = brave
    except Exception as exc:
        brave_summary = {}
        checks.append(_check("Brave Search", False, f"Brave status check failed: {exc}", kind="attention"))

    checks.append(
        _check(
            "Playwright",
            _module_available("playwright"),
            "Playwright package is installed." if _module_available("playwright") else "Playwright package is missing.",
            kind="ready" if _module_available("playwright") else "attention",
        )
    )

    try:
        _export_folder_writable()
        checks.append(_check("Exports", True, "Export folder is writable."))
    except Exception as exc:
        checks.append(_check("Exports", False, f"Export folder is not writable: {exc}"))

    try:
        latest_run = get_latest_research_run(conn, include_legacy=False)
        checks.append(
            _check(
                "Run State",
                True,
                f"Latest run: {latest_run['run_id']} ({latest_run['status']})." if latest_run else "No research runs yet.",
                kind="ready" if latest_run else "attention",
            )
        )
    except Exception as exc:
        checks.append(_check("Run State", False, f"Run state check failed: {exc}"))

    try:
        for table in ("visited_domains", "searched_queries", "search_tasks", "exports"):
            conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
        checks.append(_check("Memory Tables", True, "Memory/history tables are accessible."))
    except Exception as exc:
        checks.append(_check("Memory Tables", False, f"Memory table check failed: {exc}"))

    missing = [name for name in ("pandas", "streamlit", "fastapi", "docx") if not _module_available(name)]
    checks.append(
        _check(
            "Dependencies",
            not missing,
            "Required UI/backend packages are installed." if not missing else "Missing packages: " + ", ".join(missing),
            kind="ready" if not missing else "failed",
        )
    )

    if any(item["status"] == "failed" for item in checks):
        overall = "Failed"
    elif any(item["status"] == "attention" for item in checks):
        overall = "Needs attention"
    else:
        overall = "Ready"

    return {
        "status": overall,
        "checks": checks,
        "brave": brave_summary,
        "technical_details": checks,
    }
