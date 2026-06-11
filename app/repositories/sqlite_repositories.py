from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List

from app.core import database as db
from app.models.lead import LeadCreate
from app.models.search_task import SearchTaskCreate


@dataclass
class ResearchRunRepository:
    conn: sqlite3.Connection

    def create(self, **fields: Any) -> int:
        return db.create_research_run(self.conn, **fields)

    def get(self, run_id: int) -> Dict[str, Any] | None:
        return db.get_research_run(self.conn, int(run_id))

    def latest(self, *, include_legacy: bool = False) -> Dict[str, Any] | None:
        return db.get_latest_research_run(self.conn, include_legacy=include_legacy)

    def list(self, *, include_legacy: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
        return db.list_research_runs(self.conn, include_legacy=include_legacy, limit=limit)

    def progress(self, run_id: int) -> Dict[str, Any]:
        return db.get_run_progress(self.conn, int(run_id))

    def checkpoint(self, run_id: int) -> Dict[str, Any] | None:
        return db.get_run_checkpoint(self.conn, int(run_id))

    def update_progress(self, run_id: int, **fields: Any) -> None:
        db.update_research_run_progress(self.conn, int(run_id), **fields)

    def pause(self, run_id: int, notes: str | None = None) -> None:
        db.pause_run(self.conn, int(run_id), notes=notes)

    def resume(self, run_id: int) -> None:
        db.resume_run(self.conn, int(run_id))

    def stop(self, run_id: int, notes: str | None = None) -> None:
        db.stop_run(self.conn, int(run_id), notes=notes)


@dataclass
class LeadRepository:
    conn: sqlite3.Connection

    def upsert(self, lead: LeadCreate) -> tuple[int, bool]:
        return db.insert_or_update_lead(self.conn, lead)

    def get(self, lead_id: int) -> Dict[str, Any] | None:
        return db.get_lead(self.conn, int(lead_id))

    def list(self, status: str | None = None) -> List[Dict[str, Any]]:
        return db.list_leads(self.conn, status=status)

    def full_records(
        self,
        *,
        status: str | None = None,
        lead_ids: Iterable[int] | None = None,
    ) -> List[Dict[str, Any]]:
        return db.get_full_lead_records(self.conn, status=status, lead_ids=lead_ids)

    def update_fields(self, lead_id: int, fields: Dict[str, Any]) -> None:
        db.update_lead_fields(self.conn, int(lead_id), fields)

    def assign_to_run(self, lead_id: int, run_id: int) -> None:
        db.assign_lead_to_run(self.conn, int(lead_id), int(run_id))

    def for_export(
        self,
        *,
        export_scope: str = "current_run_only",
        selected_run_id: int | None = None,
        selected_lead_ids: Iterable[int] | None = None,
        allow_reexport: bool = False,
    ) -> List[Dict[str, Any]]:
        return db.get_leads_for_export(
            self.conn,
            export_scope=export_scope,
            selected_run_id=selected_run_id,
            selected_lead_ids=selected_lead_ids,
            allow_reexport=allow_reexport,
        )


@dataclass
class SearchTaskRepository:
    conn: sqlite3.Connection

    def create_many(self, tasks: Iterable[SearchTaskCreate | Dict[str, Any]]) -> List[int]:
        return db.create_search_tasks(self.conn, tasks)

    def list(
        self,
        *,
        run_id: int | None = None,
        status: str | None = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        return db.list_search_tasks(self.conn, run_id=run_id, status=status, limit=limit)

    def next(self, run_id: int) -> Dict[str, Any] | None:
        return db.get_next_search_task(self.conn, int(run_id))

    def update(self, task_id: int, **fields: Any) -> None:
        db.update_search_task(self.conn, int(task_id), **fields)


@dataclass
class ExportRepository:
    conn: sqlite3.Connection

    def list(self) -> List[Dict[str, Any]]:
        return db.list_exports(self.conn)

    def create_record(self, export_format: str, file_path: str, lead_count: int, **fields: Any) -> int:
        return db.create_export_record(self.conn, export_format, file_path, int(lead_count), **fields)

    def mark_lead_exported(self, lead_id: int, export_id: int) -> None:
        db.record_lead_export(self.conn, int(lead_id), int(export_id))


@dataclass
class SchedulerRepository:
    conn: sqlite3.Connection
    scheduler_id: int = 1

    def state(self) -> Dict[str, Any]:
        return db.get_scheduler_state(self.conn, self.scheduler_id)

    def progress(self) -> Dict[str, Any]:
        return db.get_scheduler_progress(self.conn, self.scheduler_id)

    def update_settings(self, **settings: Any) -> Dict[str, Any]:
        return db.update_scheduler_settings(self.conn, self.scheduler_id, **settings)

    def update_state(self, **fields: Any) -> Dict[str, Any]:
        return db.update_scheduler_state(self.conn, self.scheduler_id, **fields)


@dataclass
class AppRepositories:
    conn: sqlite3.Connection

    @property
    def runs(self) -> ResearchRunRepository:
        return ResearchRunRepository(self.conn)

    @property
    def leads(self) -> LeadRepository:
        return LeadRepository(self.conn)

    @property
    def search_tasks(self) -> SearchTaskRepository:
        return SearchTaskRepository(self.conn)

    @property
    def exports(self) -> ExportRepository:
        return ExportRepository(self.conn)

    @property
    def scheduler(self) -> SchedulerRepository:
        return SchedulerRepository(self.conn)
