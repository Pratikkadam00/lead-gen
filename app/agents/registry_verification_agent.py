from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.services.registry_verification_service import RegistryVerificationService


class RegistryVerificationAgent:
    """Human-in-the-loop registry verification from approved public records."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = RegistryVerificationService()

    def verify_lead(
        self,
        lead_id: int,
        registry_records: Optional[Iterable[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        result = self.service.apply_to_lead(self.guard.conn, lead_id, registry_records=registry_records)
        log_activity(
            self.guard.conn,
            "registry_verification",
            f"Registry verification status: {result.status}.",
            lead_id=lead_id,
            metadata={
                "authority": result.authority,
                "confidence_score": result.confidence_score,
                "source_url": result.source_url,
            },
        )
        return result.__dict__.copy()
