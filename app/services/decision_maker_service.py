from __future__ import annotations

import re
from typing import List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.decision_maker import DecisionMakerResult
from app.services.lead_validation_service import (
    choose_best_business_email,
    extract_best_phone,
    extract_decision_maker,
    extract_emails_from_text,
)
from app.services.decision_maker_extractor import (
    candidate_dicts,
    extract_decision_maker_candidates,
    is_valid_decision_maker_name,
    sanitize_decision_maker_name_title,
)


PAGE_KEYWORDS = [
    "about",
    "team",
    "leadership",
    "management",
    "founder",
    "chairman",
    "board",
    "directors",
    "contact",
    "press",
    "press-release",
    "press-releases",
    "news",
    "media",
    "media-room",
    "media-center",
    "newsroom",
    "announcements",
    "insights",
]

PRESS_NEWS_PATHS = [
    "/press",
    "/press-release",
    "/press-releases",
    "/news",
    "/media",
    "/media-room",
    "/media-center",
    "/newsroom",
    "/announcements",
    "/insights",
]

TITLE_TERMS = [
    "founder",
    "co-founder",
    "ceo",
    "chief",
    "chief executive officer",
    "owner",
    "managing director",
    "chairman",
    "director",
    "manager",
    "head",
    "principal",
    "broker owner",
    "president",
]

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{8,}\d)")
NAME_RE = r"([A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+){1,3})"
TITLE_RE = r"(Founder|Co-Founder|CEO|Chief|Chief Executive Officer|Owner|Managing Director|Chairman|Director|Manager|Head|Principal|Broker Owner|President)"


