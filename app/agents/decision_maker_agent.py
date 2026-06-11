from __future__ import annotations

from typing import Dict

from app.core.database import get_lead, save_decision_maker
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.source import model_to_dict
from app.services.decision_maker_service import DecisionMakerResearchService


class DecisionMakerAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = DecisionMakerResearchService(guard)

    def research_lead(self, lead_id: int, confirmed: bool) -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        if not lead.get("website"):
            result = {
                "status": "missing_website",
                "notes": "No website is available for decision-maker research.",
            }
            save_decision_maker(self.guard.conn, lead_id, result)
            return result
        result = self.service.research(lead["website"], confirmed=confirmed)
        save_decision_maker(self.guard.conn, lead_id, result)
        data = model_to_dict(result)
        log_activity(
            self.guard.conn,
            "decision_maker_research",
            f"Decision-maker research finished with status: {data.get('status')}.",
            source=lead.get("website"),
            lead_id=lead_id,
            metadata=data,
        )
        return data

