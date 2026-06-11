from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class ReviewDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_MORE_RESEARCH = "needs_more_research"
    EDITED = "edited"


class ReviewRecord(BaseModel):
    lead_id: int
    status: ReviewDecision
    notes: Optional[str] = None
    reviewer: str = "local_user"

