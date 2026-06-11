from __future__ import annotations

from typing import Iterable, List, Tuple

import httpx

from app.connectors.public_website_connector import extract_public_contact_fields
from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.database import insert_or_update_lead
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadCreate
from app.models.source import SourceCandidate
from app.services.email_verification_service import record_contact_email_verification


class LeadCollectionAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        public_connector = guard.connectors.get("public_website")
        self.rate_limiter = RateLimiter(
            default_delay_seconds=public_connector.rate_limit_seconds if public_connector else 3.0
        )

    def collect(
        self,
        candidates: Iterable[SourceCandidate],
        confirmed: bool,
        allow_without_website: bool = False,
        enrich_public_contact: bool = False,
    ) -> List[Tuple[int, bool]]:
        saved: List[Tuple[int, bool]] = []
        for candidate in candidates:
            if not candidate.website and not allow_without_website:
                log_activity(
                    self.guard.conn,
                    "lead_skipped",
                    "Lead skipped because it has no website and was not manually approved.",
                    source=candidate.source_name,
                    metadata={"business_name": candidate.business_name},
                )
                continue

            candidate = self._enrich_candidate(candidate, confirmed, enrich_public_contact)
            if not candidate.business_name:
                continue
            social_links = self.guard.sanitize_social_links(candidate.social_links)
            lead = LeadCreate(
                business_name=self.guard.redact_risky_text(candidate.business_name) or "Unnamed Business",
                category=self.guard.redact_risky_text(candidate.category),
                website=candidate.website,
                location=self.guard.redact_risky_text(candidate.location),
                city=self.guard.redact_risky_text(candidate.city),
                area=self.guard.redact_risky_text(candidate.area),
                contact_page_url=candidate.contact_page_url,
                public_phone=candidate.public_phone,
                public_email=candidate.public_email,
                whatsapp_link=candidate.whatsapp_link,
                social_links=social_links,
                source_url=candidate.source_url,
                source_name=candidate.source_name,
                notes=self.guard.redact_risky_text(candidate.notes),
            )
            lead_id, is_duplicate = insert_or_update_lead(self.guard.conn, lead)
            if candidate.public_email:
                record_contact_email_verification(
                    self.guard.conn,
                    lead_id,
                    {"public_email": candidate.public_email, "email_source_url": candidate.source_url},
                )
            log_activity(
                self.guard.conn,
                "lead_collected",
                "Lead saved." if not is_duplicate else "Duplicate lead found; existing lead updated.",
                source=candidate.source_name,
                lead_id=lead_id,
                metadata={"duplicate": is_duplicate, "business_name": candidate.business_name},
            )
            saved.append((lead_id, is_duplicate))
        return saved

    def _enrich_candidate(
        self, candidate: SourceCandidate, confirmed: bool, enrich_public_contact: bool
    ) -> SourceCandidate:
        if not enrich_public_contact or not candidate.website:
            return candidate
        try:
            self.guard.assert_source_allowed("public_website", confirmed=confirmed)
            url = self.guard.assert_public_page_allowed(candidate.website, confirmed=confirmed)
            self.rate_limiter.wait(url)
            with httpx.Client(
                follow_redirects=True,
                timeout=REQUEST_TIMEOUT_SECONDS,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            ) as client:
                response = client.get(url)
            if response.status_code >= 400:
                return candidate
            fields = extract_public_contact_fields(url, response.text)
            candidate.contact_page_url = candidate.contact_page_url or fields.get("contact_page_url")
            candidate.public_email = candidate.public_email or fields.get("public_email")
            candidate.public_phone = candidate.public_phone or fields.get("public_phone")
            candidate.whatsapp_link = candidate.whatsapp_link or fields.get("whatsapp_link")
            candidate.social_links = {
                **candidate.social_links,
                **(fields.get("social_links") if isinstance(fields.get("social_links"), dict) else {}),
            }
        except Exception as exc:
            log_activity(
                self.guard.conn,
                "contact_enrichment_skipped",
                f"Public contact enrichment skipped: {exc}",
                source=candidate.source_name,
                metadata={"website": candidate.website},
            )
        return candidate
