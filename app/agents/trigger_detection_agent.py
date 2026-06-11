from __future__ import annotations

import json
import re
from typing import Any, Iterable, List
from urllib.parse import urldefrag, urljoin

from app.core.database import init_db
from app.core.logger import log_activity, utc_now
from app.core.security_guard import SecurityGuard
from app.models.account_intelligence import TriggerRecord


NEW_CONTENT_PATH_TERMS = (
    "new-launch",
    "register-interest",
    "new-project",
    "off-plan",
    "pre-launch",
    "coming-soon",
)

PAGES_OBSERVED_FIELD = "pages_observed_snapshot"


class TriggerDetectionAgent:
    """Detects trigger signals that depend on prior public research passes."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        init_db(self.guard.conn)

    def detect_new_content(self, lead_id: int, current_pages: list[str]) -> bool:
        return bool(self.detect_new_content_pages(lead_id, current_pages))

    def detect_new_content_pages(self, lead_id: int, current_pages: list[str]) -> list[str]:
        previous_pages = self._latest_previous_pages(lead_id)
        if not previous_pages:
            return []
        previous = {self._normalize_page(page) for page in previous_pages if self._normalize_page(page)}
        new_pages: list[str] = []
        for page in self._normalize_pages(current_pages):
            if page in previous:
                continue
            if any(term in page.lower() for term in NEW_CONTENT_PATH_TERMS):
                new_pages.append(page)
        return new_pages

    def build_new_content_trigger(self, new_pages: Iterable[str]) -> TriggerRecord | None:
        pages = list(dict.fromkeys(page for page in new_pages if page))
        if not pages:
            return None
        return TriggerRecord(
            trigger_type="new_project_content_detected",
            trigger_summary="New project or register-interest content appeared since the previous research pass.",
            source_url=pages[0],
            evidence_snippet="Newly observed launch/inquiry page URLs: " + ", ".join(pages[:5]),
            confidence_score=88,
        )

    def save_pages_observed_snapshot(self, lead_id: int, current_pages: list[str]) -> None:
        pages = self._normalize_pages(current_pages)
        now = utc_now()
        self.guard.conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet,
                confidence_score, evidence_type, pages_observed, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                PAGES_OBSERVED_FIELD,
                f"{len(pages)} page(s) observed",
                pages[0] if pages else "",
                "Research pass page snapshot for future new-content comparison.",
                75,
                "pages_observed_snapshot",
                json.dumps(pages, ensure_ascii=False),
                now,
            ),
        )
        self.guard.conn.commit()

    def log_reactivated_hot(self, lead_id: int, new_pages: list[str]) -> None:
        if not new_pages:
            return
        log_activity(
            self.guard.conn,
            "reactivated_hot_detected",
            "New project/register-interest content appeared since the previous research pass.",
            source="trigger_detection",
            lead_id=lead_id,
            metadata={"new_page_urls": new_pages},
        )

    def pages_from_context(self, lead: dict, audit: dict | None = None, html: str = "") -> list[str]:
        audit = audit or {}
        pages: list[str] = []
        base_url = str(lead.get("official_website") or lead.get("website") or "")
        for key in [
            "official_website",
            "website",
            "source_url",
            "best_contact_source_url",
            "best_contact_path",
            "contact_page_url",
            "contact_form_url",
            "inquiry_form_url",
            "crm_form_url",
            "whatsapp_url",
        ]:
            self._append_page_value(pages, lead.get(key))
        for key in ["contact_page_url"]:
            self._append_page_value(pages, audit.get(key))
        self._append_page_value(pages, lead.get("source_urls"))
        self._append_page_value(pages, lead.get("validation_sources"))
        if html and base_url:
            for href in re.findall(r"""href=["']([^"']+)["']""", html, flags=re.IGNORECASE):
                if href.startswith(("mailto:", "tel:", "javascript:", "#")):
                    continue
                absolute = urljoin(base_url, href)
                self._append_page_value(pages, absolute)
        return self._normalize_pages(pages)

    def _latest_previous_pages(self, lead_id: int) -> list[str]:
        row = self.guard.conn.execute(
            """
            SELECT pages_observed
            FROM lead_evidence
            WHERE lead_id = ?
              AND field_name = ?
              AND pages_observed IS NOT NULL
              AND pages_observed != ''
              AND pages_observed != '[]'
            ORDER BY collected_at DESC, id DESC
            LIMIT 1
            """,
            (lead_id, PAGES_OBSERVED_FIELD),
        ).fetchone()
        if not row:
            return []
        raw = row["pages_observed"]
        try:
            parsed = json.loads(raw or "[]")
        except (TypeError, json.JSONDecodeError):
            parsed = []
        if isinstance(parsed, list):
            return [str(page) for page in parsed]
        return []

    def _append_page_value(self, pages: list[str], value: Any) -> None:
        if not value:
            return
        if isinstance(value, list):
            for item in value:
                self._append_page_value(pages, item)
            return
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, list):
                    self._append_page_value(pages, parsed)
                    return
            if stripped.startswith(("http://", "https://")):
                pages.append(stripped)

    def _normalize_pages(self, pages: Iterable[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for page in pages:
            clean = self._normalize_page(page)
            if clean and clean not in seen:
                seen.add(clean)
                normalized.append(clean)
        return normalized

    def _normalize_page(self, page: str) -> str:
        value = str(page or "").strip()
        if not value.startswith(("http://", "https://")):
            return ""
        value, _fragment = urldefrag(value)
        return value.rstrip("/")
