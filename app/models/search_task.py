from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class SearchTaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    COOLDOWN = "cooldown"


class SearchTaskCreate(BaseModel):
    run_id: int
    country: str
    state_region: Optional[str] = None
    city: Optional[str] = None
    area: Optional[str] = None
    niche: str
    target_type: str
    query_template: str
    final_query: str
    priority: int = 50
    status: SearchTaskStatus = SearchTaskStatus.PENDING
    attempt_count: int = 0
    max_attempts: int = 3
    leads_found: int = 0
    verified_leads_found: int = 0
    duplicate_count: int = 0
    rejected_count: int = 0
    timeout_count: int = 0
    quality_score: int = 0
    last_error: Optional[str] = None
    cooldown_until: Optional[str] = None


class SearchTaskRecord(SearchTaskCreate):
    task_id: int
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
