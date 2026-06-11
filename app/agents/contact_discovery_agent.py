from __future__ import annotations

import re
from typing import Iterable, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.connectors.smart_web_search_connector import SmartWebSearchConnector
from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.global_research import ContactDiscoveryResult, ResearchTarget
from app.services.lead_validation_service import (
    assess_contact_path,
    choose_best_business_email,
    extract_best_phone,
    extract_emails_from_html,
    extract_emails_from_text,
    normalize_whatsapp_url,
    select_best_contact_path,
)
from app.services.email_verification_service import EmailVerificationService, apply_email_verification_to_contact


GENERIC_EMAIL_PREFIXES = (
    "info",
    "sales",
    "hello",
    "contact",
    "enquiry",
    "enquiries",
    "marketing",
    "partnership",
    "partnerships",
    "office",
)
CONTACT_PATH_HINTS = [
    "contact",
    "contact-us",
    "about",
    "about-us",
    "team",
    "leadership",
    "management",
    "project",
    "projects",
    "enquire",
    "enquiry",
    "inquiry",
    "register-interest",
    "register interest",
    "sales",
    "privacy",
    "legal",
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
TARGETED_CONTACT_PATHS = [
    "/contact",
    "/contact-us",
    "/enquire",
    "/enquiry",
    "/inquiry",
    "/register-interest",
    "/sales",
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


class ContactDiscoveryAgent:
    """Finds public company-level contact paths from allowed public pages."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        connector = guard.connectors.get("public_website")
        self.rate_limiter = RateLimiter(default_delay_seconds=connector.rate_limit_seconds if connector else 3.0)
        self.search_connector = SmartWebSearchConnector(guard.conn)
        self.email_verifier = EmailVerificationService()

    def discover(
        self,
        official_website: str,
        target: ResearchTarget,
        company_name: str = "",
        homepage_html: Optional[str] = None,
        confirmed: bool = True,
        run_secondary_search: bool = False,
    ) -> ContactDiscoveryResult:
        base_url = self.guard.assert_public_page_allowed(official_website, confirmed=confirmed)
        pages = self._candidate_pages(base_url, homepage_html, target.max_pages_per_website)
        result = ContactDiscoveryResult()
        html_by_page = {}
        if homepage_html:
            html_by_page[base_url.rstrip("/")] = homepage_html

        for page_url in pages:
            try:
                allowed_page = self.guard.assert_public_page_allowed(page_url, confirmed=confirmed)
                if allowed_page.rstrip("/") not in html_by_page:
                    self.rate_limiter.wait(allowed_page, target.rate_limit_seconds)
                    html_by_page[allowed_page.rstrip("/")] = self._fetch_html(allowed_page)
                self._merge_result(
                    result,
                    self.extract_from_html(allowed_page, html_by_page[allowed_page.rstrip("/")], target.country),
                )
                result.pages_checked.append(allowed_page)
                if allowed_page not in result.source_urls:
                    result.source_urls.append(allowed_page)
            except Exception as exc:
                result.notes.append(f"Skipped {page_url}: {exc}")
                log_activity(
                    self.guard.conn,
                    "contact_page_skipped",
                    f"Contact discovery skipped a page: {exc}",
                    source="global_lead_hunter",
                    metadata={"url": page_url},
                )
                if self._should_stop_page_scan(exc):
                    result.notes.append(
                        "Stopped additional contact-page checks for this website after a rate-limit/block response."
                    )
                    log_activity(
                        self.guard.conn,
                        "contact_discovery_stopped",
                        "Stopped contact discovery for this website after a rate-limit/block response.",
                        source="global_lead_hunter",
                        metadata={"url": page_url, "reason": str(exc)},
                    )
                    break

        if not result.public_email and run_secondary_search and company_name:
            self._secondary_contact_search(result, company_name, base_url, target)

        self._verify_discovered_email(result)
        self._finalize_contact_path(result)
        log_activity(
            self.guard.conn,
            "contact_discovery",
            "Public business contact discovery completed.",
            source="global_lead_hunter",
            metadata={
                "website": official_website,
                "email_status": result.email_status,
                "phone_status": result.phone_status,
                "contact_path": result.contact_path,
                "contact_path_type": result.contact_path_type,
                "contact_path_quality": result.contact_path_quality,
                "pages_checked": result.pages_checked,
            },
        )
        return result

    def retry_missing_contact(
        self,
        official_website: str,
        target: ResearchTarget,
        homepage_html: Optional[str] = None,
        confirmed: bool = True,
    ) -> ContactDiscoveryResult:
        base_url = self.guard.assert_public_page_allowed(official_website, confirmed=confirmed)
        result = ContactDiscoveryResult()
        pages = self._targeted_pages(base_url, homepage_html)
        html_by_page = {}
        if homepage_html:
            html_by_page[base_url.rstrip("/")] = homepage_html
        log_activity(
            self.guard.conn,
            "contact_discovery_retry",
            "Retrying targeted contact discovery for a high-confidence company with no contact path.",
            source="global_lead_hunter",
            metadata={"website": official_website, "pages": pages},
        )
        for page_url in pages:
            try:
                allowed_page = self.guard.assert_public_page_allowed(page_url, confirmed=confirmed)
                if allowed_page.rstrip("/") not in html_by_page:
                    self.rate_limiter.wait(allowed_page, target.rate_limit_seconds)
                    html_by_page[allowed_page.rstrip("/")] = self._fetch_html(allowed_page)
                self._merge_result(
                    result,
                    self.extract_from_html(allowed_page, html_by_page[allowed_page.rstrip("/")], target.country),
                )
                result.pages_checked.append(allowed_page)
                if allowed_page not in result.source_urls:
                    result.source_urls.append(allowed_page)
                if result.contact_path_quality in {"strong", "medium"}:
                    break
            except Exception as exc:
                result.notes.append(f"Retry skipped {page_url}: {exc}")
                if self._should_stop_page_scan(exc):
                    break
        self._verify_discovered_email(result)
        self._finalize_contact_path(result)
        return result

    def extract_from_html(self, page_url: str, html: str, country: Optional[str] = None) -> ContactDiscoveryResult:
        soup = BeautifulSoup(html or "", "html.parser")
        text = soup.get_text(" ", strip=True)
        result = ContactDiscoveryResult()
        email_result = choose_best_business_email(extract_emails_from_html(html), page_url, page_url)
        result.public_email = email_result.email
        result.email_status = email_result.status
        result.email_contact_intent = email_result.contact_intent
        result.email_source_url = email_result.source_url
        result.email_confidence_score = email_result.confidence
        phone_result = extract_best_phone(text, country, page_url)
        result.public_phone = phone_result.phone
        result.phone_status = phone_result.status
        result.phone_source_url = phone_result.source_url
        result.phone_confidence_score = phone_result.confidence

        for form in soup.find_all("form"):
            action = str(form.get("action") or "").strip()
            if action or any(field.name in {"input", "textarea", "select"} for field in form.find_all()):
                form_url = urljoin(page_url, action) if action else page_url
                before = (result.contact_form_url, result.inquiry_form_url, result.crm_form_url)
                self._assign_form_url(result, form_url)
                after = (result.contact_form_url, result.inquiry_form_url, result.crm_form_url)
                if after != before:
                    break

        address_node = soup.find("address")
        if address_node:
            result.sales_office_address = address_node.get_text(" ", strip=True)[:300]

        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            lower = href.lower()
            absolute = urljoin(page_url, href)
            if "wa.me/" in lower or "api.whatsapp.com" in lower or "whatsapp" in lower:
                clean_whatsapp = normalize_whatsapp_url(absolute)
                if clean_whatsapp:
                    result.whatsapp_url = clean_whatsapp
                    result.whatsapp_source_url = page_url
            elif lower.startswith("tel:"):
                phone_result = extract_best_phone(href.replace("tel:", ""), country, page_url)
                if phone_result.phone and phone_result.confidence > result.phone_confidence_score:
                    result.public_phone = phone_result.phone
                    result.phone_status = phone_result.status
                    result.phone_source_url = phone_result.source_url
                    result.phone_confidence_score = phone_result.confidence
            elif "linkedin.com/company" in lower:
                result.company_linkedin_url = absolute
            elif "linkedin.com/in/" in lower:
                result.notes.append("Personal LinkedIn profile link ignored.")
            elif "facebook.com" in lower:
                result.facebook_url = absolute
            elif "instagram.com" in lower:
                result.instagram_url = absolute
            elif any(term in lower for term in ["contact", "enquiry", "inquiry", "register-interest", "salesforce", "hubspot", "zoho", "/crm"]):
                self._assign_form_url(result, absolute)

        self._finalize_contact_path(result)
        return result

    def _candidate_pages(self, base_url: str, homepage_html: Optional[str], max_pages: int) -> List[str]:
        pages: List[str] = [base_url.rstrip("/")]
        if homepage_html:
            soup = BeautifulSoup(homepage_html, "html.parser")
            for anchor in soup.find_all("a", href=True):
                href = str(anchor["href"]).strip()
                label = anchor.get_text(" ", strip=True).lower()
                absolute = urljoin(base_url, href)
                if not self.guard.is_same_domain(base_url, absolute):
                    continue
                combined = f"{href.lower()} {label}"
                if any(hint in combined for hint in CONTACT_PATH_HINTS) and absolute not in pages:
                    pages.append(absolute)
                if len(pages) >= max_pages:
                    break
        for path in [*TARGETED_CONTACT_PATHS, "/about", "/about-us", "/team", "/leadership", *PRESS_NEWS_PATHS]:
            if len(pages) >= max_pages:
                break
            absolute = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
            if absolute not in pages:
                pages.append(absolute)
        return pages[: max(1, max_pages)]

    def _targeted_pages(self, base_url: str, homepage_html: Optional[str]) -> List[str]:
        pages = [urljoin(base_url.rstrip("/") + "/", path.lstrip("/")) for path in TARGETED_CONTACT_PATHS]
        if homepage_html:
            soup = BeautifulSoup(homepage_html, "html.parser")
            for anchor in soup.find_all("a", href=True):
                href = str(anchor["href"]).strip()
                label = anchor.get_text(" ", strip=True).lower()
                combined = f"{href.lower()} {label}"
                if any(hint in combined for hint in CONTACT_PATH_HINTS):
                    absolute = urljoin(base_url, href)
                    if self.guard.is_same_domain(base_url, absolute):
                        pages.append(absolute)
        deduped = []
        for page in pages:
            clean = page.split("#")[0].rstrip("/")
            if clean not in deduped:
                deduped.append(clean)
        return deduped[:10]

    def _fetch_html(self, url: str) -> str:
        with httpx.Client(
            follow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        ) as client:
            response = client.get(url)
        if response.status_code >= 400:
            raise ValueError(f"HTTP {response.status_code}")
        return response.text

    def _should_stop_page_scan(self, exc: Exception) -> bool:
        message = str(exc).lower()
        return any(token in message for token in ["http 401", "http 403", "http 429", "captcha", "blocked"])

    def _secondary_contact_search(
        self,
        result: ContactDiscoveryResult,
        company_name: str,
        official_website: str,
        target: ResearchTarget,
    ) -> None:
        domain = urlparse(official_website).netloc.replace("www.", "")
        queries = [
            f'"{company_name}" contact',
            f'"{company_name}" email',
            f'"{company_name}" sales email',
            f'"{company_name}" phone',
            f'"{company_name}" WhatsApp',
            f"site:{domain} email",
            f"site:{domain} contact",
            f"site:{domain} sales",
        ]
        for query in queries[:3 if target.research_depth == "fast" else 8]:
            try:
                self.rate_limiter.wait("secondary_contact_search", target.rate_limit_seconds)
                search_results = self.search_connector.search(
                    query,
                    limit=5,
                    country=target.country,
                    request_type="secondary_contact_validation",
                    allow_paid_api=False,
                )
            except Exception as exc:
                result.notes.append(f"Secondary search failed for {query}: {exc}")
                continue
            result.notes.append(f"Secondary search checked: {query}")
            for item in search_results:
                result.source_urls.append(item.url)
                text = f"{item.title} {item.snippet}"
                email = choose_best_business_email(extract_emails_from_text(text), official_website, item.url)
                if email.email and email.confidence > result.email_confidence_score:
                    result.public_email = email.email
                    result.email_status = email.status
                    result.email_contact_intent = email.contact_intent
                    result.email_source_url = email.source_url
                    result.email_confidence_score = email.confidence
                phone = extract_best_phone(text, target.country, item.url)
                if phone.phone and phone.confidence > result.phone_confidence_score:
                    result.public_phone = phone.phone
                    result.phone_status = phone.status
                    result.phone_source_url = phone.source_url
                    result.phone_confidence_score = phone.confidence
            if result.public_email:
                break

    def _extract_emails(self, text: str, soup: BeautifulSoup) -> List[str]:
        emails = self._extract_emails_from_text(text)
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            if href.lower().startswith("mailto:"):
                emails.extend(self._extract_emails_from_text(href[7:].split("?")[0]))
        return sorted(set(emails))

    def _extract_emails_from_text(self, text: str) -> List[str]:
        return extract_emails_from_text(text)

    def _choose_email(self, emails: Iterable[str], domain: str) -> Optional[str]:
        result = choose_best_business_email(emails, f"https://{domain}", f"https://{domain}")
        return result.email

    def _extract_phone(self, text: str) -> Optional[str]:
        return extract_best_phone(text, None, "").phone

    def _merge_result(self, base: ContactDiscoveryResult, update: ContactDiscoveryResult) -> None:
        if update.public_email and update.email_confidence_score > base.email_confidence_score:
            base.public_email = update.public_email
            base.email_status = update.email_status
            base.email_contact_intent = update.email_contact_intent
            base.email_source_url = update.email_source_url
            base.email_confidence_score = update.email_confidence_score
            base.email_verification_status = update.email_verification_status
            base.email_verification_checked_at = update.email_verification_checked_at
            base.email_verification_notes = update.email_verification_notes
            base.email_verification_mx_host = update.email_verification_mx_host
            base.email_verification_smtp_code = update.email_verification_smtp_code
        if update.public_phone and update.phone_confidence_score > base.phone_confidence_score:
            base.public_phone = update.public_phone
            base.phone_status = update.phone_status
            base.phone_source_url = update.phone_source_url
            base.phone_confidence_score = update.phone_confidence_score
        for field in [
            "whatsapp_url",
            "whatsapp_source_url",
            "contact_form_url",
            "inquiry_form_url",
            "crm_form_url",
            "company_linkedin_url",
            "facebook_url",
            "instagram_url",
            "sales_office_address",
        ]:
            if not getattr(base, field) and getattr(update, field):
                setattr(base, field, getattr(update, field))
        base.notes.extend(note for note in update.notes if note not in base.notes)
        base.source_urls.extend(url for url in update.source_urls if url not in base.source_urls)
        base.email_status = base.email_status if base.public_email else "not_found_publicly"
        base.phone_status = base.phone_status if base.public_phone else "not_found_publicly"
        self._finalize_contact_path(base)

    def _verify_discovered_email(self, result: ContactDiscoveryResult) -> None:
        if not result.public_email:
            result.email_verification_status = "not_checked"
            return
        try:
            verification = self.email_verifier.verify_sync(result.public_email)
            apply_email_verification_to_contact(result, verification)
        except Exception as exc:
            verification = self.email_verifier._result(
                result.public_email,
                "error",
                notes=f"Email verification failed safely: {type(exc).__name__}.",
            )
            apply_email_verification_to_contact(result, verification)

    def _finalize_contact_path(self, result: ContactDiscoveryResult) -> None:
        selection = select_best_contact_path(
            contact_path=result.contact_path,
            public_email=result.public_email,
            email_source_url=result.email_source_url,
            email_contact_intent=result.email_contact_intent,
            public_phone=result.public_phone,
            phone_source_url=result.phone_source_url,
            whatsapp_url=result.whatsapp_url,
            whatsapp_source_url=result.whatsapp_source_url,
            contact_form_url=result.contact_form_url,
            inquiry_form_url=result.inquiry_form_url,
            crm_form_url=result.crm_form_url,
            company_linkedin_url=result.company_linkedin_url,
            facebook_url=result.facebook_url,
            instagram_url=result.instagram_url,
            email_confidence_score=result.email_confidence_score,
            phone_confidence_score=result.phone_confidence_score,
        )
        result.best_contact_path = selection.best_contact_path
        result.best_contact_path_type = selection.best_contact_path_type
        result.best_contact_path_quality = selection.best_contact_path_quality
        result.best_contact_source_url = selection.best_contact_source_url
        result.contact_path = selection.best_contact_path
        result.contact_path_type = selection.best_contact_path_type
        result.contact_path_quality = selection.best_contact_path_quality

    def _assign_form_url(self, result: ContactDiscoveryResult, form_url: str) -> None:
        assessment = assess_contact_path(contact_path=form_url)
        if assessment.contact_path_type == "contact_form" and not result.contact_form_url:
            result.contact_form_url = form_url
        elif assessment.contact_path_type == "inquiry_form" and not result.inquiry_form_url:
            result.inquiry_form_url = form_url
        elif assessment.contact_path_type == "crm_form" and not result.crm_form_url:
            result.crm_form_url = form_url
        elif assessment.contact_path_type == "weak_generic_url" and not result.contact_path:
            result.contact_path = form_url
