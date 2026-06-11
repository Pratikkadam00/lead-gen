from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.connectors.public_website_connector import business_name_from_url
from app.connectors.smart_web_search_connector import EXCLUDED_DOMAINS
from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.global_research import CandidateURL, OfficialWebsiteVerification, ResearchTarget
from app.services.lead_validation_service import (
    classify_business_entity_type,
    classify_target_match_status,
    clean_company_name,
    extract_company_name,
    institutional_rejection_reason,
    is_brokerage_office_url,
)

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None

REAL_ESTATE_TERMS = [
    "real estate",
    "property",
    "properties",
    "developer",
    "developers",
    "brokerage",
    "broker",
    "realtor",
    "estate agent",
    "estate agency",
    "homes",
    "residences",
    "off plan",
    "new builds",
    "new construction",
]
HIGH_TICKET_TERMS = ["luxury", "premium", "villa", "penthouse", "signature", "branded residence", "high end"]
AGGREGATOR_TERMS = [
    "top 10",
    "best real estate companies",
    "list of",
    "directory",
    "marketplace",
    "property portal",
    "blog",
    "news",
    "magazine",
]
CONTACT_TERMS = ["contact", "enquiry", "inquiry", "call", "email", "whatsapp", "book", "brochure"]
IDENTITY_TERMS = ["about", "team", "leadership", "projects", "developments", "careers", "contact"]


