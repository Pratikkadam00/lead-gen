from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.core.config import ENABLE_PLAYWRIGHT, REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.audit import WebsiteAuditResult

try:  # Optional. The app works with httpx fallback if browsers are not installed.
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None


CONTACT_KEYWORDS = ["contact", "enquiry", "inquiry", "schedule", "book", "visit", "callback"]
CTA_KEYWORDS = [
    "enquire",
    "enquiry",
    "book a site visit",
    "schedule a visit",
    "request callback",
    "contact sales",
    "get brochure",
    "download brochure",
    "talk to us",
]
LUXURY_TERMS = [
    "luxury",
    "premium",
    "ultra luxury",
    "signature",
    "villa",
    "penthouse",
    "estate",
    "residences",
    "5 cr",
    "5cr",
    "crore",
]
PROJECT_TERMS = ["new launch", "project", "projects", "residences", "tower", "phase", "possession"]
LAUNCH_SIGNAL_TERMS = [
    "new launch",
    "register interest",
    "register your interest",
    "new project",
    "off-plan",
    "off plan",
    "pre-launch",
    "pre launch",
    "coming soon",
    "expression of interest",
    "eoi",
    "payment plan",
    "post handover",
]
CHAT_TERMS = ["intercom", "drift", "tawk.to", "zendesk", "livechat", "crisp.chat", "freshchat"]
BOT_TERMS = ["chatbot", "botpress", "dialogflow", "wati", "aisensy", "gupshup"]
BOOKING_TERMS = [
    "calendly",
    "hubspot meetings",
    "book appointment",
    "schedule appointment",
    "book a viewing",
    "book viewing",
    "schedule a viewing",
    "schedule viewing",
    "book a visit",
    "book site visit",
    "schedule a visit",
    "schedule site visit",
    "arrange a viewing",
    "arrange viewing",
    "book consultation",
]
AUTOMATION_TERMS = [
    "crm",
    "automated follow",
    "instant callback",
    "auto response",
    "lead routing",
    "qualification",
    "qualified appointment",
    "instant response",
    "appointment routing",
]
AD_TRACKING_TERMS = ["fbq(", "facebook pixel", "gtag(", "google ads", "googletagmanager", "meta pixel"]


@dataclass
class FetchResult:
    url: str
    html: str
    status_code: Optional[int]
    elapsed_ms: Optional[int]
    error: Optional[str] = None


