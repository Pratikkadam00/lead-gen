from __future__ import annotations

import re
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from app.models.source import SourceCandidate


URL_RE = re.compile(r"(?P<url>https?://[^\s,|]+|(?:www\.)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}[^\s,|]*)")


def normalize_url(url: str | None) -> Optional[str]:
    if not url:
        return None
    value = url.strip().rstrip(".,")
    if not value:
        return None
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"
    return value


def business_name_from_url(url: str) -> str:
    parsed = urlparse(normalize_url(url) or url)
    host = parsed.netloc.replace("www.", "")
    name = host.split(".")[0].replace("-", " ").replace("_", " ")
    return name.title() if name else url


class PublicWebsiteListConnector:
    name = "manual_website_list"

    def parse_manual_text(self, text: str) -> List[SourceCandidate]:
        candidates: List[SourceCandidate] = []
        for line in text.splitlines():
            raw_line = line.strip()
            if not raw_line:
                continue
            parts = [part.strip() for part in re.split(r"\s*\|\s*|\s*,\s*", raw_line) if part.strip()]
            url_match = URL_RE.search(raw_line)
            website = normalize_url(url_match.group("url")) if url_match else None
            business_name = None
            city = None
            area = None
            category = None
            if parts:
                business_name = parts[0]
                for part in parts[1:]:
                    if URL_RE.fullmatch(part):
                        website = normalize_url(part)
                    elif not city:
                        city = part
                    elif not area:
                        area = part
                    elif not category:
                        category = part
            if not business_name and website:
                business_name = business_name_from_url(website)
            if not business_name:
                business_name = raw_line[:120]
            candidates.append(
                SourceCandidate(
                    business_name=business_name,
                    website=website,
                    city=city,
                    area=area,
                    category=category,
                    source_url=website or "manual_text",
                    source_name=self.name,
                    raw_data={"line": raw_line},
                )
            )
        if not candidates:
            raise ValueError("No business names or website URLs were found in the input.")
        return candidates


def extract_public_contact_fields(base_url: str, html: str) -> Dict[str, Optional[str] | Dict[str, str]]:
    soup = BeautifulSoup(html or "", "html.parser")
    text = soup.get_text(" ", strip=True)
    email_match = re.search(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", text, flags=re.I)
    phone_match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|\+?\d[\d\s().-]{8,}\d", text)
    whatsapp = None
    contact_page = None
    social_links: Dict[str, str] = {}

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        lowered = href.lower()
        absolute = urljoin(base_url, href)
        if "wa.me/" in lowered or "api.whatsapp.com" in lowered:
            whatsapp = absolute
        if not contact_page and ("contact" in lowered or "enquiry" in lowered or "inquiry" in lowered):
            contact_page = absolute
        if "facebook.com" in lowered:
            social_links["facebook"] = absolute
        elif "instagram.com" in lowered:
            social_links["instagram"] = absolute
        elif "linkedin.com/company" in lowered:
            social_links["linkedin_company"] = absolute
        elif "youtube.com" in lowered:
            social_links["youtube"] = absolute

    return {
        "public_email": email_match.group(0) if email_match else None,
        "public_phone": phone_match.group(0) if phone_match else None,
        "whatsapp_link": whatsapp,
        "contact_page_url": contact_page,
        "social_links": social_links,
    }

