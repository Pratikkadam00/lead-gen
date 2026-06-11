from __future__ import annotations

from typing import Dict

from app.core.database import get_latest_audit, get_lead, save_score
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.services.scoring_service import ScoringService


class QualificationAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = ScoringService()

    def score_lead(self, lead_id: int, pitch: Dict | None = None) -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        audit = get_latest_audit(self.guard.conn, lead_id) or {}
        result = self.service.score(lead, audit, pitch)
        save_score(self.guard.conn, lead_id, result)
        log_activity(
            self.guard.conn,
            "qualification_score",
            f"Lead scored {result.score}/100 ({result.category}).",
            lead_id=lead_id,
            metadata={"breakdown": result.score_breakdown},
        )
        return result.model_dump() if hasattr(result, "model_dump") else result.dict()

