from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from app.core.config import USER_AGENT
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.services.lead_validation_service import clean_company_name, is_generic_company_name


PORTAL_SEED_URLS = {
    "united arab emirates": [
        "https://www.propertyfinder.ae/en/new-projects/dev-list/uae/",
        "https://www.bayut.com/developers/",
    ],
    "uae": [
        "https://www.propertyfinder.ae/en/new-projects/dev-list/uae/",
        "https://www.bayut.com/developers/",
    ],
    "india": [
        "https://www.99acres.com/builders",
        "https://www.magicbricks.com/builders-in-Mumbai",
    ],
}

PORTAL_HOSTS = {
    "propertyfinder.ae",
    "bayut.com",
    "99acres.com",
    "magicbricks.com",
}

SKIP_EXTERNAL_HOSTS = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "youtu.be",
    "wa.me",
    "api.whatsapp.com",
}

NAME_STOPWORDS = {
    "view",
    "website",
    "official website",
    "learn more",
    "contact",
    "details",
    "new projects",
    "developers",
    "builders",
    "top 5 developers",
    "top real estate developers in uae",
    "by units sold",
    "by units delivered",
    "access denied",
    "oops. some thing went wrong. please use browser's back button to go back to previous page",
    "propertyfinder",
    "maps",
    "off-plan",
    "offplan",
    "dubai",
    "mumbai",
    "developer lounge",
    "owner properties",
    "verified properties",
    "requested properties",
    "contacted properties",
    "cooperative group housing society",
    "magicbricks",
}


