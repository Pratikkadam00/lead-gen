from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, Dict, List

from app.core.database import init_db


@dataclass(frozen=True)
class DatabaseCapabilityReport:
    engine: str
    intended_use: str
    concurrency_model: str
    migration_style: str
    json_storage: str
    foreign_keys_enabled: bool
    table_count: int
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def get_database_capability_report(conn: sqlite3.Connection) -> Dict[str, Any]:
    init_db(conn)
    foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()
    table_count = conn.execute(
        "SELECT COUNT(*) AS count FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()
    report = DatabaseCapabilityReport(
        engine="sqlite",
        intended_use="local single-operator CRM/data-quality workspace",
        concurrency_model="single local writer with lightweight read access",
        migration_style="idempotent init_db() plus ALTER TABLE column backfills",
        json_storage="JSON encoded into TEXT columns where needed",
        foreign_keys_enabled=bool(foreign_keys and int(foreign_keys[0] or 0) == 1),
        table_count=int(table_count["count"] if isinstance(table_count, sqlite3.Row) else table_count[0]),
        notes=[
            "SQLite remains the active database for this phase.",
            "Repository wrappers isolate common persistence operations before any future PostgreSQL work.",
            "Future PostgreSQL work should replace repository implementations, not business logic.",
        ],
    )
    return report.to_dict()


def postgres_migration_checklist() -> List[str]:
    return [
        "Keep SQLite as the source of truth until repository coverage is complete.",
        "Add PostgreSQL connection/config behind the repository interfaces.",
        "Replace sqlite-specific PRAGMA checks with PostgreSQL metadata queries.",
        "Map JSON TEXT columns to JSONB only after export/import compatibility tests pass.",
        "Replace AUTOINCREMENT assumptions with PostgreSQL identity columns or sequences.",
        "Review SQLite truthy integer fields and map them to booleans intentionally.",
        "Run current run lifecycle, queue, memory, dedupe, scheduler, export, and UI smoke tests against both engines.",
        "Only switch the app default after migration rollback/export procedures are documented.",
    ]