class DecisionMakerResearchService:
    def __init__(self, guard: SecurityGuard, rate_limiter: Optional[RateLimiter] = None):
        self.guard = guard
        connector = guard.connectors.get("decision_maker_research")
        self.rate_limiter = rate_limiter or RateLimiter(
            default_delay_seconds=connector.rate_limit_seconds if connector else 3.0
        )

    def research(self, website: str, confirmed: bool = True) -> DecisionMakerResult:
        try:
            self.guard.assert_source_allowed("decision_maker_research", confirmed=confirmed)
            base_url = self.guard.assert_public_page_allowed(website, confirmed=confirmed)
        except Exception as exc:
            return DecisionMakerResult(
                status="blocked",
                blocked_reason=str(exc),
                notes="Decision-maker research was blocked by the safety layer.",
            )

        pages_checked: List[str] = []
        try:
            home_html = self._fetch_page(base_url)
            pages = self._candidate_pages(base_url, home_html)
        except Exception as exc:
            return DecisionMakerResult(
                status="error",
                source_url=base_url,
                blocked_reason=str(exc),
                notes="Could not load the official website homepage.",
            )

        best_result = DecisionMakerResult(status="not_found", pages_checked=[])
        for page_url in pages[:10]:
            try:
                safe_url = self.guard.assert_public_page_allowed(page_url, confirmed=confirmed)
                if safe_url in pages_checked:
                    continue
                pages_checked.append(safe_url)
                html = self._fetch_page(safe_url)
                parsed = self._parse_page(safe_url, html)
                if parsed.public_email and not best_result.public_email:
                    best_result.public_email = parsed.public_email
                if parsed.public_phone and not best_result.public_phone:
                    best_result.public_phone = parsed.public_phone
                if parsed.name:
                    parsed.pages_checked = pages_checked
                    return parsed
            except Exception as exc:
                if self._should_stop_page_scan(exc):
                    break
                continue

        best_result.pages_checked = pages_checked
        best_result.notes = (
            "No founder/owner/CEO name was confidently found on official public pages. "
            "Public business email/phone may still be available."
        )
        if best_result.public_email or best_result.public_phone:
            best_result.status = "contact_only"
        return best_result

    def _should_stop_page_scan(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return any(token in message for token in ["http 401", "http 403", "http 429", "captcha", "blocked"])

    def _fetch_page(self, url: str) -> str:
        self.rate_limiter.wait(url)
        with httpx.Client(
            follow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        ) as client:
            response = client.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "text/html" not in content_type and "application/xhtml" not in content_type and content_type:
            raise ValueError(f"Unsupported content type for decision-maker research: {content_type}")
        return response.text

    def _candidate_pages(self, base_url: str, home_html: str) -> List[str]:
        soup = BeautifulSoup(home_html or "", "html.parser")
        pages = [base_url]
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            label = anchor.get_text(" ", strip=True).lower()
            lowered = href.lower()
            if "linkedin.com/in/" in lowered:
                continue
            if any(keyword in lowered or keyword in label for keyword in PAGE_KEYWORDS):
                absolute = urljoin(base_url, href)
                if self.guard.is_same_domain(base_url, absolute):
                    pages.append(absolute)
        for path in [
            "/about",
            "/about-us",
            "/team",
            "/leadership",
            "/management",
            "/contact",
            "/contact-us",
            *PRESS_NEWS_PATHS,
        ]:
            pages.append(urljoin(base_url, path))
        deduped: List[str] = []
        for page in pages:
            clean = page.split("#")[0].rstrip("/")
            if clean not in deduped:
                deduped.append(clean)
        return deduped

    def _parse_page(self, url: str, html: str) -> DecisionMakerResult:
        soup = BeautifulSoup(html or "", "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        email_result = choose_best_business_email(extract_emails_from_text(text), url, url)
        phone_result = extract_best_phone(text, None, url)
        decision_maker = extract_decision_maker(html, url)
        press_candidates = extract_decision_maker_candidates(html, url)
        high_confidence = next((candidate for candidate in press_candidates if candidate.confidence == "high"), None)
        medium_confidence = next((candidate for candidate in press_candidates if candidate.confidence == "medium"), None)
        name = decision_maker.name if decision_maker.confidence >= 70 else None
        title = decision_maker.title if decision_maker.confidence >= 70 else None
        email = email_result.email
        phone = phone_result.phone
        source_url = url if name or email or phone else None
        confidence = decision_maker.confidence if name else 0
        evidence_snippet = None
        if high_confidence:
            name = high_confidence.name
            title = high_confidence.title
            source_url = high_confidence.source_url
            confidence = 90
            evidence_snippet = high_confidence.evidence_snippet
        elif medium_confidence and not name:
            source_url = medium_confidence.source_url
            confidence = 60
            evidence_snippet = medium_confidence.evidence_snippet
        status = "found" if name else "contact_only" if email or phone else "not_found"
        notes = (
            "Decision-maker information found on an official public company press/news page."
            if high_confidence
            else "Decision-maker information found on an official public company page."
            if name
            else "Only public business contact information found on this page."
            if email or phone
            else "No confident decision-maker signal found on this page."
        )
        return DecisionMakerResult(
            status=status,
            name=name,
            title=title,
            source_url=source_url,
            confidence=confidence,
            public_email=email,
            public_phone=phone,
            notes=notes,
            pages_checked=[url],
            evidence_snippet=evidence_snippet,
            additional_decision_makers=candidate_dicts(press_candidates[1:] if high_confidence else press_candidates),
        )

    def _extract_name_and_title(self, text: str) -> Tuple[Optional[str], Optional[str]]:
        patterns = [
            re.compile(NAME_RE + r".{0,80}\b" + TITLE_RE + r"\b", re.I),
            re.compile(r"\b" + TITLE_RE + r"\b.{0,80}" + NAME_RE, re.I),
        ]
        for pattern in patterns:
            for match in pattern.finditer(text):
                groups = match.groups()
                if len(groups) >= 2:
                    first, second = groups[0], groups[-1]
                    if self._looks_like_title(first):
                        title, name = first, second
                    else:
                        name, title = first, second
                    sanitized = sanitize_decision_maker_name_title(name, title, context=text)
                    if sanitized:
                        return sanitized
        return None, None

    def _clean_person_name(self, name: str) -> str:
        sanitized = sanitize_decision_maker_name_title(name, "Director", context=name)
        if sanitized:
            return sanitized[0]
        clean = re.sub(r"\s+", " ", name or "").strip()
        for title in TITLE_TERMS:
            clean = re.sub(rf"\b{re.escape(title)}\b.*$", "", clean, flags=re.I).strip()
        return clean

    def _extract_public_email(self, text: str) -> Optional[str]:
        emails = EMAIL_RE.findall(text or "")
        blocked_prefixes = ("noreply@", "no-reply@", "privacy@", "abuse@")
        for email in emails:
            lowered = email.lower()
            if lowered.startswith(blocked_prefixes):
                continue
            return email
        return None

    def _extract_public_phone(self, text: str) -> Optional[str]:
        for phone in PHONE_RE.findall(text or ""):
            digits = re.sub(r"\D+", "", phone)
            if 8 <= len(digits) <= 15:
                return phone.strip()
        return None

    def _looks_like_title(self, value: str) -> bool:
        return value.strip().lower() in TITLE_TERMS

    def _normalize_title(self, title: str) -> str:
        lowered = title.strip().lower()
        for term in TITLE_TERMS:
            if lowered == term:
                return term.title() if term != "ceo" else "CEO"
        return title.strip()

    def _valid_person_name(self, name: str) -> bool:
        return is_valid_decision_maker_name(name)
