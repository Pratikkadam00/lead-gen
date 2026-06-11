from __future__ import annotations

from typing import Dict

from app.core.database import get_latest_audit, get_latest_score, get_lead, save_pitch
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.services.pitch_service import PitchAngleService


class PitchAngleAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = PitchAngleService()

    def generate_for_lead(self, lead_id: int) -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        audit = get_latest_audit(self.guard.conn, lead_id) or {}
        score = get_latest_score(self.guard.conn, lead_id) or {}
        result = self.service.generate(lead, audit, score)
        save_pitch(self.guard.conn, lead_id, result)
        log_activity(
            self.guard.conn,
            "pitch_angle",
            "Pitch angle generated.",
            lead_id=lead_id,
            metadata={"main_gap": result.main_gap},
        )
        return result.model_dump() if hasattr(result, "model_dump") else result.dict()

