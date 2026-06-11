from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def normalize_phone(value: Optional[str]) -> str:
    if not value:
        return ""
    digits = re.sub(r"\D+", "", value)
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    return digits


def normalize_domain(url: Optional[str]) -> str:
    if not url:
        return ""
    value = url.strip()
    if not value:
        return ""
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"
    parsed = urlparse(value)
    host = parsed.netloc.lower().replace("www.", "")
    return host.rstrip("/")


def compute_dedupe_key(
    business_name: Optional[str], website: Optional[str], phone: Optional[str], email: Optional[str] = None
) -> str:
    name = normalize_text(business_name)
    domain = normalize_domain(website)
    clean_phone = normalize_phone(phone)
    clean_email = normalize_text(email)
    if domain:
        return f"domain:{domain}"
    if clean_email:
        return f"email:{clean_email}"
    if clean_phone:
        return f"phone:{clean_phone}"
    return f"name:{name}" if name else ""
