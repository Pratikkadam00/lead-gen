from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class DecisionMakerResult(BaseModel):
    status: str = "not_found"
    name: Optional[str] = None
    title: Optional[str] = None
    source_url: Optional[str] = None
    confidence: int = 0
    public_email: Optional[str] = None
    public_phone: Optional[str] = None
    notes: str = ""
    pages_checked: List[str] = Field(default_factory=list)
    blocked_reason: Optional[str] = None
    evidence_snippet: Optional[str] = None
    additional_decision_makers: List[dict] = Field(default_factory=list)
