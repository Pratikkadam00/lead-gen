from __future__ import annotations

from typing import Dict

from app.core.database import save_review, update_lead_fields
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard


class HumanReviewAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard

    def approve(self, lead_id: int, notes: str = "") -> int:
        return self._review(lead_id, "approved", notes)

    def reject(self, lead_id: int, notes: str = "") -> int:
        return self._review(lead_id, "rejected", notes)

    def needs_more_research(self, lead_id: int, notes: str = "") -> int:
        return self._review(lead_id, "needs_more_research", notes)

    def edit(self, lead_id: int, fields: Dict, notes: str = "") -> int:
        update_lead_fields(self.guard.conn, lead_id, fields)
        return self._review(lead_id, "edited", notes or "Lead edited manually.")

    def _review(self, lead_id: int, status: str, notes: str = "") -> int:
        review_id = save_review(self.guard.conn, lead_id, status=status, notes=notes)
        log_activity(
            self.guard.conn,
            "human_review",
            f"Lead marked as {status}.",
            lead_id=lead_id,
            metadata={"notes": notes},
        )
        return review_id