class WebsiteAuditService:
    def __init__(
        self,
        guard: SecurityGuard,
        rate_limiter: Optional[RateLimiter] = None,
        browser_mode: str = "headless",
        page_load_timeout_seconds: Optional[float] = None,
        selector_timeout_seconds: Optional[float] = None,
    ):
        self.guard = guard
        self.rate_limiter = rate_limiter or RateLimiter()
        self.browser_mode = browser_mode
        self.page_load_timeout_seconds = float(page_load_timeout_seconds or REQUEST_TIMEOUT_SECONDS)
        self.selector_timeout_seconds = float(selector_timeout_seconds or 8)

    def audit(self, website: str, confirmed: bool = True) -> WebsiteAuditResult:
        try:
            self.guard.assert_source_allowed("public_website", confirmed=confirmed)
            url = self.guard.assert_public_page_allowed(website, confirmed=confirmed)
        except Exception as exc:
            return WebsiteAuditResult(
                website=website,
                load_status="blocked",
                summary=f"Website audit was blocked: {exc}",
                lead_capture_gap="Website could not be audited because the safety layer blocked access.",
                errors=[str(exc)],
            )

        self.rate_limiter.wait(url)
        fetch = self._fetch_with_retries(url)
        if fetch.error:
            return WebsiteAuditResult(
                website=url,
                load_status="error",
                http_status=fetch.status_code,
                response_time_ms=fetch.elapsed_ms,
                summary=f"Website could not be audited cleanly: {fetch.error}",
                lead_capture_gap="Website did not load reliably enough to evaluate lead capture.",
                errors=[fetch.error],
            )

        html = fetch.html or ""
        if self._looks_blocked(html):
            return WebsiteAuditResult(
                website=url,
                load_status="blocked",
                http_status=fetch.status_code,
                response_time_ms=fetch.elapsed_ms,
                summary="Website appears to show a bot block, captcha, or access restriction. The audit stopped.",
                lead_capture_gap="Unable to evaluate lead capture without bypassing access controls.",
                errors=["Blocked/captcha/access restriction detected."],
            )

        return self._parse_audit(url, html, fetch)

    def _fetch_with_retries(self, url: str, retries: int = 2) -> FetchResult:
        last_result = FetchResult(url=url, html="", status_code=None, elapsed_ms=None)
        for attempt in range(retries + 1):
            last_result = self._fetch_once(url)
            if not last_result.error:
                return last_result
            if last_result.status_code in {401, 403, 429} or self._blocked_error(last_result.error):
                return last_result
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
        return last_result

    def _blocked_error(self, error: str | None) -> bool:
        lowered = (error or "").lower()
        return any(token in lowered for token in ["http 401", "http 403", "http 429", "captcha", "blocked"])

    def _fetch_once(self, url: str) -> FetchResult:
        if (ENABLE_PLAYWRIGHT or self.browser_mode in {"headless", "headed"}) and sync_playwright is not None:
            browser_result = self._fetch_with_playwright(url)
            if not browser_result.error:
                return browser_result
        started = time.monotonic()
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=self.page_load_timeout_seconds,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            ) as client:
                response = client.get(url)
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if response.status_code >= 400:
                return FetchResult(
                    url=str(response.url),
                    html=response.text,
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                    error=f"HTTP {response.status_code}",
                )
            return FetchResult(
                url=str(response.url),
                html=response.text,
                status_code=response.status_code,
                elapsed_ms=elapsed_ms,
            )
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return FetchResult(url=url, html="", status_code=None, elapsed_ms=elapsed_ms, error=str(exc))

    def _fetch_with_playwright(self, url: str) -> FetchResult:
        started = time.monotonic()
        browser = None
        page = None
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=self.browser_mode != "headed")
                page = browser.new_page(user_agent=USER_AGENT)
                page.set_default_timeout(int(self.selector_timeout_seconds * 1000))
                response = page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=int(self.page_load_timeout_seconds * 1000),
                )
                page.wait_for_timeout(min(1000, int(self.selector_timeout_seconds * 1000)))
                html = page.content()
                status = response.status if response else None
                page.close()
                browser.close()
                page = None
                browser = None
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if status and status >= 400:
                return FetchResult(url=url, html=html, status_code=status, elapsed_ms=elapsed_ms, error=f"HTTP {status}")
            return FetchResult(url=url, html=html, status_code=status, elapsed_ms=elapsed_ms)
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            message = str(exc)
            lowered = message.lower()
            if "executable doesn't exist" in lowered or "playwright install" in lowered:
                message = (
                    "Playwright Chromium is not installed. Run: "
                    ".\\.venv\\Scripts\\python.exe -m playwright install chromium"
                )
            return FetchResult(url=url, html="", status_code=None, elapsed_ms=elapsed_ms, error=message)
        finally:
            try:
                if page is not None:
                    page.close()
            except Exception:
                pass
            try:
                if browser is not None:
                    browser.close()
            except Exception:
                pass

    def _parse_audit(self, url: str, html: str, fetch: FetchResult) -> WebsiteAuditResult:
        soup = BeautifulSoup(html, "html.parser")
        lower_html = html.lower()
        text = soup.get_text(" ", strip=True)
        lower_text = text.lower()
        above_fold = lower_text[:2500] + lower_html[:5000]
        forms = soup.find_all("form")
        inputs = soup.find_all(["input", "textarea", "select"])

        contact_page = self._find_contact_page(url, soup)
        email = self._find_email(text)
        phone = self._find_phone(text)
        whatsapp = self._find_whatsapp(url, soup)

        has_contact_form = bool(forms) or any(
            term in lower_html for term in ["type=\"email\"", "name=\"phone\"", "name=\"mobile\""]
        )
        has_whatsapp = bool(whatsapp) or "whatsapp" in lower_html or "wa.me/" in lower_html
        has_live_chat = any(term in lower_html for term in CHAT_TERMS)
        has_chatbot = any(term in lower_html for term in BOT_TERMS) or "chat bot" in lower_text
        has_booking = any(term in lower_html for term in BOOKING_TERMS) or any(
            term in lower_text for term in ["book a site visit", "schedule a visit", "book now"]
        )
        has_launch_signal = any(term in lower_text or term in lower_html for term in LAUNCH_SIGNAL_TERMS)
        has_projects = has_launch_signal or any(term in lower_text for term in PROJECT_TERMS)
        has_clear_ctas = any(term in lower_text for term in CTA_KEYWORDS)
        has_above_fold_capture = any(term in above_fold for term in CTA_KEYWORDS) and (
            has_contact_form or has_whatsapp
        )
        has_automation = any(term in lower_html for term in AUTOMATION_TERMS)
        forms_too_basic = bool(forms) and len(inputs) <= 3 and not has_booking and not has_chatbot
        mobile_friendly = bool(soup.find("meta", attrs={"name": "viewport"}))
        premium_brand_signal = any(term in lower_text for term in LUXURY_TERMS)
        ad_tracking_signal = any(term in lower_html for term in AD_TRACKING_TERMS)
        weak_capture = not has_above_fold_capture or (not has_booking and not has_chatbot and not has_live_chat)

        result = WebsiteAuditResult(
            website=url,
            load_status="completed",
            http_status=fetch.status_code,
            response_time_ms=fetch.elapsed_ms,
            is_slow=bool(fetch.elapsed_ms and fetch.elapsed_ms > 3000),
            has_contact_form=has_contact_form,
            has_whatsapp=has_whatsapp,
            has_live_chat=has_live_chat,
            has_booking=has_booking,
            has_projects=has_projects,
            has_clear_ctas=has_clear_ctas,
            has_above_fold_capture=has_above_fold_capture,
            has_automation_indicators=has_automation,
            has_chatbot=has_chatbot,
            forms_too_basic=forms_too_basic,
            phone_hard_to_find=not bool(phone),
            mobile_friendly=mobile_friendly,
            premium_brand_signal=premium_brand_signal,
            advertising_loss_risk=bool(ad_tracking_signal and weak_capture),
            contact_page_url=contact_page,
            discovered_email=email,
            discovered_phone=phone,
            discovered_whatsapp=whatsapp,
            raw_signals={
                "forms_count": len(forms),
                "inputs_count": len(inputs),
                "title": (soup.title.string.strip() if soup.title and soup.title.string else ""),
                "ad_tracking_signal": ad_tracking_signal,
                "launch_signal": has_launch_signal,
            },
        )
        result.lead_capture_gap = self._build_gap(result)
        result.summary = self._build_summary(result)
        return result

    def _find_contact_page(self, url: str, soup: BeautifulSoup) -> Optional[str]:
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            label = anchor.get_text(" ", strip=True).lower()
            lowered = href.lower()
            if any(keyword in lowered or keyword in label for keyword in CONTACT_KEYWORDS):
                absolute = urljoin(url, href)
                try:
                    if self.guard.is_same_domain(url, absolute):
                        return absolute
                except Exception:
                    continue
        return None

    def _find_email(self, text: str) -> Optional[str]:
        match = re.search(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", text, flags=re.I)
        return match.group(0) if match else None

    def _find_phone(self, text: str) -> Optional[str]:
        match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|\+?\d[\d\s().-]{8,}\d", text)
        return match.group(0) if match else None

    def _find_whatsapp(self, url: str, soup: BeautifulSoup) -> Optional[str]:
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            lowered = href.lower()
            if "wa.me/" in lowered or "api.whatsapp.com" in lowered or "whatsapp" in lowered:
                return urljoin(url, href)
        return None

    def _looks_blocked(self, html: str) -> bool:
        lowered = (html or "").lower()
        blocked_terms = ["captcha", "access denied", "verify you are human", "unusual traffic"]
        return any(term in lowered for term in blocked_terms)

    def _build_gap(self, result: WebsiteAuditResult) -> str:
        gaps = []
        launch_signal = bool((result.raw_signals or {}).get("launch_signal"))
        if launch_signal and not result.has_booking:
            gaps.append("new-launch or register-interest content is visible, but no appointment booking path is clearly shown")
        if result.has_projects and not result.has_above_fold_capture:
            gaps.append("project or property pages are visible, but no strong above-the-fold lead capture is clear")
        if result.has_whatsapp and not result.has_automation_indicators:
            gaps.append("WhatsApp is visible, but structured qualification or appointment routing is not clearly shown")
        if result.has_contact_form and not result.has_booking and not result.has_live_chat and not result.has_chatbot:
            gaps.append("website contact form is visible, but no instant response or appointment booking path is clear")
        if result.advertising_loss_risk:
            gaps.append("paid traffic or tracking is visible, but response and booking automation are not clear")
        if not result.has_above_fold_capture:
            gaps.append("no strong above-the-fold lead capture")
        if not result.has_booking:
            gaps.append("no visible appointment booking")
        if not result.has_live_chat and not result.has_chatbot:
            gaps.append("no visible instant response or chat system")
        if result.forms_too_basic:
            gaps.append("forms appear basic and likely depend on manual follow-up")
        if result.phone_hard_to_find:
            gaps.append("phone contact is hard to find")
        if result.is_slow:
            gaps.append("site appears slow")
        gaps = list(dict.fromkeys(gaps))
        return ", ".join(gaps) if gaps else "lead capture is present, but follow-up automation is not clearly visible"

    def _build_summary(self, result: WebsiteAuditResult) -> str:
        positives = []
        if result.has_projects:
            positives.append("project or listing content")
        if result.premium_brand_signal:
            positives.append("premium positioning signals")
        if result.has_contact_form:
            positives.append("a contact form")
        if result.has_whatsapp:
            positives.append("a WhatsApp CTA")

        positive_text = ", ".join(positives) if positives else "a public website"
        summary = f"Website has {positive_text}, but {result.lead_capture_gap}."
        if result.advertising_loss_risk:
            summary += (
                " The page also shows ad/analytics tracking signals, so paid inquiries may lose value "
                "if response and booking are manual."
            )
        return summary
