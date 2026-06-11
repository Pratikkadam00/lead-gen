from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict
from urllib.parse import quote_plus

from playwright.async_api import async_playwright

from app.core.config import USER_AGENT
from app.core.database import init_db
from app.core.dedupe import normalize_domain
from app.core.logger import log_activity, utc_now
from app.core.security_guard import SecurityGuard


META_AD_LIBRARY_URL = "https://www.facebook.com/ads/library/"
META_AD_COOLDOWN_DAYS = 30
META_AD_TIMEOUT_MS = 30000

COUNTRY_CODE_MAP = {
    "united arab emirates": "AE",
    "uae": "AE",
    "india": "IN",
    "united states": "US",
    "usa": "US",
    "us": "US",
}


class MetaAdCheckAgent:
    """Best-effort public Meta Ad Library active-ad presence check.

    The agent records only whether public active ad cards appear. It does not
    collect ad creative, targeting, profile content, or personal data.
    """

    def __init__(self, guard: SecurityGuard, *, timeout_ms: int = META_AD_TIMEOUT_MS):
        self.guard = guard
        self.timeout_ms = min(int(timeout_ms or META_AD_TIMEOUT_MS), META_AD_TIMEOUT_MS)
        init_db(self.guard.conn)

    async def check_active_ads(
        self,
        company_name: str,
        country_code: str,
        *,
        domain_or_url: str | None = None,
    ) -> Dict[str, Any]:
        country = self.normalize_country_code(country_code)
        check_url = self.build_check_url(company_name, country)
        checked_at = utc_now()
        domain = normalize_domain(domain_or_url or "")

        cached = self._recent_cached_result(domain, check_url) if domain else None
        if cached:
            log_activity(
                self.guard.conn,
                "meta_ad_check_cached",
                "Meta Ad Library check skipped because the domain was checked within the 30-day cooldown.",
                source="meta_ad_check",
                metadata={"domain": domain, "active_ads_found": cached["active_ads_found"]},
            )
            return cached

        active_ads_found = False
        estimate = "unknown"
        try:
            self.guard.assert_source_allowed("public_website", confirmed=True)
            allowed_url = self.guard.assert_public_page_allowed(check_url, confirmed=True)
            card_count = await self._visible_ad_card_count(allowed_url)
            active_ads_found = card_count > 0
            estimate = self._estimate_count(card_count)
        except Exception as exc:
            log_activity(
                self.guard.conn,
                "meta_ad_check_failed",
                "Meta Ad Library check failed safely and returned no active-ad signal.",
                source="meta_ad_check",
                metadata={"check_url": check_url, "reason": str(exc)},
            )

        result = {
            "active_ads_found": active_ads_found,
            "ad_count_estimate": estimate,
            "check_url": check_url,
            "checked_at": checked_at,
        }
        if domain:
            self._store_domain_result(domain, active_ads_found, checked_at)
        log_activity(
            self.guard.conn,
            "meta_ad_check_completed",
            "Meta Ad Library active-ad presence check completed.",
            source="meta_ad_check",
            metadata={
                "domain": domain,
                "active_ads_found": active_ads_found,
                "ad_count_estimate": estimate,
                "check_url": check_url,
            },
        )
        return result

    def run_check_active_ads(self, company_name: str, country_code: str, *, domain_or_url: str | None = None) -> Dict[str, Any]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.check_active_ads(company_name, country_code, domain_or_url=domain_or_url))
        raise RuntimeError("Meta Ad Library check must run from a synchronous worker context.")

    def save_evidence(self, lead_id: int, result: Dict[str, Any]) -> None:
        checked_at = str(result.get("checked_at") or utc_now())
        active = bool(result.get("active_ads_found"))
        summary = "Active Meta ads found." if active else "No active Meta ads detected."
        self.guard.conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet,
                confidence_score, evidence_type, pages_observed, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(lead_id),
                "meta_ad_check",
                json.dumps(
                    {
                        "active_ads_found": active,
                        "ad_count_estimate": result.get("ad_count_estimate") or "unknown",
                    },
                    ensure_ascii=False,
                ),
                result.get("check_url") or "",
                summary,
                80 if active else 45,
                "meta_ad_check",
                "[]",
                checked_at,
            ),
        )
        self.guard.conn.commit()

    def build_check_url(self, company_name: str, country_code: str) -> str:
        encoded = quote_plus(str(company_name or "").strip())
        country = self.normalize_country_code(country_code)
        return f"{META_AD_LIBRARY_URL}?q={encoded}&country={country}&active_status=active&ad_type=all"

    def normalize_country_code(self, country_code: str) -> str:
        value = str(country_code or "").strip()
        if len(value) == 2:
            return value.upper()
        return COUNTRY_CODE_MAP.get(value.lower(), value[:2].upper() if value else "US")

    async def _visible_ad_card_count(self, check_url: str) -> int:
        browser = None
        page = None
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True)
                page = await browser.new_page(user_agent=USER_AGENT)
                page.set_default_timeout(self.timeout_ms)
                await page.goto(check_url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                await page.wait_for_timeout(2500)
                selectors = [
                    "[data-testid='ad-library-card']",
                    "div[role='article']",
                    "div:has-text('Library ID')",
                    "div:has-text('Started running')",
                ]
                counts = []
                for selector in selectors:
                    try:
                        counts.append(await page.locator(selector).count())
                    except Exception:
                        continue
                return max(counts or [0])
        finally:
            try:
                if page:
                    await page.close()
            finally:
                if browser:
                    await browser.close()

    def _estimate_count(self, count: int) -> str:
        if count <= 0:
            return "0"
        if count <= 5:
            return "1-5"
        if count <= 20:
            return "5-20"
        return "20+"

    def _recent_cached_result(self, domain: str, check_url: str) -> Dict[str, Any] | None:
        if not domain:
            return None
        row = self.guard.conn.execute(
            "SELECT meta_ad_checked_at, meta_ad_active FROM visited_domains WHERE normalized_domain = ?",
            (domain,),
        ).fetchone()
        if not row or not row["meta_ad_checked_at"]:
            return None
        checked_at = self._parse_checked_at(str(row["meta_ad_checked_at"]))
        if not checked_at:
            return None
        if checked_at < datetime.now(timezone.utc) - timedelta(days=META_AD_COOLDOWN_DAYS):
            return None
        return {
            "active_ads_found": bool(row["meta_ad_active"]),
            "ad_count_estimate": "cached",
            "check_url": check_url,
            "checked_at": checked_at.replace(microsecond=0).isoformat(),
            "cached": True,
        }

    def _store_domain_result(self, domain: str, active: bool, checked_at: str) -> None:
        if not domain:
            return
        self.guard.conn.execute(
            """
            INSERT INTO visited_domains(normalized_domain, last_visited_at, total_visits, meta_ad_checked_at, meta_ad_active)
            VALUES (?, ?, 0, ?, ?)
            ON CONFLICT(normalized_domain) DO UPDATE SET
                meta_ad_checked_at = excluded.meta_ad_checked_at,
                meta_ad_active = excluded.meta_ad_active
            """,
            (domain, checked_at, checked_at, 1 if active else 0),
        )
        self.guard.conn.commit()

    def _parse_checked_at(self, value: str) -> datetime | None:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
