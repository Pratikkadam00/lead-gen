from __future__ import annotations

import re
from typing import Dict, Iterable, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.connectors.smart_web_search_connector import SearchResult, SmartWebSearchConnector
from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.dedupe import normalize_text
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.social import SocialEnrichmentResult


SOCIAL_PLATFORMS = {
    "linkedin": ["linkedin.com/company/"],
    "instagram": ["instagram.com/"],
    "facebook": ["facebook.com/"],
    "x": ["x.com/", "twitter.com/"],
    "youtube": ["youtube.com/", "youtu.be/"],
}
LEADERSHIP_TERMS = ["about", "team", "leadership", "management", "founder", "directors", "board", "press"]
REAL_ESTATE_TERMS = ["real estate", "property", "developer", "brokerage", "realty", "homes", "residences"]
DECISION_TITLES = ["ceo", "founder", "managing director", "director", "chairman", "principal", "partner"]


class SocialEnrichmentService:
    """Finds public company social URLs and safe decision-maker profile candidates."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        connector = guard.connectors.get("social_enrichment")
        self.rate_limiter = RateLimiter(default_delay_seconds=connector.rate_limit_seconds if connector else 3.0)
        self.search_connector = SmartWebSearchConnector(guard.conn)

    def enrich(self, lead: Dict, confirmed: bool = True, use_search: bool = True) -> SocialEnrichmentResult:
        self.guard.assert_source_allowed("social_enrichment", confirmed=confirmed)
        website = lead.get("official_website") or lead.get("website")
        if not website:
            return SocialEnrichmentResult(
                social_enrichment_status="skipped_due_to_compliance",
                social_enrichment_notes="Skipped because the lead has no official website.",
            )

        result = SocialEnrichmentResult()
        pages = self._official_pages(website, confirmed)
        company = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "")
        decision_name = str(lead.get("decision_maker_name") or "")

        for page_url, html in pages.items():
            self._extract_from_official_page(result, page_url, html, company, decision_name)

        if use_search:
            self._search_company_social(result, company, lead)
            self._search_decision_maker(result, company, decision_name, lead)

        self._finalize_status(result)
        return result

    def _official_pages(self, website: str, confirmed: bool) -> Dict[str, str]:
        base_url = self.guard.assert_public_page_allowed(website, confirmed=confirmed)
        pages = [base_url]
        html_by_url: Dict[str, str] = {}
        try:
            html_by_url[base_url] = self._fetch_html(base_url)
        except Exception:
            return html_by_url

        soup = BeautifulSoup(html_by_url[base_url] or "", "html.parser")
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            label = anchor.get_text(" ", strip=True).lower()
            combined = f"{href.lower()} {label}"
            if any(term in combined for term in LEADERSHIP_TERMS):
                absolute = urljoin(base_url, href).split("#")[0].rstrip("/")
                if self.guard.is_same_domain(base_url, absolute) and absolute not in pages:
                    pages.append(absolute)
            if len(pages) >= 6:
                break
        for path in ["/about", "/about-us", "/team", "/leadership", "/management", "/press"]:
            absolute = urljoin(base_url.rstrip("/") + "/", path.lstrip("/")).rstrip("/")
            if absolute not in pages:
                pages.append(absolute)

        for page in pages[1:6]:
            try:
                safe = self.guard.assert_public_page_allowed(page, confirmed=confirmed)
                self.rate_limiter.wait(safe)
                html_by_url[safe] = self._fetch_html(safe)
            except Exception:
                continue
        return html_by_url

    def _fetch_html(self, url: str) -> str:
        with httpx.Client(
            follow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        ) as client:
            response = client.get(url)
        response.raise_for_status()
        return response.text

    def _extract_from_official_page(
        self,
        result: SocialEnrichmentResult,
        page_url: str,
        html: str,
        company: str,
        decision_name: str,
    ) -> None:
        soup = BeautifulSoup(html or "", "html.parser")
        text = soup.get_text(" ", strip=True)
        if any(term in normalize_text(page_url) for term in LEADERSHIP_TERMS):
            result.public_leadership_page_url = result.public_leadership_page_url or page_url

        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            label = anchor.get_text(" ", strip=True)
            absolute = urljoin(page_url, href)
            lowered = absolute.lower()
            if "linkedin.com/in/" in lowered:
                self._consider_decision_link(
                    result,
                    absolute,
                    source_url=page_url,
                    text=f"{label} {text[:1000]}",
                    company=company,
                    decision_name=decision_name,
                    official_source=True,
                    platform="linkedin",
                )
                continue
            if "instagram.com/" in lowered and decision_name and normalize_text(decision_name) in normalize_text(label):
                self._consider_decision_link(
                    result,
                    absolute,
                    source_url=page_url,
                    text=f"{label} {text[:1000]}",
                    company=company,
                    decision_name=decision_name,
                    official_source=True,
                    platform="instagram",
                )
                continue
            self._consider_company_social(result, absolute, page_url, company, f"{label} {text[:800]}", official_source=True)

    def _search_company_social(self, result: SocialEnrichmentResult, company: str, lead: Dict) -> None:
        if not company:
            return
        queries = [
            f'"{company}" LinkedIn',
            f'"{company}" Instagram',
            f'"{company}" Facebook',
            f'"{company}" official LinkedIn',
            f"site:linkedin.com/company {company}",
            f"site:instagram.com {company} real estate",
        ]
        for query in queries:
            for item in self._safe_search(query, lead):
                self._consider_company_social(result, item.url, item.url, company, f"{item.title} {item.snippet}", official_source=False)

    def _search_decision_maker(self, result: SocialEnrichmentResult, company: str, decision_name: str, lead: Dict) -> None:
        if not company:
            return
        names = [decision_name] if decision_name else []
        if not names:
            for title in ["CEO", "Founder"]:
                queries = [f'"{company}" {title} LinkedIn']
                for query in queries:
                    for item in self._safe_search(query, lead):
                        self._consider_decision_link(result, item.url, item.url, f"{item.title} {item.snippet}", company, "", False, "linkedin")
            return
        for name in names:
            queries = [
                f'"{name}" "{company}" LinkedIn',
                f"site:linkedin.com/in {name} {company}",
                f'"{name}" "{company}" real estate',
            ]
            for query in queries:
                for item in self._safe_search(query, lead):
                    self._consider_decision_link(result, item.url, item.url, f"{item.title} {item.snippet}", company, name, False, "linkedin")

    def _safe_search(self, query: str, lead: Dict) -> Iterable[SearchResult]:
        try:
            self.rate_limiter.wait("social_enrichment_search", float(lead.get("rate_limit_seconds") or 0))
            return self.search_connector.search(
                query,
                limit=5,
                country=lead.get("country") or "Global",
                request_type="social_enrichment",
                allow_paid_api=False,
            )
        except Exception:
            return []

    def _consider_company_social(
        self,
        result: SocialEnrichmentResult,
        url: str,
        source_url: str,
        company: str,
        text: str,
        official_source: bool,
    ) -> None:
        platform = self._platform(url)
        if not platform:
            return
        if platform == "linkedin" and "linkedin.com/company/" not in url.lower():
            return
        confidence = self._company_confidence(url, company, text, official_source)
        if confidence < 50:
            result.evidence.append(f"Rejected weak {platform} match: {url}")
            return
        self._set_company_platform(result, platform, url, confidence, source_url)

    def _consider_decision_link(
        self,
        result: SocialEnrichmentResult,
        url: str,
        source_url: str,
        text: str,
        company: str,
        decision_name: str,
        official_source: bool,
        platform: str,
    ) -> None:
        lowered = url.lower()
        if platform == "linkedin" and "linkedin.com/in/" not in lowered:
            return
        if platform == "instagram" and "instagram.com/" not in lowered:
            return
        confidence = self._decision_confidence(text, company, decision_name, official_source)
        if confidence < 50:
            result.evidence.append(f"Rejected weak decision-maker {platform} candidate: {url}")
            return
        status = "verified" if confidence >= 85 else "needs_manual_review"
        if platform == "linkedin" and confidence > result.decision_maker_linkedin_confidence:
            result.decision_maker_linkedin_url = url
            result.decision_maker_linkedin_confidence = confidence
            result.decision_maker_profile_source_url = source_url
            result.decision_maker_profile_status = status
        if platform == "instagram" and confidence > result.decision_maker_instagram_confidence:
            result.decision_maker_instagram_url = url
            result.decision_maker_instagram_confidence = confidence
            result.decision_maker_profile_source_url = source_url
            result.decision_maker_profile_status = status
        result.evidence.append(f"{platform} decision-maker candidate {url} scored {confidence} from {source_url}.")

    def _set_company_platform(self, result: SocialEnrichmentResult, platform: str, url: str, confidence: int, source_url: str) -> None:
        fields = {
            "linkedin": ("company_linkedin_url", "company_linkedin_confidence"),
            "instagram": ("company_instagram_url", "company_instagram_confidence"),
            "facebook": ("company_facebook_url", "company_facebook_confidence"),
            "x": ("company_x_url", "company_x_confidence"),
            "youtube": ("company_youtube_url", "company_youtube_confidence"),
        }
        url_field, confidence_field = fields[platform]
        if confidence > int(getattr(result, confidence_field) or 0):
            setattr(result, url_field, url)
            setattr(result, confidence_field, confidence)
            result.evidence.append(f"{platform} company page {url} scored {confidence} from {source_url}.")

    def _company_confidence(self, url: str, company: str, text: str, official_source: bool) -> int:
        if official_source:
            return 95
        score = 40
        normalized = normalize_text(f"{url} {text}")
        name_tokens = [token for token in normalize_text(company).split() if len(token) > 2]
        if name_tokens and all(token in normalized for token in name_tokens[:2]):
            score += 25
        if any(term in normalized for term in REAL_ESTATE_TERMS):
            score += 10
        if "official" in normalized:
            score += 8
        return min(88, score)

    def _decision_confidence(self, text: str, company: str, decision_name: str, official_source: bool) -> int:
        normalized = normalize_text(text)
        score = 55 if official_source else 45
        if decision_name and normalize_text(decision_name) in normalized:
            score += 25
        if company and any(token in normalized for token in normalize_text(company).split() if len(token) > 3):
            score += 12
        if any(title in normalized for title in DECISION_TITLES):
            score += 12
        if any(term in normalized for term in REAL_ESTATE_TERMS):
            score += 6
        return min(95, score)

    def _platform(self, url: str) -> Optional[str]:
        lowered = url.lower()
        for platform, markers in SOCIAL_PLATFORMS.items():
            if any(marker in lowered for marker in markers):
                return platform
        return None

    def _finalize_status(self, result: SocialEnrichmentResult) -> None:
        company_confidences = [
            result.company_linkedin_confidence,
            result.company_instagram_confidence,
            result.company_facebook_confidence,
            result.company_x_confidence,
            result.company_youtube_confidence,
        ]
        decision_confidences = [
            result.decision_maker_linkedin_confidence,
            result.decision_maker_instagram_confidence,
        ]
        if any(score >= 85 for score in [*company_confidences, *decision_confidences]):
            result.social_enrichment_status = "found_verified"
        elif any(score >= 50 for score in [*company_confidences, *decision_confidences]):
            result.social_enrichment_status = "found_needs_review"
        else:
            result.social_enrichment_status = "not_found"
        result.social_enrichment_notes = " | ".join(result.evidence[-8:])