@dataclass
class PortalSeedAgent:
    """Extract public developer/agency seed companies from approved portal pages.

    Portal seeds are only discovery hints. Returned URLs still flow through the
    normal official website verification, contact validation, memory, and export
    quality gates.
    """

    guard: SecurityGuard
    timeout_ms: int = 30000

    async def fetch_portal_companies(
        self,
        country: str,
        city: str | None,
        max_results: int = 100,
    ) -> List[Dict[str, Any]]:
        portals = self._portal_urls(country)
        if not portals:
            log_activity(
                self.guard.conn,
                "portal_seed_country_skipped",
                "No approved portal seed mapping exists for this country.",
                source="portal_seed_agent",
                metadata={"country": country, "city": city},
            )
            return []

        results: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for portal_url in portals:
            if len(results) >= max_results:
                break
            try:
                safe_portal_url = self.guard.assert_public_page_allowed(portal_url, confirmed=True)
                html = await self._render_portal_html(safe_portal_url)
                extracted = self._extract_companies(html, safe_portal_url, country, city)
                for item in extracted:
                    if len(results) >= max_results:
                        break
                    official_url = item.get("official_website_url")
                    if official_url:
                        try:
                            item["official_website_url"] = self.guard.assert_public_page_allowed(
                                official_url,
                                confirmed=True,
                            )
                        except Exception as exc:
                            log_activity(
                                self.guard.conn,
                                "portal_seed_official_url_skipped",
                                "Extracted official website URL failed the public-page guard.",
                                source="portal_seed_agent",
                                metadata={
                                    "portal_url": safe_portal_url,
                                    "company_name": item.get("company_name"),
                                    "official_website_url": official_url,
                                    "reason": str(exc),
                                },
                            )
                            item["official_website_url"] = None
                    dedupe_key = self._dedupe_key(item)
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    results.append(item)
                log_activity(
                    self.guard.conn,
                    "portal_seed_fetch_completed",
                    "Portal seed page was fetched and parsed.",
                    source="portal_seed_agent",
                    metadata={"portal_url": safe_portal_url, "results": len(extracted)},
                )
            except Exception as exc:
                log_activity(
                    self.guard.conn,
                    "portal_seed_fetch_failed",
                    "Portal seed page failed safely and was skipped.",
                    source="portal_seed_agent",
                    metadata={"portal_url": portal_url, "reason": str(exc)},
                )
        return results[:max_results]

    def _portal_urls(self, country: str) -> List[str]:
        key = str(country or "").strip().lower()
        return list(PORTAL_SEED_URLS.get(key, []))

    async def _render_portal_html(self, portal_url: str) -> str:
        browser = None
        page = None
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            page = await browser.new_page(user_agent=USER_AGENT)
            page.set_default_timeout(self.timeout_ms)
            await page.goto(portal_url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=min(5000, self.timeout_ms))
            except Exception:
                pass
            html = await page.content()
            if page:
                await page.close()
            if browser:
                await browser.close()
            return html

    def _extract_companies(
        self,
        html: str,
        portal_url: str,
        country: str,
        city: str | None,
    ) -> List[Dict[str, Any]]:
        soup = BeautifulSoup(html or "", "html.parser")
        if self._blocked_or_error_page(soup):
            return []
        direct_records = self._extract_known_portal_records(soup, portal_url, country, city)
        if direct_records:
            return direct_records
        containers = self._candidate_containers(soup)
        records: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for container in containers:
            name = self._extract_name(container, portal_url)
            if not name:
                continue
            source_portal_url = self._extract_portal_listing_url(container, portal_url) or portal_url
            official_url = self._extract_external_website_url(container, portal_url)
            cleaned = clean_company_name(name, official_url or source_portal_url)
            if is_generic_company_name(cleaned):
                continue
            item = {
                "company_name": cleaned,
                "official_website_url": official_url,
                "source_portal_url": source_portal_url,
                "country": country,
                "city": city or "",
                "source_type": "portal_seed",
            }
            dedupe_key = self._dedupe_key(item)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            records.append(item)
        return records

    def _blocked_or_error_page(self, soup: BeautifulSoup) -> bool:
        text = " ".join(soup.get_text(" ", strip=True).lower().split())[:500]
        return any(
            token in text
            for token in [
                "access denied",
                "you don't have permission to access",
                "some thing went wrong",
                "something went wrong",
            ]
        )

    def _extract_known_portal_records(
        self,
        soup: BeautifulSoup,
        portal_url: str,
        country: str,
        city: str | None,
    ) -> List[Dict[str, Any]]:
        host = self._host(portal_url)
        if "propertyfinder.ae" in host:
            return self._extract_propertyfinder_developers(soup, portal_url, country, city)
        if "magicbricks.com" in host:
            return self._extract_magicbricks_builders(soup, portal_url, country, city)
        return []

    def _extract_propertyfinder_developers(
        self,
        soup: BeautifulSoup,
        portal_url: str,
        country: str,
        city: str | None,
    ) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for link in soup.find_all("a", href=True):
            href = urljoin(portal_url, str(link.get("href") or ""))
            path = urlparse(href).path.lower()
            if "/new-projects/dev-lp/" not in path:
                continue
            name = self._developer_name_from_link(link, href)
            cleaned = clean_company_name(name, href)
            if not self._looks_like_name(cleaned) or is_generic_company_name(cleaned):
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            records.append(
                {
                    "company_name": cleaned,
                    "official_website_url": self._extract_external_website_url(link.parent or link, portal_url),
                    "source_portal_url": href,
                    "country": country,
                    "city": city or "",
                    "source_type": "portal_seed",
                }
            )
        return records

    def _extract_magicbricks_builders(
        self,
        soup: BeautifulSoup,
        portal_url: str,
        country: str,
        city: str | None,
    ) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        seen: set[str] = set()

        for link in soup.find_all("a", href=True):
            href = urljoin(portal_url, str(link.get("href") or ""))
            if "-buid-" not in href.lower():
                continue
            name = self._developer_name_from_link(link, href)
            cleaned = clean_company_name(name, href)
            if not self._looks_like_name(cleaned) or is_generic_company_name(cleaned):
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            records.append(
                {
                    "company_name": cleaned,
                    "official_website_url": self._extract_external_website_url(link.parent or link, portal_url),
                    "source_portal_url": href,
                    "country": country,
                    "city": city or "",
                    "source_type": "portal_seed",
                }
            )
            if len(records) >= 50:
                break

        if records:
            return records

        text = soup.get_text("\n", strip=True)
        for line in text.splitlines():
            cleaned_line = " ".join(line.split()).strip()
            if not cleaned_line:
                continue
            lowered = cleaned_line.lower()
            if not any(token in lowered for token in ["developer", "builders", "group", "realty", "properties", "constructions"]):
                continue
            if len(cleaned_line) > 80:
                continue
            cleaned = clean_company_name(cleaned_line, portal_url)
            if not self._looks_like_name(cleaned) or is_generic_company_name(cleaned):
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            records.append(
                {
                    "company_name": cleaned,
                    "official_website_url": None,
                    "source_portal_url": portal_url,
                    "country": country,
                    "city": city or "",
                    "source_type": "portal_seed",
                }
            )
            if len(records) >= 50:
                break
        return records

    def _developer_name_from_link(self, link: Any, href: str) -> str:
        value = link.get_text(" ", strip=True)
        if self._looks_like_name(value) and value.lower() not in NAME_STOPWORDS:
            return value
        slug = urlparse(href).path.rstrip("/").split("/")[-1]
        return " ".join(part.capitalize() for part in slug.replace("_", "-").split("-") if part)

    def _candidate_containers(self, soup: BeautifulSoup) -> List[Any]:
        containers = []
        for tag in soup.find_all(["article", "li", "div", "section"]):
            marker = " ".join(tag.get("class") or [])
            marker = f"{marker} {tag.get('id') or ''} {tag.get('data-testid') or ''}".lower()
            text = tag.get_text(" ", strip=True).lower()
            if any(token in marker for token in ["developer", "builder", "agency", "company", "card", "provider"]):
                containers.append(tag)
            elif any(token in text for token in ["developer", "builder", "real estate", "properties"]) and tag.find("a"):
                containers.append(tag)
        if containers:
            return containers
        return list(soup.find_all(["article", "li"])) or [soup]

    def _extract_name(self, container: Any, portal_url: str) -> str:
        for attr in ["data-company", "data-name", "aria-label", "title"]:
            value = str(container.get(attr) or "").strip()
            if self._looks_like_name(value):
                return value
        for selector in ["h1", "h2", "h3", "h4", "[itemprop='name']", "strong"]:
            found = container.select_one(selector)
            if found:
                value = found.get_text(" ", strip=True)
                if self._looks_like_name(value):
                    return value
        for link in container.find_all("a", href=True):
            href = urljoin(portal_url, str(link.get("href") or ""))
            link_host = self._host(href)
            value = link.get_text(" ", strip=True)
            if link_host not in PORTAL_HOSTS and self._looks_like_name(value):
                return value
            if self._looks_like_name(value):
                return value
        lines = [line.strip() for line in container.get_text("\n", strip=True).splitlines() if line.strip()]
        for line in lines[:8]:
            if self._looks_like_name(line):
                return line
        return ""

    def _looks_like_name(self, value: str) -> bool:
        value = " ".join(str(value or "").split()).strip(" -|:•")
        if not value:
            return False
        lowered = value.lower()
        if lowered in NAME_STOPWORDS:
            return False
        if lowered.startswith(("top ", "by units", "number of units", "read more")):
            return False
        if len(value) > 90 or len(value) < 2:
            return False
        if any(token in lowered for token in ["cookie", "privacy policy", "terms", "login", "sign in"]):
            return False
        return True

    def _extract_external_website_url(self, container: Any, portal_url: str) -> str | None:
        portal_host = self._host(portal_url)
        for link in container.find_all("a", href=True):
            raw = str(link.get("href") or "").strip()
            if not raw or raw.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            href = urljoin(portal_url, raw)
            parsed = urlparse(href)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                continue
            host = self._host(href)
            if host == portal_host or host in PORTAL_HOSTS or host in SKIP_EXTERNAL_HOSTS:
                continue
            if parsed.path.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".pdf", ".webp")):
                continue
            return href
        return None

    def _extract_portal_listing_url(self, container: Any, portal_url: str) -> str | None:
        portal_host = self._host(portal_url)
        for link in container.find_all("a", href=True):
            raw = str(link.get("href") or "").strip()
            if not raw or raw.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            href = urljoin(portal_url, raw)
            if self._host(href) == portal_host and href.rstrip("/") != portal_url.rstrip("/"):
                return href
        return None

    def _host(self, url: str) -> str:
        return urlparse(url).netloc.lower().replace("www.", "")

    def _dedupe_key(self, item: Dict[str, Any]) -> str:
        company = str(item.get("company_name") or "").strip().lower()
        official = str(item.get("official_website_url") or "").strip().lower()
        if official:
            return f"{company}|{official}"
        return "|".join([company, str(item.get("source_portal_url") or "").strip().lower()])
