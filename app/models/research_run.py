from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class ResearchRunStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED_BY_USER = "stopped_by_user"


class ResearchRunCreate(BaseModel):
    run_name: str = "Research run"
    country: Optional[str] = None
    state_region: Optional[str] = None
    city: Optional[str] = None
    area: Optional[str] = None
    niche: Optional[str] = None
    target_type: Optional[str] = None
    high_ticket_mode: bool = True
    research_depth: str = "deep"
    target_verified_leads: Optional[int] = None
    max_search_queries: Optional[int] = None
    max_pages_total: Optional[int] = None
    max_runtime_minutes: Optional[float] = None
    status: ResearchRunStatus = ResearchRunStatus.RUNNING
    notes: Optional[str] = None


class ResearchRunRecord(ResearchRunCreate):
    run_id: int
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    total_candidates_found: int = 0
    total_new_leads: int = 0
    total_duplicates: int = 0
    total_rejected: int = 0
    total_needs_review: int = 0
    total_verified: int = 0
    total_exported: int = 0