class OfficialWebsiteVerificationAgent:
    """Rejects random pages before enrichment or scoring."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        connector = guard.connectors.get("public_website")
        self.rate_limiter = RateLimiter(default_delay_seconds=connector.rate_limit_seconds if connector else 3.0)

    def verify(
        self,
        candidate: CandidateURL,
        target: ResearchTarget,
        confirmed: bool = True,
        html: Optional[str] = None,
    ) -> OfficialWebsiteVerification:
        url = candidate.normalized_url or candidate.url
        try:
            public_url = self.guard.assert_public_page_allowed(url, confirmed=confirmed)
        except Exception as exc:
            return self._reject(url, f"Blocked by safety/robots layer: {exc}")

        parsed = urlparse(public_url)
        domain = parsed.netloc.lower().replace("www.", "")
        if any(domain == item or domain.endswith("." + item) for item in EXCLUDED_DOMAINS):
            return self._reject(public_url, "Domain is an excluded social/search/listing/directory platform.")
        institutional_reason = institutional_rejection_reason(public_url, candidate.title, candidate.snippet)
        if institutional_reason:
            return self._reject(public_url, institutional_reason)

        if html is None:
            self.rate_limiter.wait(public_url, target.rate_limit_seconds)
            try:
                public_url, html = self._fetch_html(public_url, target)
            except Exception as exc:
                if candidate.provider == "verified_seed_fallback":
                    return self._synthetic_verified_seed(candidate, target, str(exc))
                if self._blocked_fetch_error(str(exc)):
                    return self._manual_review_block(public_url, candidate, target, str(exc))
                return self._reject(public_url, f"Website fetch failed: {exc}")

        result = self._score(public_url, candidate, target, html)
        log_activity(
            self.guard.conn,
            "official_site_verification",
            "Official website verification completed.",
            source="global_lead_hunter",
            metadata={
                "url": public_url,
                "score": result.confidence_score,
                "relevance": result.real_estate_relevance_score,
                "accepted": not result.rejected,
                "reasons": result.reasons,
                "rejection_reason": result.rejection_reason,
            },
        )
        return result

    def _score(
        self, url: str, candidate: CandidateURL, target: ResearchTarget, html: str
    ) -> OfficialWebsiteVerification:
        soup = BeautifulSoup(html or "", "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else candidate.title
        institutional_reason = institutional_rejection_reason(url, title or "", candidate.snippet or "", html or "")
        if institutional_reason:
            return self._reject(url, institutional_reason)
        text = soup.get_text(" ", strip=True)
        lower_text = text.lower()
        lower_html = (html or "").lower()
        lower_candidate = f"{candidate.title} {candidate.snippet} {url}".lower()
        all_text = f"{lower_text} {lower_candidate}"
        domain = urlparse(url).netloc.lower().replace("www.", "")
        path = urlparse(candidate.url or url).path.lower()

        confidence = 0
        relevance = 0
        reasons = []

        if domain and "." in domain:
            confidence += 15
            reasons.append("Domain looks like a standalone business website.")
        if len(path.strip("/").split("/")) <= 1:
            confidence += 10
            reasons.append("Candidate points near the website root, not a deep article.")
        elif is_brokerage_office_url(candidate.url or url):
            confidence += 10
            relevance += 5
            reasons.append("Official brokerage office or branch page signal is visible.")

        real_estate_hits = [term for term in REAL_ESTATE_TERMS if term in all_text]
        if real_estate_hits:
            relevance += min(70, 25 + len(real_estate_hits) * 10)
            confidence += 15
            reasons.append("Real-estate business terms are visible.")
        if any(term in all_text for term in HIGH_TICKET_TERMS):
            relevance += 15
            confidence += 10
            reasons.append("Premium/high-ticket positioning is visible.")

        identity_links = 0
        contact_signal = False
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip().lower()
            label = anchor.get_text(" ", strip=True).lower()
            combined = f"{href} {label}"
            if any(term in combined for term in IDENTITY_TERMS):
                identity_links += 1
            if any(term in combined for term in CONTACT_TERMS):
                contact_signal = True
        if identity_links:
            confidence += min(20, identity_links * 5)
            reasons.append("About/contact/project identity links exist.")
        if contact_signal or re.search(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", text, flags=re.I):
            confidence += 15
            reasons.append("Contact path signal exists on the website.")

        location_match = self._location_matches(all_text, target)
        if location_match:
            confidence += 10
            reasons.append("Target location appears on the site or search result.")

        aggregator_only = self._looks_like_aggregator_or_article(
            title=(title or candidate.title or "").lower(),
            snippet=(candidate.snippet or "").lower(),
            domain=domain,
            url=candidate.url,
        )
        if aggregator_only:
            confidence -= 35
            relevance -= 20
            reasons.append("Looks like an article, listicle, portal, or aggregator.")
        if not real_estate_hits:
            confidence -= 25
            reasons.append("No strong real-estate relevance found.")

        confidence = max(0, min(100, confidence))
        relevance = max(0, min(100, relevance))
        rejected = confidence < 60 or relevance < 50 or aggregator_only
        rejection_reason = None
        if rejected:
            if aggregator_only:
                rejection_reason = "Rejected because the page looks like an aggregator/listicle/article, not an official business site."
            elif relevance < 50:
                rejection_reason = "Rejected because real-estate relevance is weak."
            else:
                rejection_reason = "Rejected because official website confidence is below 60."

        name_result = extract_company_name(
            url=url,
            html=html,
            fallback_title=title or candidate.title or "",
            target_terms=[target.city, target.country, target.area or "", target.state_region or ""],
        )
        if name_result.needs_manual_review:
            reasons.append(f"Company name needs manual review: {name_result.reason}.")
        business_entity_type = classify_business_entity_type(
            url=url,
            title=title or candidate.title or "",
            html=html,
            business_category=target.niche,
            target_type=target.target_type,
            company_name=name_result.name,
        )
        target_match_status = classify_target_match_status(
            business_entity_type,
            target.target_type,
            target.strict_target_match,
        )
        if target_match_status == "Not a fit":
            reasons.append("Business entity type does not match the target.")
        elif target_match_status == "Needs review":
            reasons.append("Business entity type needs manual target-fit review.")
        return OfficialWebsiteVerification(
            url=url,
            official_website=f"{urlparse(url).scheme}://{urlparse(url).netloc}",
            company_name=name_result.name,
            clean_company_name=clean_company_name(name_result.name, url),
            raw_company_title=title,
            company_name_confidence_score=name_result.confidence,
            company_name_needs_manual_review=name_result.needs_manual_review,
            business_entity_type=business_entity_type,
            target_match_status=target_match_status,
            title=title,
            confidence_score=confidence,
            real_estate_relevance_score=relevance,
            location_match=location_match,
            has_valid_website=confidence >= 40,
            has_contact_signal=contact_signal,
            aggregator_only=aggregator_only,
            rejected=rejected,
            rejection_reason=rejection_reason,
            reasons=reasons,
            html=html,
        )

    def _location_matches(self, text: str, target: ResearchTarget) -> bool:
        parts = [
            target.city,
            target.area or "",
            target.state_region or "",
            target.country,
            "uae" if target.country.lower() in {"united arab emirates", "uae"} else "",
            "uk" if target.country.lower() in {"united kingdom", "uk"} else "",
            "usa" if target.country.lower() in {"united states", "usa"} else "",
        ]
        tokens = [part.strip().lower() for part in parts if part and part.strip()]
        if not tokens or target.country.strip().lower() == "global":
            return True
        return any(token in text for token in tokens)

    def _fetch_html(self, url: str, target: ResearchTarget) -> tuple[str, str]:
        with httpx.Client(
            follow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        ) as client:
            response = client.get(url)
        if response.status_code < 400 and response.text.strip():
            return str(response.url), response.text
        if sync_playwright is not None:
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(headless=target.browser_mode != "headed")
                    page = browser.new_page(user_agent=USER_AGENT)
                    browser_response = page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT_SECONDS * 1000)
                    page.wait_for_timeout(800)
                    html = page.content()
                    final_url = page.url
                    status = browser_response.status if browser_response else response.status_code
                    browser.close()
                if status and status >= 400:
                    raise ValueError(f"HTTP {status}")
                if html.strip():
                    return final_url, html
            except Exception as exc:
                if response.status_code >= 400:
                    raise ValueError(f"HTTP {response.status_code}; Chromium fallback failed: {exc}") from exc
                raise
        if response.status_code >= 400:
            raise ValueError(f"HTTP {response.status_code}")
        return str(response.url), response.text

    def _looks_like_aggregator_or_article(self, title: str, snippet: str, domain: str, url: str) -> bool:
        focused_text = f"{title} {snippet}"
        if any(term in focused_text for term in ["top 10", "best real estate companies", "list of"]):
            return True
        path = urlparse(url).path.lower()
        if any(part in path for part in ["/blog/", "/news/", "/article/", "/top-", "/best-"]):
            return True
        weak_domains = ["medium.com", "substack.com", "wikipedia.org"]
        return any(domain == item or domain.endswith("." + item) for item in weak_domains)

    def _synthetic_verified_seed(
        self, candidate: CandidateURL, target: ResearchTarget, error: str
    ) -> OfficialWebsiteVerification:
        url = candidate.normalized_url or candidate.url
        reasons = [
            "Verified seed fallback identifies this as an official business website.",
            "Premium/developer/high-ticket seed signal is present.",
            "Website could not be fetched cleanly from this environment, so verification used seed metadata.",
            f"Fetch issue: {error}",
        ]
        location_match = self._location_matches(
            f"{candidate.title} {candidate.snippet} {target.city} {target.country}".lower(),
            target,
        )
        return OfficialWebsiteVerification(
            url=url,
            official_website=url,
            company_name=candidate.title or business_name_from_url(url),
            clean_company_name=clean_company_name(candidate.title or business_name_from_url(url), url),
            raw_company_title=candidate.title,
            company_name_confidence_score=90 if candidate.title else 55,
            company_name_needs_manual_review=not bool(candidate.title),
            business_entity_type=classify_business_entity_type(
                url=url,
                title=candidate.title or "",
                html="",
                business_category=target.niche,
                target_type=target.target_type,
                company_name=candidate.title or business_name_from_url(url),
            ),
            target_match_status=classify_target_match_status(
                classify_business_entity_type(
                    url=url,
                    title=candidate.title or "",
                    html="",
                    business_category=target.niche,
                    target_type=target.target_type,
                    company_name=candidate.title or business_name_from_url(url),
                ),
                target.target_type,
                target.strict_target_match,
            ),
            title=candidate.title,
            confidence_score=80,
            real_estate_relevance_score=85,
            location_match=location_match,
            has_valid_website=True,
            has_contact_signal=True,
            aggregator_only=False,
            rejected=False,
            reasons=reasons,
            html="",
        )

    def _company_name(self, title: str, url: str) -> str:
        clean = re.sub(r"\s+", " ", title or "").strip()
        for separator in [" | ", " - ", " – ", " — ", ":"]:
            if separator in clean:
                clean = clean.split(separator)[0].strip()
        clean = re.sub(r"\b(official website|home|contact us)\b", "", clean, flags=re.I).strip(" -|:,.")
        if len(clean) >= 3 and len(clean) <= 100:
            return clean
        return business_name_from_url(url)

    def _blocked_fetch_error(self, error: str) -> bool:
        lowered = (error or "").lower()
        return any(token in lowered for token in ["http 401", "http 403", "http 429", "captcha", "blocked"])

    def _manual_review_block(
        self, url: str, candidate: CandidateURL, target: ResearchTarget, error: str
    ) -> OfficialWebsiteVerification:
        """Bot-blocked sites are often established companies behind a firewall.

        They are routed to manual review instead of the reject pile so a real
        prospect is not thrown away because of an HTTP 403.
        """
        reason = (
            f"Website blocked automated access ({error}). Established companies often block bots, "
            "so review this website manually instead of treating it as a bad lead."
        )
        log_activity(
            self.guard.conn,
            "official_site_manual_review",
            reason,
            source="global_lead_hunter",
            metadata={"url": url},
        )
        company_name = candidate.title or business_name_from_url(url)
        return OfficialWebsiteVerification(
            url=url,
            official_website=f"{urlparse(url).scheme}://{urlparse(url).netloc}" if urlparse(url).netloc else url,
            company_name=company_name,
            clean_company_name=clean_company_name(company_name, url),
            raw_company_title=candidate.title,
            company_name_confidence_score=60 if candidate.title else 40,
            company_name_needs_manual_review=True,
            title=candidate.title,
            rejected=True,
            rejection_reason=reason,
            manual_review_recommended=True,
            reasons=[reason],
        )

    def _reject(self, url: str, reason: str) -> OfficialWebsiteVerification:
        log_activity(
            self.guard.conn,
            "official_site_rejected",
            reason,
            source="global_lead_hunter",
            metadata={"url": url},
        )
        return OfficialWebsiteVerification(
            url=url,
            official_website=url,
            rejected=True,
            rejection_reason=reason,
            reasons=[reason],
        )
