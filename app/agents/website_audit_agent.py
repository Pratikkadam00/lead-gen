from __future__ import annotations

from typing import Dict

from app.core.database import get_lead, save_audit, update_lead_status
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadStatus
from app.services.website_audit_service import WebsiteAuditService


class WebsiteAuditAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        public_connector = guard.connectors.get("public_website")
        self.service = WebsiteAuditService(
            guard,
            rate_limiter=None
            if public_connector is None
            else RateLimiter(default_delay_seconds=public_connector.rate_limit_seconds),
        )

    def audit_lead(self, lead_id: int, confirmed: bool) -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        if not lead.get("website"):
            update_lead_status(
                self.guard.conn,
                lead_id,
                LeadStatus.NEEDS_REVIEW.value,
                review_notes="No website available for audit.",
                audit_status="missing_website",
            )
            return {}

        audit = self.service.audit(lead["website"], confirmed=confirmed)
        save_audit(self.guard.conn, lead_id, audit)
        next_status = LeadStatus.NEEDS_REVIEW.value
        if audit.load_status == "completed":
            next_status = LeadStatus.RESEARCHED.value
        update_lead_status(self.guard.conn, lead_id, next_status, audit_status=audit.load_status)
        log_activity(
            self.guard.conn,
            "website_audit",
            f"Website audit completed with status: {audit.load_status}",
            source=lead.get("website"),
            lead_id=lead_id,
            metadata={"summary": audit.summary},
        )
        return audit.model_dump() if hasattr(audit, "model_dump") else audit.dict()
