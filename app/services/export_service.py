from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Sequence
from urllib.parse import parse_qs, unquote_plus, urlparse

from app.core.config import EXPORTS_DIR, STRICT_TARGET_MATCH
from app.services.lead_validation_service import (
    build_contact_review_note,
    classify_business_entity_type,
    classify_target_match_status,
    clean_company_name,
    domain_brand_fallback,
    institutional_rejection_reason,
    is_generic_company_name,
    normalize_whatsapp_url,
    normalized_company_name,
    usable_audit_gap,
)
from app.services.email_verification_service import (
    BAD_EMAIL_STATUSES,
    RISKY_EMAIL_STATUSES,
    UNVERIFIABLE_EMAIL_NOTE,
    UNVERIFIABLE_EMAIL_STATUSES,
    normalize_email_verification_status,
    plain_email_status,
)
from app.services.decision_maker_extractor import is_valid_decision_maker_name


SALES_REUSED_RECORD_FRESHNESS_HOURS = 6
REUSED_RECORD_STATUSES = {"existing_record_reused", "existing_lead_reused", "reused_existing_lead"}


EXPORT_COLUMNS = [
    "Lead ID",
    "Canonical Lead ID",
    "Result Status",
    "Reuse Reason",
    "Domain Cooldown Type",
    "Domain Cooldown Reason",
    "Business Name",
    "Clean Company Name",
    "Raw Company Title",
    "Category",
    "Target Type",
    "Business Entity Type",
    "Target Match Status",
    "Contact Review Note",
    "Country",
    "State/Region",
    "City",
    "Area",
    "Website",
    "Company Name Confidence",
    "Official Website Confidence",
    "Real Estate Relevance",
    "Registry Verification Status",
    "Registry Authority",
    "Registry Record Name",
    "Registry Record ID",
    "Registry Source URL",
    "Registry Confidence",
    "Registry Evidence",
    "Registry Review Note",
    "Registry Checked At",
    "ICP Fit Score",
    "ICP Grade",
    "Lead Tier",
    "Freshness Score",
    "Stale Lead Label",
    "Next Research At",
    "Re-Research Reason",
    "Data Confidence",
    "Contact Confidence",
    "Sales Opportunity Confidence",
    "Validation Status",
    "Validation Sources Count",
    "Contact Page",
    "Public Email",
    "Email Status",
    "Email Contact Intent",
    "Email Source",
    "Email Confidence",
    "Email Verification Status",
    "Email MX Host",
    "Email SMTP Code",
    "Email Verification Notes",
    "Public Phone",
    "Phone Status",
    "Phone Source",
    "Phone Confidence",
    "WhatsApp",
    "WhatsApp Source",
    "Best Contact Path",
    "Best Contact Path Type",
    "Best Contact Path Quality",
    "Best Contact Source",
    "Contact Path",
    "Contact Path Type",
    "Contact Path Quality",
    "Inquiry Form",
    "CRM Form",
    "Company LinkedIn",
    "Company LinkedIn Confidence",
    "Facebook",
    "Facebook Confidence",
    "Instagram",
    "Instagram Confidence",
    "Company X/Twitter",
    "Company X/Twitter Confidence",
    "Company YouTube",
    "Company YouTube Confidence",
    "Decision Maker LinkedIn",
    "Decision Maker LinkedIn Confidence",
    "Decision Maker Instagram",
    "Decision Maker Instagram Confidence",
    "Social Enrichment Status",
    "Social Confidence Notes",
    "Decision Maker Name",
    "Decision Maker Title",
    "Decision Maker Source",
    "Decision Maker Confidence",
    "Public Decision-Maker Email",
    "Public Decision-Maker Phone",
    "Source",
    "Website Audit Summary",
    "Lead Capture Gap",
    "High-Ticket Score",
    "Score Breakdown",
    "Lead Status",
    "Export Quality Status",
    "Research Effort Level",
    "Processing Effort Level",
    "Research Completion Status",
    "Processing Completion Status",
    "Last Processing Stage",
    "Processing Time Seconds",
    "Public Contact Review Status",
    "Lead Journey Review Status",
    "Safe Outreach Summary",
    "Safe Summary",
    "Manual Review Reason",
    "Do Not Contact Flags",
    "Account Brief",
    "Why Good Lead",
    "Strongest Trigger",
    "Best Offer Match",
    "Why This Offer",
    "Expected Business Impact",
    "Pain Point",
    "Lost Opportunity Angle",
    "Pitch Angle",
    "Suggested First Message",
    "Follow-Up Message 1",
    "Follow-Up Message 2",
    "Discovery Call Opener",
    "Discovery Questions",
    "Likely Objection",
    "Objection Response",
    "Reachability Pre-Score",
    "Reachability Summary",
    "Observed Tooling",
    "Objection Context",
    "Notes",
    "Date Added",
]


SIMPLE_SALES_COLUMNS = [
    "Company Name",
    "Website",
    "Country",
    "City",
    "Business Type",
    "Lead Tier",
    "Readiness Status",
    "Best Contact Method",
    "Email",
    "Phone",
    "WhatsApp",
    "Contact Page",
    "Company LinkedIn",
    "Instagram",
    "Decision Maker",
    "Decision Maker LinkedIn",
    "Why This Lead Is Good",
    "Main Opportunity",
    "Suggested First Message",
    "Follow-Up Message",
    "Discovery Questions",
    "Last Researched",
    "Source Notes",
]

SALES_ACTION_COLUMNS = [
    "Company",
    "Website",
    "Location",
    "Business Type",
    "Business Entity Type",
    "Target Match",
    "Contact Method",
    "Contact Details",
    "Email Status",
    "Contact Page",
    "Company LinkedIn",
    "Instagram",
    "Decision Maker Name",
    "Decision Maker Title",
    "Decision Maker Source",
    "Why This Is A Good Lead",
    "What To Check Before Contacting",
    "Best Next Action",
    "Suggested First Message",
    "Lead Usefulness",
    "Last Checked",
    "Contact Status",
    "Last Contacted",
    "Next Follow Up",
    "Outreach Notes",
]


SAFE_FIRST_MESSAGE_FALLBACK = (
    "Hey {company} team, I was reviewing your public property inquiry journey and thought there may be an "
    "opportunity to improve speed-to-lead and appointment routing. I help real estate teams respond to new "
    "inquiries quickly, qualify serious buyers, and route them into booked appointments. Would it be useful if "
    "I shared a short workflow idea for this?"
)

TECHNICAL_FAILURE_TERMS = [
    "access controls",
    "access control",
    "bot block",
    "captcha",
    "cooldown",
    "unable to evaluate",
    "bypass",
    "scraped",
    "scraping",
    "personal profile discovery",
    "internal audit failed",
    "blocked by security",
    "stack trace",
    "traceback",
    "strict quality filter",
    "validation_status",
    "contact_path_quality",
    "email_confidence",
    "phone_confidence",
    "export_quality_status",
    "processing_completion_status",
    "partial_success",
    "system_rejected",
    "duplicate_merged",
    "raw score",
    "debug",
]


USER_FACING_TEXT_FIELDS = {
    "Website Audit Summary",
    "Lead Capture Gap",
    "Pain Point",
    "Lost Opportunity Angle",
    "Pitch Angle",
    "Suggested First Message",
    "Follow-Up Message 1",
    "Follow-Up Message 2",
    "Discovery Call Opener",
    "Discovery Questions",
    "Likely Objection",
    "Objection Response",
    "Account Brief",
    "Why Good Lead",
    "Safe Outreach Summary",
    "Safe Summary",
    "Manual Review Reason",
    "Notes",
}


def sanitize_user_facing_text(value: str) -> str:
    text = str(value or "")
    if not text:
        return ""
    replacements = {
        "bot block": "public page could not be fully reviewed",
        "captcha": "public page requires manual review",
        "access control": "public page requires manual review",
        "blocked by security": "public page could not be fully reviewed",
        "blocked/captcha/access restriction": "public page requires manual review",
        "bypass": "manual review",
        "scraping": "public research",
        "scrape": "review",
        "blocked": "could not be fully reviewed",
        "cooldown": "saved record memory",
        "strict quality filter": "quality review",
        "validation_status": "company check",
        "contact_path_quality": "contact quality",
        "email_confidence": "email review",
        "phone_confidence": "phone review",
        "export_quality_status": "export readiness",
        "processing_completion_status": "review status",
        "partial_success": "partial review",
        "system_rejected": "not ready",
        "duplicate_merged": "existing record updated",
        "raw score": "review note",
        "debug": "review detail",
    }
    cleaned = text
    for raw, safe in replacements.items():
        cleaned = cleaned.replace(raw, safe)
        cleaned = cleaned.replace(raw.title(), safe)
        cleaned = cleaned.replace(raw.upper(), safe)
    return cleaned


def contains_technical_failure_text(value: str) -> bool:
    lowered = str(value or "").lower()
    scan_text = re.sub(r"https?://\S+|www\.\S+", " ", lowered)
    scan_text = re.sub(r"\b[\w.%+-]+@[\w.-]+\.[a-z]{2,}\b", " ", scan_text)
    scan_text = re.sub(r"@\w+", " ", scan_text)
    if any(term in scan_text for term in TECHNICAL_FAILURE_TERMS):
        return True
    return bool(re.search(r"\b[a-z]+(?:_[a-z]+){1,}\b", scan_text))


def _as_bool(value) -> bool:
    return value in {True, 1, "1", "true", "yes", "True", "YES"}


def _json_list(value) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if str(item).strip()]
        except json.JSONDecodeError:
            pass
        return [value] if value.strip() and value.strip() != "[]" else []
    return [str(value)]


def _safe_first_message(company: str, lead: Dict, pitch: Dict) -> str:
    entity_type = _business_entity_type(lead)
    decision_maker_name, _decision_maker_title, _decision_maker_source = _primary_decision_maker(lead)
    candidate = str(
        lead.get("first_outreach_message")
        or lead.get("suggested_first_message")
        or pitch.get("suggested_first_message")
        or ""
    ).strip()
    if not candidate or contains_technical_failure_text(candidate):
        base_message = _entity_first_message(company, entity_type)
        return _personalize_first_message(decision_maker_name, base_message, entity_type)
    lowered = candidate.lower()
    if entity_type == "Individual luxury agent" and "buyer/seller" not in lowered:
        base_message = _entity_first_message(company, entity_type)
        return _personalize_first_message(decision_maker_name, base_message, entity_type)
    if entity_type in {"Real estate developer", "Project marketing company"} and "project inquiry" not in lowered:
        base_message = _entity_first_message(company, entity_type)
        return _personalize_first_message(decision_maker_name, base_message, entity_type)
    return _personalize_first_message(decision_maker_name, sanitize_user_facing_text(candidate), entity_type)


def _business_entity_type(lead: Dict) -> str:
    stored = str(lead.get("business_entity_type") or "").strip()
    calculated = classify_business_entity_type(
        url=str(lead.get("official_website") or lead.get("website") or ""),
        title=str(lead.get("raw_company_title") or lead.get("company_name") or lead.get("business_name") or ""),
        html="",
        business_category=str(lead.get("business_category") or lead.get("category") or ""),
        target_type=str(lead.get("target_type") or ""),
        company_name=str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or ""),
    )
    if stored and stored not in {"Unknown / needs review", "Real estate company - needs review"}:
        if stored == "Premium brokerage" and calculated == "Real estate developer":
            return calculated
        return stored
    return calculated if calculated != "Unknown / needs review" else (stored or calculated)


def _display_company_name(lead: Dict) -> str:
    raw = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "").strip()
    website = str(lead.get("official_website") or lead.get("website") or "").strip()
    cleaned = clean_company_name(raw, website)
    title = str(lead.get("raw_company_title") or "").strip()
    title_cleaned = clean_company_name(title, website) if title else ""
    domain_brand = domain_brand_fallback(website)
    raw_norm = normalized_company_name(cleaned)
    title_norm = normalized_company_name(title_cleaned)
    domain_norm = normalized_company_name(domain_brand)
    raw_logo_artifact = bool(
        re.search(r"\blogo\b", raw, flags=re.I)
        or re.search(r"logo$", raw, flags=re.I)
        or re.search(r"\bfooter\b", raw, flags=re.I)
        or re.search(r"\bimg\b", raw, flags=re.I)
        or re.search(r"\bimage\b", raw, flags=re.I)
    )
    if raw_logo_artifact and domain_brand and not is_generic_company_name(domain_brand):
        if not title_norm or (domain_norm and domain_norm not in title_norm):
            return domain_brand
    if title_cleaned and not is_generic_company_name(title_cleaned):
        if raw_logo_artifact:
            return title_cleaned
        if domain_norm and title_norm and domain_norm in title_norm and raw_norm and domain_norm not in raw_norm:
            return title_cleaned
    if raw_logo_artifact and domain_brand and not is_generic_company_name(domain_brand):
        return domain_brand
    if cleaned and (is_generic_company_name(raw) or not raw):
        return cleaned
    return cleaned or raw


def _company_identity_needs_review(lead: Dict) -> bool:
    website = str(lead.get("official_website") or lead.get("website") or "").strip()
    raw = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "").strip()
    display_name = _display_company_name(lead)
    target_terms = [lead.get("city"), lead.get("country"), lead.get("area"), lead.get("state_region")]
    if not display_name:
        return True
    if is_generic_company_name(display_name, target_terms):
        return True
    if raw and is_generic_company_name(raw, target_terms) and is_generic_company_name(clean_company_name(raw, website), target_terms):
        return True
    title = clean_company_name(str(lead.get("raw_company_title") or ""), website)
    display_norm = normalized_company_name(display_name)
    domain_norm = normalized_company_name(domain_brand_fallback(website))
    title_norm = normalized_company_name(title)
    host = urlparse(website if "://" in website else f"https://{website}").netloc.lower()
    reserved_test_domain = host.endswith((".example", ".test", ".invalid")) or host in {"localhost", "127.0.0.1"}
    if display_norm and domain_norm:
        display_tokens = set(display_norm.split())
        domain_tokens = set(domain_norm.split())
        title_tokens = set(title_norm.split())
        display_compact = re.sub(r"\s+", "", display_norm)
        domain_compact = re.sub(r"\s+", "", domain_norm)
        title_compact = re.sub(r"\s+", "", title_norm)
        identity_overlap = (
            bool(display_tokens & domain_tokens)
            or display_norm in domain_norm
            or domain_norm in display_norm
            or (display_compact and domain_compact and (display_compact in domain_compact or domain_compact in display_compact))
        )
        title_supports_display = (
            bool(display_tokens & title_tokens)
            or display_norm in title_norm
            or (display_compact and title_compact and display_compact in title_compact)
        )
        if not reserved_test_domain and not identity_overlap and not title_supports_display:
            return True
    confidence = int(lead.get("company_name_confidence_score") or 0)
    return bool(confidence and confidence < 70)


def company_identity_needs_review(lead: Dict) -> bool:
    return _company_identity_needs_review(lead)


def _target_match_status(lead: Dict, entity_type: str) -> str:
    stored = str(lead.get("target_match_status") or "").strip()
    if stored and stored != "Needs review":
        return stored
    calculated = classify_target_match_status(
        entity_type,
        str(lead.get("target_type") or lead.get("business_category") or lead.get("category") or ""),
        STRICT_TARGET_MATCH,
    )
    return calculated if calculated != "Needs review" else (stored or calculated)


def _entity_first_message(company: str, entity_type: str) -> str:
    label = company or "there"
    if entity_type == "Individual luxury agent":
        return (
            f"Hey {label} team, I was reviewing your public property inquiry journey and thought there may be an "
            "opportunity to respond faster to buyer/seller inquiries and turn more of them into booked conversations."
        )
    if entity_type in {"Agent team", "Brokerage office", "Estate agency", "Premium brokerage", "Property consultant"}:
        return (
            f"Hey {label} team, I was reviewing your public property inquiry journey and thought there may be an "
            "opportunity to route new inquiries faster to the right person and book more qualified appointments."
        )
    if entity_type in {"Real estate developer", "Project marketing company"}:
        return (
            f"Hey {label} team, I was reviewing your public project inquiry journey and thought there may be an "
            "opportunity to improve speed-to-lead and route serious buyers into booked appointments."
        )
    return SAFE_FIRST_MESSAGE_FALLBACK.format(company=label)


def _personalize_first_message(name: str, message: str, entity_type: str) -> str:
    clean_name = sanitize_user_facing_text(str(name or "")).strip()
    if not clean_name:
        return message
    replacement = f"Hi {clean_name}, "
    # The greeting may end with a comma ("Hi X team, ...") or a period
    # ("Hi X team. ..."); strip only the greeting, never the first sentence.
    body = re.sub(r"^(?:hey|hi)\s+[^,.]{1,60}[,.]\s*", "", str(message or "").strip(), flags=re.I)
    if not body:
        if entity_type in {"Real estate developer", "Project marketing company"}:
            body = (
                "I was reviewing your public project inquiry journey and thought there may be an "
                "opportunity to improve speed-to-lead and route serious buyers into booked appointments."
            )
        else:
            body = (
                "I was reviewing your public property inquiry journey and thought there may be an "
                "opportunity to route new inquiries faster and book more qualified appointments."
            )
    return sanitize_user_facing_text(f"{replacement}{body}")


def _valid_phone(lead: Dict) -> str:
    phone = str(lead.get("public_phone") or "").strip()
    if not phone:
        return ""
    status = str(lead.get("phone_status") or "").lower()
    confidence = int(lead.get("phone_confidence_score") or 0)
    if status in {"invalid", "rejected", "low_confidence"} or (confidence and confidence < 70):
        return ""
    return phone


def _clean_contact_value(value: str) -> str:
    text = str(value or "").strip()
    if text.lower().startswith("mailto:"):
        return text[7:].split("?", 1)[0]
    if text.lower().startswith("tel:"):
        return text[4:].strip()
    if "wa.me/" in text.lower() or "api.whatsapp.com" in text.lower():
        return normalize_whatsapp_url(text)
    return text


def _sales_public_email(lead: Dict) -> str:
    email = str(lead.get("public_email") or "").strip()
    if not email:
        return ""
    if _email_verification_is_bad(lead) or _is_cross_domain_email(lead):
        return ""
    return email


def _sales_email_status(lead: Dict) -> str:
    return plain_email_status(_email_verification_status(lead)) if _sales_public_email(lead) else "Not Checked"


def _best_contact_method_and_value(lead: Dict) -> tuple[str, str]:
    method = str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "none").strip() or "none"
    best_path = _clean_contact_value(str(lead.get("best_contact_path") or lead.get("contact_path") or ""))
    if method == "email":
        value = _sales_public_email(lead) or (best_path if not _email_verification_is_bad(lead) else "")
    elif method == "whatsapp":
        value = normalize_whatsapp_url(str(lead.get("whatsapp_url") or lead.get("whatsapp_link") or "").strip() or best_path)
    elif method == "phone":
        value = _valid_phone(lead) or best_path
    elif method == "contact_form":
        value = str(lead.get("contact_form_url") or lead.get("contact_page_url") or "").strip() or best_path
    elif method == "inquiry_form":
        value = str(lead.get("inquiry_form_url") or "").strip() or best_path
    elif method == "crm_form":
        value = str(lead.get("crm_form_url") or "").strip() or best_path
    elif method == "social_page":
        value = (
            str(lead.get("company_linkedin_url") or lead.get("company_instagram_url") or lead.get("instagram_url") or "").strip()
            or best_path
        )
    else:
        value = best_path if method != "none" else ""
    return method, value


def _primary_decision_maker(lead: Dict) -> tuple[str, str, str]:
    primary_confidence = str(lead.get("primary_decision_maker_confidence") or "").strip().lower()
    confidence_score = int(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or 0)
    name = str(lead.get("primary_decision_maker_name") or lead.get("decision_maker_name") or "").strip()
    title = str(lead.get("primary_decision_maker_title") or lead.get("decision_maker_title") or "").strip()
    source = str(lead.get("primary_decision_maker_source_url") or lead.get("decision_maker_source_url") or "").strip()
    if not name or not is_valid_decision_maker_name(name) or (primary_confidence != "high" and confidence_score < 70):
        return "", "", ""
    return name, title, source


def _valid_decision_maker(lead: Dict) -> tuple[str, str]:
    name, title, _source = _primary_decision_maker(lead)
    if not name:
        return "", ""
    dm_status = str(lead.get("decision_maker_profile_status") or "")
    linkedin_conf = int(lead.get("decision_maker_linkedin_confidence") or 0)
    linkedin = str(lead.get("decision_maker_linkedin_url") or "")
    if linkedin and linkedin_conf < 85 and dm_status != "approved":
        linkedin = ""
    return " ".join(part for part in [name, title] if part), linkedin


def _safe_sales_text(value: str, fallback: str = "") -> str:
    cleaned = sanitize_user_facing_text(str(value or ""))
    if not cleaned or contains_technical_failure_text(cleaned):
        return fallback
    return cleaned


def _plain_location(lead: Dict) -> str:
    parts = [
        str(lead.get("city") or "").strip(),
        str(lead.get("state_region") or "").strip(),
        str(lead.get("country") or lead.get("location") or "").strip(),
    ]
    seen: set[str] = set()
    clean_parts: list[str] = []
    for part in parts:
        key = part.lower()
        if part and key not in seen:
            clean_parts.append(part)
            seen.add(key)
    return ", ".join(clean_parts)


def _host(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    host = urlparse(text).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _email_domain(email: str) -> str:
    text = str(email or "").strip().lower()
    if "@" not in text:
        return ""
    return text.rsplit("@", 1)[-1]


def _email_local_part(email: str) -> str:
    text = str(email or "").strip().lower()
    if "@" not in text:
        return ""
    local = text.split("@", 1)[0]
    return local.replace("-", ".").replace("_", ".").split(".", 1)[0]


def _same_or_subdomain(candidate: str, parent: str) -> bool:
    candidate = str(candidate or "").lower().strip()
    parent = str(parent or "").lower().strip()
    return bool(candidate and parent and (candidate == parent or candidate.endswith(f".{parent}")))


def _is_non_company_email_domain(domain: str) -> bool:
    normalized = str(domain or "").lower().strip()
    if not normalized:
        return False
    if normalized in {"oaic.gov.au"}:
        return True
    return any(
        normalized == suffix or normalized.endswith(f".{suffix}")
        for suffix in {
            "gov",
            "gov.au",
            "gov.uk",
            "gov.in",
            "edu",
            "edu.au",
            "ac.uk",
            "nic.in",
        }
    )


def _source_is_official_site(source_url: str, website_url: str) -> bool:
    source_host = _host(source_url)
    website_host = _host(website_url)
    return _same_or_subdomain(source_host, website_host)


def _verified_related_email_domain(lead: Dict, email_domain: str) -> bool:
    related_fields = [
        lead.get("verified_related_domains"),
        lead.get("related_domains"),
        lead.get("brand_domains"),
    ]
    for value in related_fields:
        for domain in _json_list(value):
            if _same_or_subdomain(email_domain, _host(domain)):
                return True
    evidence_text = " ".join(
        str(lead.get(key) or "")
        for key in [
            "email_relationship_evidence",
            "contact_relationship_evidence",
            "contact_review_note",
            "validation_notes",
            "notes",
        ]
    ).lower()
    return bool(email_domain and "verified related" in evidence_text and email_domain in evidence_text)


def _is_media_pr_email(lead: Dict) -> bool:
    intent = str(lead.get("email_contact_intent") or lead.get("email_status") or "").lower()
    if intent == "media_pr_contact":
        return True
    return _email_local_part(str(lead.get("public_email") or "")) in {
        "media",
        "press",
        "communications",
        "communication",
        "pr",
    }


def _email_verification_status(lead: Dict) -> str:
    return normalize_email_verification_status(str(lead.get("email_verification_status") or "not_checked"))


def _email_verification_is_bad(lead: Dict) -> bool:
    return _email_verification_status(lead) in BAD_EMAIL_STATUSES


def _is_cross_domain_email(lead: Dict) -> bool:
    email_domain = _email_domain(str(lead.get("public_email") or ""))
    website_domain = _host(str(lead.get("official_website") or lead.get("website") or ""))
    if not email_domain or not website_domain:
        return False
    return email_domain != website_domain and not email_domain.endswith(f".{website_domain}")


def _contact_trust_for_method(lead: Dict, method: str, value: str) -> tuple[str, str]:
    normalized = str(method or "").strip().lower()
    value = _clean_contact_value(value)
    website = str(lead.get("official_website") or lead.get("website") or "")
    if normalized == "email":
        email = _sales_public_email(lead) or (str(value or "").strip() if not _email_verification_is_bad(lead) else "")
        email_domain = _email_domain(email)
        website_domain = _host(website)
        if not email or not email_domain:
            return "untrusted", "No usable business email was found."
        verification_status = _email_verification_status(lead)
        if verification_status in BAD_EMAIL_STATUSES:
            return "untrusted", "Email verification says this address is not usable."
        if _is_non_company_email_domain(email_domain):
            return "untrusted", "Email domain does not match the company website. Verify before using."
        if verification_status == "risky_catchall":
            return "review_needed", "Email domain may accept any inbox. Verify before using."
        if verification_status in RISKY_EMAIL_STATUSES:
            return "review_needed", f"Email verification could not confirm deliverability: {plain_email_status(verification_status)}."
        if _same_or_subdomain(email_domain, website_domain):
            if verification_status in UNVERIFIABLE_EMAIL_STATUSES:
                return "trusted", UNVERIFIABLE_EMAIL_NOTE
            return "trusted", ""
        return "untrusted", "Email domain does not match the company website, so it is not used as a contact route."
    if normalized == "phone":
        if not _valid_phone(lead):
            return "untrusted", "Phone format needs review before calling."
        if _source_is_official_site(str(lead.get("phone_source_url") or lead.get("best_contact_source_url") or ""), website):
            return "trusted", ""
        return "review_needed", "Phone source needs review before calling."
    if normalized == "whatsapp":
        if not value:
            return "untrusted", "No usable WhatsApp contact was found."
        whatsapp_level, whatsapp_reason = _whatsapp_contact_trust(lead, value)
        if whatsapp_reason:
            return whatsapp_level, whatsapp_reason
        return "trusted", ""
    if normalized in {"contact_form", "inquiry_form"}:
        if not value:
            return "untrusted", "No usable website form was found."
        form_host = _host(value)
        website_host = _host(website)
        if not form_host or _same_or_subdomain(form_host, website_host):
            return "trusted", ""
        return "review_needed", "Contact form domain needs review before outreach."
    if normalized == "crm_form":
        return ("review_needed", "Website lead form may be usable, but review once before outreach.") if value else (
            "untrusted",
            "No usable website lead form was found.",
        )
    if normalized == "social_page":
        return ("review_needed", "Use the company social page only after confirming the right business contact.") if value else (
            "untrusted",
            "No usable company social page was found.",
        )
    return "untrusted", "No usable public business contact path was found."


def _whatsapp_contact_trust(lead: Dict, value: str) -> tuple[str, str]:
    text = normalize_whatsapp_url(value)
    parsed = urlparse(text)
    lowered = unquote_plus(text).lower()
    query = parse_qs(parsed.query)
    phone = "".join(query.get("phone", [""]))
    if not phone and parsed.netloc.lower() in {"wa.me", "www.wa.me"}:
        phone = parsed.path.strip("/")
    phone_digits = re.sub(r"\D+", "", phone)
    if not phone_digits:
        return "untrusted", "WhatsApp link does not include a usable business number."

    country = str(lead.get("country") or "").lower()
    if ("united arab emirates" in country or country in {"uae", "ae"}) and not phone_digits.startswith("971"):
        return "review_needed", "WhatsApp number may not match the selected market. Verify before using."

    property_specific_terms = {
        "reference",
        "bedroom",
        "apartment",
        "property:",
        "price:",
        "modifying this message",
        "sent to the agent",
        "resp_name",
        "resp_phone",
        "agent",
        "utm_",
        "gclid",
        "property for sale",
    }
    if any(term in lowered for term in property_specific_terms):
        return "review_needed", "WhatsApp link appears tied to a specific property or agent. Verify the company contact route before outreach."
    return "trusted", ""


def contact_trust_level(lead: Dict) -> str:
    method, value = _best_contact_method_and_value(lead)
    level, _reason = _contact_trust_for_method(lead, method, value)
    return level


def contact_trust_reason(lead: Dict) -> str:
    method, value = _best_contact_method_and_value(lead)
    _level, reason = _contact_trust_for_method(lead, method, value)
    return reason


def selected_contact_trust_level(lead: Dict) -> str:
    method, value = _preferred_plain_contact(lead)
    level, _reason = _contact_trust_for_method(lead, method, value)
    return level


def selected_contact_trust_reason(lead: Dict) -> str:
    method, value = _preferred_plain_contact(lead)
    _level, reason = _contact_trust_for_method(lead, method, value)
    return reason


def _plain_contact_method(method: str, lead: Dict) -> str:
    normalized = str(method or "none").strip().lower()
    if normalized == "email":
        return "Email"
    if normalized == "whatsapp":
        return "WhatsApp"
    if normalized == "phone":
        return "Phone"
    if normalized == "contact_form":
        return "Website contact form"
    if normalized == "inquiry_form":
        return "Website inquiry form"
    if normalized == "crm_form":
        return "Website lead form"
    if normalized == "social_page":
        return "Company social page"
    if lead.get("company_linkedin_url"):
        return "Company LinkedIn"
    return "Needs review"


def _preferred_plain_contact(lead: Dict) -> tuple[str, str]:
    method, value = _best_contact_method_and_value(lead)
    intent = str(lead.get("email_contact_intent") or lead.get("email_status") or "").lower()
    trust_level = contact_trust_level(lead)
    if method == "email" and (
        intent == "media_pr_contact"
        or _is_media_pr_email(lead)
        or _email_verification_is_bad(lead)
        or trust_level == "untrusted"
    ):
        whatsapp = normalize_whatsapp_url(str(lead.get("whatsapp_url") or lead.get("whatsapp_link") or "").strip())
        phone = _valid_phone(lead)
        contact_form = str(lead.get("contact_form_url") or lead.get("contact_page_url") or "").strip()
        inquiry_form = str(lead.get("inquiry_form_url") or "").strip()
        crm_form = str(lead.get("crm_form_url") or "").strip()
        linkedin = str(lead.get("company_linkedin_url") or "").strip()
        options = [
            ("whatsapp", whatsapp),
            ("phone", phone),
            ("contact_form", contact_form),
            ("inquiry_form", inquiry_form),
            ("crm_form", crm_form),
        ]
        for better_method, better_value in options:
            if not better_value:
                continue
            better_level, _better_reason = _contact_trust_for_method(lead, better_method, better_value)
            if better_level != "untrusted":
                return better_method, better_value
        if trust_level != "untrusted" and linkedin:
            return "social_page", linkedin
        return "none", ""
    return method, value


def plain_validation_status(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "verified":
        return "Company and website look verified."
    if normalized == "partially_verified":
        return "Looks like a real company, but review once before outreach."
    if normalized == "weak":
        return "Not ready. Needs more review."
    if normalized == "rejected":
        return "Not ready. Needs more review."
    return "Review once before outreach."


def plain_contact_quality(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "strong":
        return "Contact method looks usable."
    if normalized == "medium":
        return "Contact method may be usable, but review once."
    if normalized == "weak":
        return "Contact method is weak. Do not contact yet."
    return "Contact method needs review."


def plain_email_intent(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized == "sales_contact":
        return "Best for sales inquiry."
    if normalized == "general_contact":
        return "General company inbox."
    if normalized == "media_pr_contact":
        return "Media/PR inbox. Use only if no better contact exists."
    return "No strong business email found."


def plain_phone_status(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"found_public_business_phone", "valid"}:
        return "Public business phone found."
    return "No valid phone found."


def _has_usable_contact(lead: Dict) -> bool:
    method, value = _preferred_plain_contact(lead)
    quality = str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "").lower()
    if quality == "weak":
        return False
    if method == "phone":
        return bool(_valid_phone(lead))
    if not value or method in {"none", "weak_generic_url"}:
        return False
    return selected_contact_trust_level(lead) != "untrusted"


def selected_email_supports_outreach(lead: Dict) -> bool:
    method, _value = _preferred_plain_contact(lead)
    if method != "email":
        return False
    if selected_contact_trust_level(lead) != "trusted":
        return False
    status = _email_verification_status(lead)
    return status == "deliverable" or status in UNVERIFIABLE_EMAIL_STATUSES


def _is_blocked_for_sales(lead: Dict) -> bool:
    status_values = {
        str(lead.get(key) or "").strip().lower()
        for key in ["status", "lead_status", "review_status", "manual_review_status", "export_status"]
    }
    return (
        bool(status_values & {"rejected", "do_not_contact", "do_not_export", "archived", "save_for_later"})
        or lead.get("is_archived") in {True, 1, "1", "true"}
        or bool(lead.get("is_duplicate_of"))
        or str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").lower() == "weak_generic_url"
    )


AUTOMATION_PAIN_TERMS = (
    "appointment",
    "booking",
    "speed-to-lead",
    "speed to lead",
    "response",
    "respond",
    "routing",
    "route",
    "lead capture",
    "inquiry",
    "enquiry",
    "register interest",
    "new launch",
    "form",
    "whatsapp",
    "crm",
    "manual",
    "qualification",
    "qualify",
    "chat",
    "chatbot",
    "follow-up",
    "follow up",
    "conversion",
    "lost opportunity",
    "no visible",
    "not clearly visible",
    "basic contact",
)
GENERIC_AUTOMATION_PITCH_TERMS = (
    "help the team respond to new buyer inquiries",
    "respond to new buyer inquiries in under 60 seconds",
    "qualify serious leads",
    "route them into booked appointments",
    "improve speed-to-lead",
    "improve speed to lead",
    "route serious buyers into booked appointments",
    "book more qualified appointments",
    "inquiry journey could be faster",
    "lead response and booking flow is not clearly visible",
    "lead capture is present, but follow-up automation is not clearly visible",
    "lead-capture setup needs manual review",
    "visible property inquiry path can be routed faster",
)
CONCRETE_AUTOMATION_GAP_TERMS = (
    "no visible appointment booking",
    "no appointment booking",
    "appointment routing is not clearly shown",
    "routing is not clearly shown",
    "missing booking",
    "no booking widget",
    "no strong above-the-fold lead capture",
    "weak above-the-fold",
    "no visible instant response",
    "no visible instant-response",
    "no instant response",
    "no instant-response form",
    "no visible chat",
    "no visible instant response or chat",
    "forms appear basic",
    "basic contact capture",
    "manual follow-up",
    "manual follow up",
    "follow-up automation is unclear",
    "follow up automation is unclear",
    "phone contact is hard to find",
    "site appears slow",
    "ad/analytics tracking",
    "paid inquiries may lose value",
    "register interest",
    "new launch",
    "pre-launch",
    "coming soon",
    "eoi",
    "project or property pages are visible",
    "structured qualification",
    "paid traffic",
    "tracking is visible",
)

PAIN_TRIGGER_TYPES = {
    "weak_lead_capture_journey",
    "no_appointment_booking",
    "basic_contact_form_only",
    "crm_form_tooling",
    "chat_tooling_visible",
    "whatsapp_without_structured_qualification",
    "multiple_inquiry_points_no_visible_automation",
    "visible_campaign_tracking",
    "register_interest_path",
    "expression_of_interest",
    "coming_soon_launch",
}


def _iter_trigger_pain_candidates(pitch: Dict | None = None) -> Iterable[str]:
    pitch = pitch or {}
    raw_triggers = pitch.get("_triggers") or pitch.get("triggers") or []
    if isinstance(raw_triggers, str):
        try:
            raw_triggers = json.loads(raw_triggers)
        except (TypeError, json.JSONDecodeError):
            raw_triggers = []
    if not isinstance(raw_triggers, list):
        return []
    candidates: list[str] = []
    for trigger in raw_triggers:
        if not isinstance(trigger, dict):
            continue
        trigger_type = str(trigger.get("trigger_type") or "").strip()
        try:
            confidence = int(trigger.get("confidence_score") or 0)
        except (TypeError, ValueError):
            confidence = 0
        if trigger_type not in PAIN_TRIGGER_TYPES or confidence < 60:
            continue
        summary = str(trigger.get("trigger_summary") or trigger.get("evidence_snippet") or "").strip()
        if trigger_type == "register_interest_path":
            summary = "Register-interest inquiry path is active, but appointment booking or routing should be checked."
        elif trigger_type == "expression_of_interest":
            summary = "Expression-of-interest capture is visible, but qualification and booking flow should be checked."
        elif trigger_type == "coming_soon_launch":
            summary = "Coming-soon launch content is visible, but fast inquiry routing should be checked."
        elif trigger_type == "visible_campaign_tracking":
            summary = "Paid traffic or tracking is visible, but lead capture and booking automation are not clear."
        elif trigger_type == "multiple_inquiry_points_no_visible_automation":
            summary = "Multiple inquiry paths exist, but visible automation, qualification, or routing indicators are weak."
        if summary:
            candidates.append(summary)
    return candidates


def _pitch_with_record_context(record: Dict) -> Dict:
    pitch = dict(record.get("pitch") or {})
    if record.get("triggers") and "_triggers" not in pitch:
        pitch["_triggers"] = record.get("triggers")
    return pitch


def automation_pain_signal(lead: Dict, audit: Dict | None = None, pitch: Dict | None = None) -> str:
    audit = audit or {}
    candidates = [
        lead.get("lead_capture_gap"),
        audit.get("lead_capture_gap"),
        lead.get("strongest_trigger"),
        lead.get("website_audit_summary"),
        audit.get("summary"),
        lead.get("safe_outreach_summary"),
    ]
    candidates.extend(_iter_trigger_pain_candidates(pitch))
    for candidate in candidates:
        text = sanitize_user_facing_text(str(candidate or "").strip())
        if not text or contains_technical_failure_text(text):
            continue
        lowered = text.lower()
        if any(term in lowered for term in GENERIC_AUTOMATION_PITCH_TERMS):
            continue
        if any(term in lowered for term in CONCRETE_AUTOMATION_GAP_TERMS) and any(
            term in lowered for term in AUTOMATION_PAIN_TERMS
        ):
            return text[:260]
    return ""


def _lead_usefulness(record: Dict, first_message: str) -> str:
    lead = record.get("lead", {})
    audit = record.get("audit", {})
    pitch = _pitch_with_record_context(record)
    entity_type = _business_entity_type(lead)
    target_match = _target_match_status(lead, entity_type)
    selected_method, _selected_value = _preferred_plain_contact(lead)
    if _is_blocked_for_sales(lead) or contains_technical_failure_text(first_message):
        return "Do not contact"
    if target_match == "Not a fit" or (STRICT_TARGET_MATCH and target_match != "Exact fit"):
        return "Do not contact"
    if not _has_usable_contact(lead):
        if _is_cross_domain_email(lead):
            return "Do not contact"
        if lead.get("official_website") or lead.get("website"):
            return "Save for later"
        return "Do not contact"
    if _is_cross_domain_email(lead):
        return "Review before contact"
    if target_match == "Needs review":
        return "Review before contact"
    if target_match == "Good adjacent fit":
        pass
    trust_level = selected_contact_trust_level(lead)
    if trust_level == "untrusted":
        return "Do not contact"
    if trust_level == "review_needed":
        return "Review before contact"
    if reused_record_recheck_reason(record):
        return "Review before contact"
    if not (lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name")):
        return "Review before contact"
    if str(lead.get("validation_status") or "").lower() == "weak":
        return "Do not contact"
    quality = str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "").lower()
    if quality == "medium" or str(lead.get("validation_status") or "").lower() == "partially_verified":
        return "Review before contact"
    if lead.get("phone_status") and not _valid_phone(lead) and lead.get("best_contact_path_type") == "phone":
        return "Review before contact"
    if _relevant_contact_review_note(lead, selected_method):
        return "Review before contact"
    if not (selected_email_supports_outreach(lead) or automation_pain_signal(lead, audit, pitch)):
        return "Review before contact"
    if _company_identity_needs_review(lead):
        return "Review before contact"
    return "Ready to contact"


def _plain_why_good(lead: Dict, audit: Dict | None = None, pitch: Dict | None = None) -> str:
    entity_type = _business_entity_type(lead)
    target_match = _target_match_status(lead, entity_type)
    pain = automation_pain_signal(lead, audit, pitch)
    pain_note = f" Automation opportunity: {pain}" if pain else ""
    if target_match == "Good adjacent fit":
        return f"{entity_type} that is adjacent to the selected target and has a usable public contact route.{pain_note}"
    if target_match == "Needs review":
        return "Potential real estate fit, but the exact target match needs manual review before outreach."
    if entity_type == "Individual luxury agent":
        return f"Individual luxury real estate professional with a public property inquiry route.{pain_note}"
    if entity_type == "Agent team":
        return f"Real estate team with buyer/seller inquiry paths that may benefit from faster routing.{pain_note}"
    if entity_type == "Brokerage office":
        return f"Official brokerage office page with location-specific real estate presence and a public contact route.{pain_note}"
    if entity_type == "Premium brokerage":
        return f"Premium real estate brokerage with luxury/prestige positioning and a public contact method.{pain_note}"
    if entity_type == "Estate agency":
        return f"Estate agency with public sales or lettings inquiry routes and a usable company contact method.{pain_note}"
    if entity_type == "Real estate developer":
        evidence_blob = " ".join(
            str(lead.get(key) or "")
            for key in [
                "business_category",
                "category",
                "target_type",
                "account_brief",
                "lead_capture_gap",
                "raw_company_title",
                "official_website",
            ]
        ).lower()
        if not any(term in evidence_blob for term in ["developer", "project", "off-plan", "off plan", "new launch"]):
            return "Potential real estate fit, but target match needs manual review."
        return f"Real estate developer with project or property inquiry paths that fit the selected target.{pain_note}"
    if entity_type == "Project marketing company":
        return f"Project marketing real estate company with inquiry paths tied to property campaigns or launches.{pain_note}"
    if entity_type == "Property consultant":
        return f"Property consultant with a public business contact route and possible fit for lead routing support.{pain_note}"
    if entity_type == "Real estate company - needs review":
        return "Potential real estate fit, but developer/brokerage evidence needs manual review before outreach."
    text_blob = " ".join(
        str(lead.get(key) or "")
        for key in [
            "business_category",
            "category",
            "target_type",
            "account_brief",
            "lead_capture_gap",
        ]
    ).lower()
    city = str(lead.get("city") or "").strip()
    if any(term in text_blob for term in ["developer", "project", "off-plan", "off plan", "new launch"]):
        return f"Developer or project-focused real estate company with a visible public inquiry path.{pain_note}"
    if any(term in text_blob for term in ["luxury", "premium", "high-end", "high end"]):
        return f"Premium real estate company with luxury/prestige positioning and a public contact method.{pain_note}"
    if city:
        return f"Real estate company in {city} with a usable company contact route.{pain_note}"
    return f"Potential real estate business fit with a usable public company contact route.{pain_note}"


def _note_relevant_to_contact_method(note: str, method: str) -> bool:
    lowered = str(note or "").lower()
    selected = str(method or "").lower()
    if not lowered:
        return False
    if "use only if no better contact exists" in lowered:
        return selected == "email"
    if any(token in lowered for token in ["email", "inbox", "media/pr"]):
        return selected == "email"
    if "phone" in lowered or "calling" in lowered:
        return selected == "phone"
    if "whatsapp" in lowered:
        return selected == "whatsapp"
    if "form" in lowered:
        return selected in {"contact_form", "inquiry_form", "crm_form"}
    return True


def _relevant_contact_review_note(lead: Dict, method: str) -> str:
    raw = str(lead.get("contact_review_note") or "").strip() or build_contact_review_note(lead)
    if not raw:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", raw)
    relevant = [part.strip() for part in parts if _note_relevant_to_contact_method(part, method)]
    return " ".join(dict.fromkeys(part for part in relevant if part))


def _plain_check_notes(record: Dict, usefulness: str) -> str:
    lead = record.get("lead", {})
    method, _value = _preferred_plain_contact(lead)
    trust_level = selected_contact_trust_level(lead)
    trust_reason = selected_contact_trust_reason(lead)
    reused_recheck_reason = reused_record_recheck_reason(record)
    if reused_recheck_reason:
        return "Existing saved record reused. Recheck contact details before outreach."
    if record.get("result_status") in {"existing_record_reused", "existing_lead_reused"} and trust_level == "trusted":
        return "Existing saved record reused. Check details once before outreach."
    notes: list[str] = []
    quality = str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "").lower()
    email_intent = str(lead.get("email_contact_intent") or lead.get("email_status") or "").lower()
    validation_status = str(lead.get("validation_status") or "").lower()
    contact_review_note = _relevant_contact_review_note(lead, method)
    entity_type = _business_entity_type(lead)
    target_match = _target_match_status(lead, entity_type)
    if target_match == "Good adjacent fit":
        if method == "phone":
            notes.append("This is adjacent to the selected target. Verify the phone number and company fit before outreach.")
        else:
            notes.append("This is adjacent to the selected target. Review fit before outreach.")
    if target_match == "Needs review":
        notes.append("Business type needs target-fit review before outreach.")
    if _company_identity_needs_review(lead):
        notes.append("Verify company name before outreach.")
    if _is_cross_domain_email(lead):
        if method == "email":
            notes.append("Email domain does not match the company website. Do not use it until verified.")
        elif method in {"none", "weak_generic_url"}:
            notes.append("No verified same-domain contact route was found.")
        else:
            notes.append("Verify company identity and selected contact route before outreach.")
    if contact_review_note:
        notes.append(contact_review_note)
    if trust_reason:
        notes.append(trust_reason)
    if validation_status in {"partially_verified", "weak", "rejected"}:
        notes.append(plain_validation_status(validation_status))
    if method == "email" and _is_cross_domain_email(lead) and not any("email" in note.lower() and "domain" in note.lower() for note in notes):
        notes.append("Email appears to belong to a related brand/domain. Verify before using.")
    if method == "email" and (email_intent == "media_pr_contact" or _is_media_pr_email(lead)):
        notes.append("This looks like a Media/PR inbox. Use only if no sales/contact form is available.")
    if method == "phone" and lead.get("public_phone") and not _valid_phone(lead):
        notes.append("Phone format needs review before calling.")
    if method in {"contact_form", "inquiry_form"}:
        notes.append("Use the website form unless you find a better email or phone.")
    if method == "crm_form":
        notes.append("Website lead form may be usable, but review once before outreach.")
    if quality in {"medium", "weak"}:
        notes.append(plain_contact_quality(quality))
    stale_label = str(lead.get("stale_lead_label") or "").lower()
    if "stale" in stale_label or "re-research" in stale_label:
        notes.append("This record is stale. Recheck public details before outreach.")
    if str(lead.get("processing_completion_status") or lead.get("research_completion_status") or "").lower() in {
        "partial",
        "source_unavailable",
        "needs_manual_review",
    }:
        notes.append("Some website checks were incomplete. Review the website once before outreach.")
    if not selected_email_supports_outreach(lead) and not automation_pain_signal(lead, record.get("audit", {}), _pitch_with_record_context(record)):
        notes.append("No clear automation pain signal was confirmed. Find a specific inquiry or routing gap before outreach.")
    if usefulness == "Save for later":
        notes.append("Public business information is incomplete. Save this for manual review.")
    if usefulness == "Do not contact":
        notes.append("This record is not ready for outreach.")
    plain = " ".join(dict.fromkeys(notes)) if notes else "Nothing major. Ready for manual review."
    if contains_technical_failure_text(plain):
        return "Manual review required before outreach."
    return sanitize_user_facing_text(plain)


def _plain_next_action(lead: Dict, usefulness: str) -> str:
    if usefulness == "Do not contact":
        return "Do not contact this record yet."
    if selected_contact_trust_level(lead) != "trusted":
        return "Open the website and confirm the correct contact route before outreach."
    if usefulness in {"Review before contact", "Save for later"}:
        return "Open the website and verify contact details before outreach."
    method, _value = _preferred_plain_contact(lead)
    if method == "email":
        return "Send a short personalized email."
    if method == "whatsapp":
        return "Send a short WhatsApp message after checking the number."
    if method == "phone":
        return "Call or verify the number first."
    if method == "contact_form":
        return "Submit a short inquiry through the website form."
    if method == "inquiry_form":
        return "Submit a short inquiry through the project inquiry form."
    if method == "crm_form":
        return "Review the website lead form and submit a short inquiry manually."
    if method == "social_page":
        return "Review the company LinkedIn page and find the right business contact manually."
    return "Open the website and verify contact details before outreach."


OUTREACH_STATUS_LABELS = {
    "not_contacted": "Not contacted",
    "contacted": "Contacted",
    "replied_interested": "Replied - interested",
    "replied_not_interested": "Replied - not interested",
    "meeting_booked": "Meeting booked",
    "meeting_done": "Meeting done",
    "closed_won": "Closed won",
    "closed_lost": "Closed lost",
    "dead": "Dead",
}


def _plain_contact_status(lead: Dict) -> str:
    status = str(lead.get("contact_status") or "not_contacted").strip().lower()
    return OUTREACH_STATUS_LABELS.get(status, "Not contacted")


def _plain_outreach_notes(lead: Dict) -> str:
    return sanitize_user_facing_text(str(lead.get("outreach_notes") or ""))


def _parse_export_datetime(value) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _last_checked_at(lead: Dict) -> datetime | None:
    for key in ["last_researched_at", "updated_at", "date_collected", "created_at"]:
        parsed = _parse_export_datetime(lead.get(key))
        if parsed:
            return parsed
    return None


def _is_reused_memory_record(record: Dict) -> bool:
    lead = record.get("lead", {})
    result_status = str(record.get("result_status") or lead.get("result_status") or "").strip().lower()
    status_label = str(record.get("status_label") or lead.get("status_label") or "").strip().lower()
    reuse_reason = str(record.get("reuse_reason") or lead.get("reuse_reason") or "").strip().lower()
    memory = record.get("domain_memory") or {}
    if result_status in REUSED_RECORD_STATUSES:
        return True
    if "existing record reused" in status_label or "existing saved record reused" in reuse_reason:
        return True
    if memory.get("cooldown_until") and str(memory.get("cooldown_type") or "").strip().lower() == "complete_lead_cooldown":
        return True
    return False


def stale_reused_record_reason(record: Dict, *, max_age_hours: int = SALES_REUSED_RECORD_FRESHNESS_HOURS) -> str:
    if not _is_reused_memory_record(record):
        return ""
    lead = record.get("lead", {})
    checked_at = _last_checked_at(lead)
    if not checked_at:
        return "Existing saved record needs contact recheck before Sales Action export."
    age_seconds = (datetime.now(timezone.utc) - checked_at).total_seconds()
    if age_seconds > max_age_hours * 3600:
        return (
            "Existing saved record is stale for Sales Action export. "
            "Recheck contact details before using it."
        )
    return ""


def malformed_reused_contact_reason(record: Dict) -> str:
    if not _is_reused_memory_record(record):
        return ""
    lead = record.get("lead", {})
    method, value = _preferred_plain_contact(lead)
    if str(method or "").lower() == "whatsapp":
        raw_values = [
            lead.get("whatsapp_url"),
            lead.get("whatsapp_link"),
            lead.get("best_contact_path"),
            lead.get("contact_path"),
        ]
        for raw in raw_values:
            text = str(raw or "").strip()
            if not text or ("wa.me/" not in text.lower() and "api.whatsapp.com" not in text.lower()):
                continue
            normalized = normalize_whatsapp_url(text)
            if not normalized:
                return "Existing saved WhatsApp link needs recheck before outreach."
            if normalized != text:
                return "Existing saved WhatsApp link was cleaned and needs recheck before outreach."
        if not normalize_whatsapp_url(value):
            return "Existing saved WhatsApp link needs recheck before outreach."
    return ""


def reused_record_recheck_reason(record: Dict) -> str:
    return stale_reused_record_reason(record) or malformed_reused_contact_reason(record)


def sales_action_block_reason(record: Dict, usefulness: str | None = None) -> str:
    lead = record.get("lead", {})
    status_values = {
        str(lead.get(key) or "").strip().lower()
        for key in ["status", "lead_status", "review_status", "manual_review_status", "export_status"]
    }
    if status_values & {"rejected", "do_not_contact", "do_not_export", "archived", "save_for_later"}:
        return "Lead is not eligible for the Sales Action call list."
    if lead.get("is_archived") in {True, 1, "1", "true", "yes"}:
        return "Lead is archived."
    if lead.get("is_duplicate_of"):
        return "Lead is a duplicate child row."
    if str(lead.get("rejection_type") or "").strip().lower() in {
        "manual_rejected",
        "system_rejected",
        "do_not_export",
        "duplicate_merged",
    }:
        return "Lead has an active rejection or duplicate marker."
    recheck_reason = reused_record_recheck_reason(record)
    if recheck_reason:
        return recheck_reason
    if usefulness in {"Do not contact", "Save for later"}:
        return f"Lead Usefulness is {usefulness}."
    return ""


def build_plain_sales_rows(records: Iterable[Dict], *, include_do_not_contact: bool = True) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for record in records:
        lead = record.get("lead", {})
        pitch = _pitch_with_record_context(record)
        company = _display_company_name(lead)
        first_message = _safe_first_message(company, lead, pitch)
        usefulness = _lead_usefulness(record, first_message)
        institution_reason = institutional_rejection_reason(
            str(lead.get("official_website") or lead.get("website") or ""),
            title=str(lead.get("raw_company_title") or company or ""),
            snippet=" ".join(str(lead.get(key) or "") for key in ["business_category", "category", "account_brief", "safe_summary"]),
        )
        if institution_reason and not include_do_not_contact:
            continue
        if institution_reason:
            usefulness = "Do not contact"
        entity_type = _business_entity_type(lead)
        target_match = _target_match_status(lead, entity_type)
        block_reason = sales_action_block_reason(record, usefulness)
        if block_reason and not include_do_not_contact:
            continue
        if block_reason:
            usefulness = "Review before contact" if reused_record_recheck_reason(record) else "Do not contact"
        manually_approved = (
            str(lead.get("status") or "").strip().lower() == "approved"
            and str(lead.get("manual_review_status") or "").strip().lower() == "approved"
        )
        if usefulness == "Do not contact" and not include_do_not_contact:
            continue
        if usefulness == "Save for later" and not include_do_not_contact:
            continue
        if target_match == "Needs review" and not include_do_not_contact and not manually_approved:
            # A human approval IS the manual review this filter asks for.
            continue
        if lead.get("public_phone") and not _valid_phone(lead) and not include_do_not_contact:
            continue
        method, value = _preferred_plain_contact(lead)
        check_notes = _plain_check_notes(record, usefulness)
        dm_name, dm_title, dm_source = _primary_decision_maker(lead)
        rows.append(
            {
                "Company": company,
                "Website": str(lead.get("official_website") or lead.get("website") or ""),
                "Location": _plain_location(lead),
                "Business Type": str(lead.get("business_category") or lead.get("category") or lead.get("target_type") or ""),
                "Business Entity Type": entity_type,
                "Target Match": target_match,
                "Contact Method": _plain_contact_method(method, lead),
                "Contact Details": _clean_contact_value(value),
                "Email Status": _sales_email_status(lead),
                "Contact Page": str(lead.get("contact_form_url") or lead.get("contact_page_url") or ""),
                "Company LinkedIn": str(lead.get("company_linkedin_url") or ""),
                "Instagram": str(lead.get("company_instagram_url") or lead.get("instagram_url") or ""),
                "Decision Maker Name": dm_name,
                "Decision Maker Title": dm_title,
                "Decision Maker Source": dm_source,
                "Why This Is A Good Lead": _plain_why_good(lead, record.get("audit", {}), pitch),
                "What To Check Before Contacting": check_notes,
                "Best Next Action": _plain_next_action(lead, usefulness),
                "Suggested First Message": _safe_sales_text(
                    first_message,
                    fallback=_entity_first_message(company, entity_type),
                ),
                "Lead Usefulness": usefulness,
                "Last Checked": str(lead.get("last_researched_at") or lead.get("updated_at") or lead.get("date_collected") or ""),
                "Contact Status": _plain_contact_status(lead),
                "Last Contacted": str(lead.get("last_contacted_at") or ""),
                "Next Follow Up": str(lead.get("next_follow_up_at") or ""),
                "Outreach Notes": _plain_outreach_notes(lead),
            }
        )
    return rows


def _discovery_questions_text(value) -> str:
    questions = _json_list(value)
    cleaned = [_safe_sales_text(question) for question in questions]
    return " | ".join(question for question in cleaned if question)


def _readiness(record: Dict, first_message: str) -> tuple[str, int]:
    lead = record.get("lead", {})
    score = 0
    if lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name"):
        score += 15
    if lead.get("official_website") or lead.get("website"):
        score += 15
    if str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "") in {"strong", "medium"}:
        score += 20
    if first_message and not contains_technical_failure_text(first_message):
        score += 15
    if _valid_phone(lead) or not lead.get("public_phone"):
        score += 10
    dm_name, _ = _valid_decision_maker(lead)
    if dm_name or not lead.get("decision_maker_name"):
        score += 10
    if int(lead.get("official_website_confidence_score") or 0) >= 80:
        score += 5
    if int(lead.get("real_estate_relevance_score") or 0) >= 70:
        score += 5
    if lead.get("validation_status") in {"verified", "partially_verified"}:
        score += 5
    score = min(100, score)
    red_reasons = (
        lead.get("status") == "rejected"
        or str(lead.get("validation_status") or "") in {"rejected", "weak"}
        or not (lead.get("best_contact_path") or lead.get("contact_path"))
        or str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "") == "weak"
        or bool(_json_list(lead.get("do_not_contact_flags")))
        or contains_technical_failure_text(first_message)
    )
    if score >= 80 and not red_reasons:
        return "Green - Ready for manual outreach", score
    if red_reasons or score < 50:
        return "Red - Do not contact yet", score
    return "Yellow - Review before outreach", score


def _sales_action_readiness(record: Dict, first_message: str) -> tuple[str, int]:
    readiness, score = _readiness(record, first_message)
    if readiness.startswith("Green"):
        return "Ready for manual outreach", score
    if readiness.startswith("Yellow"):
        return "Review before outreach", score
    return "Do not contact yet", score


def build_simple_sales_rows(records: Iterable[Dict]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for record in records:
        lead = record.get("lead", {})
        pitch = _pitch_with_record_context(record)
        audit = record.get("audit", {})
        company = _display_company_name(lead)
        first_message = _safe_first_message(company, lead, pitch)
        readiness, _readiness_score = _readiness(record, first_message)
        decision_maker, decision_maker_linkedin = _valid_decision_maker(lead)
        source_notes = sanitize_user_facing_text(
            lead.get("safe_summary")
            or lead.get("safe_outreach_summary")
            or lead.get("manual_review_reason")
            or "Public business research record."
        )
        why_good = sanitize_user_facing_text(
            lead.get("why_good_lead")
            or lead.get("account_brief")
            or lead.get("company_summary")
            or f"{company} matches the selected real estate target profile."
        )
        main_opportunity = sanitize_user_facing_text(
            lead.get("pitch_angle")
            or usable_audit_gap(lead.get("lead_capture_gap"))
            or usable_audit_gap(audit.get("lead_capture_gap"))
            or "Manual review required."
        )
        preferred_method, _preferred_value = _preferred_plain_contact(lead)
        rows.append(
            {
                "Company Name": company,
                "Website": str(lead.get("official_website") or lead.get("website") or ""),
                "Country": str(lead.get("country") or lead.get("location") or ""),
                "City": str(lead.get("city") or ""),
                "Business Type": str(lead.get("business_category") or lead.get("category") or lead.get("target_type") or ""),
                "Lead Tier": str(lead.get("lead_tier") or ""),
                "Readiness Status": readiness,
                "Best Contact Method": _plain_contact_method(preferred_method, lead),
                "Email": _sales_public_email(lead),
                "Phone": _valid_phone(lead),
                "WhatsApp": normalize_whatsapp_url(str(lead.get("whatsapp_url") or lead.get("whatsapp_link") or "")),
                "Contact Page": str(lead.get("contact_form_url") or lead.get("contact_page_url") or ""),
                "Company LinkedIn": str(lead.get("company_linkedin_url") or ""),
                "Instagram": str(lead.get("company_instagram_url") or lead.get("instagram_url") or ""),
                "Decision Maker": decision_maker,
                "Decision Maker LinkedIn": decision_maker_linkedin,
                "Why This Lead Is Good": why_good,
                "Main Opportunity": main_opportunity,
                "Suggested First Message": first_message,
                "Follow-Up Message": sanitize_user_facing_text(str(lead.get("follow_up_message_1") or "")),
                "Discovery Questions": sanitize_user_facing_text(json.dumps(lead.get("discovery_questions") or [], ensure_ascii=False)),
                "Last Researched": str(lead.get("last_researched_at") or lead.get("updated_at") or ""),
                "Source Notes": source_notes,
            }
        )
    return rows


def build_sales_action_rows(records: Iterable[Dict]) -> List[Dict[str, str]]:
    return build_plain_sales_rows(records, include_do_not_contact=False)


def build_export_rows(records: Iterable[Dict]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for record in records:
        lead = record.get("lead", {})
        audit = record.get("audit", {})
        score = record.get("score", {})
        pitch = _pitch_with_record_context(record)
        domain_memory = record.get("domain_memory", {})
        dm_status = str(lead.get("decision_maker_profile_status") or "")
        dm_linkedin_conf = int(lead.get("decision_maker_linkedin_confidence") or 0)
        dm_instagram_conf = int(lead.get("decision_maker_instagram_confidence") or 0)
        primary_dm_name, primary_dm_title, primary_dm_source = _primary_decision_maker(lead)
        export_dm_linkedin = dm_linkedin_conf >= 85 or dm_status == "approved"
        export_dm_instagram = dm_instagram_conf >= 85 or dm_status == "approved"
        social_notes = str(lead.get("social_enrichment_notes") or "")
        if not export_dm_linkedin and lead.get("decision_maker_linkedin_url"):
            social_notes = social_notes.replace(str(lead.get("decision_maker_linkedin_url")), "[decision-maker LinkedIn candidate requires review]")
        if not export_dm_instagram and lead.get("decision_maker_instagram_url"):
            social_notes = social_notes.replace(str(lead.get("decision_maker_instagram_url")), "[decision-maker Instagram candidate requires review]")
        row = {
                "Lead ID": str(lead.get("id", "")),
                "Canonical Lead ID": str(lead.get("canonical_lead_id") or lead.get("id") or ""),
                "Result Status": str(record.get("result_status") or ""),
                "Reuse Reason": str(record.get("reuse_reason") or ""),
                "Domain Cooldown Type": str(domain_memory.get("cooldown_type") or ""),
                "Domain Cooldown Reason": str(domain_memory.get("cooldown_reason") or domain_memory.get("rejection_reason") or ""),
                "Business Name": str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name", "")),
                "Clean Company Name": str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name", "")),
                "Raw Company Title": str(lead.get("raw_company_title") or ""),
                "Category": str(lead.get("category", "")),
                "Target Type": str(lead.get("target_type", "")),
                "Business Entity Type": str(lead.get("business_entity_type") or _business_entity_type(lead)),
                "Target Match Status": str(lead.get("target_match_status") or _target_match_status(lead, _business_entity_type(lead))),
                "Contact Review Note": str(lead.get("contact_review_note") or build_contact_review_note(lead)),
                "Country": str(lead.get("country") or lead.get("location") or ""),
                "State/Region": str(lead.get("state_region", "")),
                "City": str(lead.get("city", "")),
                "Area": str(lead.get("area", "")),
                "Website": str(lead.get("official_website") or lead.get("website", "")),
                "Company Name Confidence": str(lead.get("company_name_confidence_score") or ""),
                "Official Website Confidence": str(lead.get("official_website_confidence_score") or ""),
                "Real Estate Relevance": str(lead.get("real_estate_relevance_score") or ""),
                "Registry Verification Status": str(lead.get("registry_verification_status") or ""),
                "Registry Authority": str(lead.get("registry_authority") or ""),
                "Registry Record Name": str(lead.get("registry_record_name") or ""),
                "Registry Record ID": str(lead.get("registry_record_id") or ""),
                "Registry Source URL": str(lead.get("registry_source_url") or ""),
                "Registry Confidence": str(lead.get("registry_confidence_score") or ""),
                "Registry Evidence": str(lead.get("registry_evidence_snippet") or ""),
                "Registry Review Note": str(lead.get("registry_review_note") or ""),
                "Registry Checked At": str(lead.get("registry_checked_at") or ""),
                "ICP Fit Score": str(lead.get("icp_fit_score") or ""),
                "ICP Grade": str(lead.get("icp_fit_grade") or ""),
                "Lead Tier": str(lead.get("lead_tier") or ""),
                "Freshness Score": str(lead.get("freshness_score") or ""),
                "Stale Lead Label": str(lead.get("stale_lead_label") or ""),
                "Next Research At": str(lead.get("next_research_at") or ""),
                "Re-Research Reason": str(lead.get("re_research_reason") or ""),
                "Data Confidence": str(lead.get("data_confidence_score") or ""),
                "Contact Confidence": str(lead.get("contact_confidence_score") or ""),
                "Sales Opportunity Confidence": str(lead.get("sales_opportunity_confidence_score") or ""),
                "Validation Status": str(lead.get("validation_status") or ""),
                "Validation Sources Count": str(lead.get("validation_sources_count") or ""),
                "Contact Page": str(lead.get("contact_form_url") or lead.get("contact_page_url") or audit.get("contact_page_url") or ""),
                "Public Email": str(lead.get("public_email") or audit.get("discovered_email") or ""),
                "Email Status": str(lead.get("email_status") or ""),
                "Email Contact Intent": str(lead.get("email_contact_intent") or ""),
                "Email Source": str(lead.get("email_source_url") or ""),
                "Email Confidence": str(lead.get("email_confidence_score") or ""),
                "Email Verification Status": str(lead.get("email_verification_status") or ""),
                "Email MX Host": str(lead.get("email_verification_mx_host") or ""),
                "Email SMTP Code": str(lead.get("email_verification_smtp_code") or ""),
                "Email Verification Notes": str(lead.get("email_verification_notes") or ""),
                "Public Phone": str(lead.get("public_phone") or audit.get("discovered_phone") or ""),
                "Phone Status": str(lead.get("phone_status") or ""),
                "Phone Source": str(lead.get("phone_source_url") or ""),
                "Phone Confidence": str(lead.get("phone_confidence_score") or ""),
                "WhatsApp": str(lead.get("whatsapp_url") or lead.get("whatsapp_link") or audit.get("discovered_whatsapp") or ""),
                "WhatsApp Source": str(lead.get("whatsapp_source_url") or ""),
                "Best Contact Path": str(lead.get("best_contact_path") or lead.get("contact_path") or ""),
                "Best Contact Path Type": str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or ""),
                "Best Contact Path Quality": str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or ""),
                "Best Contact Source": str(lead.get("best_contact_source_url") or ""),
                "Contact Path": str(lead.get("contact_path") or ""),
                "Contact Path Type": str(lead.get("contact_path_type") or ""),
                "Contact Path Quality": str(lead.get("contact_path_quality") or ""),
                "Inquiry Form": str(lead.get("inquiry_form_url") or ""),
                "CRM Form": str(lead.get("crm_form_url") or ""),
                "Company LinkedIn": str(lead.get("company_linkedin_url") or ""),
                "Company LinkedIn Confidence": str(lead.get("company_linkedin_confidence") or ""),
                "Facebook": str(lead.get("company_facebook_url") or lead.get("facebook_url") or ""),
                "Facebook Confidence": str(lead.get("company_facebook_confidence") or ""),
                "Instagram": str(lead.get("company_instagram_url") or lead.get("instagram_url") or ""),
                "Instagram Confidence": str(lead.get("company_instagram_confidence") or ""),
                "Company X/Twitter": str(lead.get("company_x_url") or ""),
                "Company X/Twitter Confidence": str(lead.get("company_x_confidence") or ""),
                "Company YouTube": str(lead.get("company_youtube_url") or ""),
                "Company YouTube Confidence": str(lead.get("company_youtube_confidence") or ""),
                "Decision Maker LinkedIn": str(lead.get("decision_maker_linkedin_url") or "") if export_dm_linkedin else "",
                "Decision Maker LinkedIn Confidence": str(lead.get("decision_maker_linkedin_confidence") or "") if export_dm_linkedin else "",
                "Decision Maker Instagram": str(lead.get("decision_maker_instagram_url") or "") if export_dm_instagram else "",
                "Decision Maker Instagram Confidence": str(lead.get("decision_maker_instagram_confidence") or "") if export_dm_instagram else "",
                "Social Enrichment Status": str(lead.get("social_enrichment_status") or ""),
                "Social Confidence Notes": social_notes,
                "Decision Maker Name": primary_dm_name,
                "Decision Maker Title": primary_dm_title,
                "Decision Maker Source": primary_dm_source,
                "Decision Maker Confidence": str(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or ""),
                "Public Decision-Maker Email": str(lead.get("decision_maker_public_email") or ""),
                "Public Decision-Maker Phone": str(lead.get("decision_maker_public_phone") or ""),
                "Source": str(lead.get("source_url") or lead.get("source_name") or ""),
                "Website Audit Summary": str(lead.get("website_audit_summary") or audit.get("summary", "")),
                "Lead Capture Gap": str(lead.get("lead_capture_gap") or audit.get("lead_capture_gap", "")),
                "High-Ticket Score": str(lead.get("high_ticket_score") or score.get("score", "")),
                "Score Breakdown": json.dumps(score.get("score_breakdown") or {}, ensure_ascii=False),
                "Lead Status": str(lead.get("status", "")),
                "Export Quality Status": str(lead.get("export_quality_status") or ""),
                "Research Effort Level": str(lead.get("research_effort_level_reached") or ""),
                "Processing Effort Level": str(lead.get("effort_level_reached") or lead.get("research_effort_level_reached") or ""),
                "Research Completion Status": str(lead.get("research_completion_status") or ""),
                "Processing Completion Status": str(lead.get("processing_completion_status") or lead.get("research_completion_status") or ""),
                "Last Processing Stage": str(lead.get("last_processing_stage") or ""),
                "Processing Time Seconds": str(lead.get("processing_time_seconds") or ""),
                "Public Contact Review Status": str(lead.get("public_contact_review_status") or ""),
                "Lead Journey Review Status": str(lead.get("lead_journey_review_status") or ""),
                "Safe Outreach Summary": str(lead.get("safe_outreach_summary") or ""),
                "Safe Summary": str(lead.get("safe_summary") or lead.get("safe_outreach_summary") or ""),
                "Manual Review Reason": str(lead.get("manual_review_reason") or ""),
                "Do Not Contact Flags": json.dumps(lead.get("do_not_contact_flags") or [], ensure_ascii=False),
                "Account Brief": str(lead.get("account_brief") or ""),
                "Why Good Lead": str(lead.get("why_good_lead") or ""),
                "Strongest Trigger": str(lead.get("strongest_trigger") or ""),
                "Best Offer Match": str(lead.get("best_offer_match") or ""),
                "Why This Offer": str(lead.get("why_this_offer") or ""),
                "Expected Business Impact": str(lead.get("expected_business_impact") or ""),
                "Pain Point": str(pitch.get("main_gap") or lead.get("lead_capture_gap") or ""),
                "Lost Opportunity Angle": str(lead.get("lost_opportunity_angle") or pitch.get("lost_revenue_angle") or ""),
                "Pitch Angle": str(lead.get("pitch_angle") or pitch.get("suggested_pitch_angle", "")),
                "Suggested First Message": str(lead.get("suggested_first_message") or pitch.get("suggested_first_message", "")),
                "Follow-Up Message 1": str(lead.get("follow_up_message_1") or ""),
                "Follow-Up Message 2": str(lead.get("follow_up_message_2") or ""),
                "Discovery Call Opener": str(lead.get("discovery_call_opener") or ""),
                "Discovery Questions": json.dumps(lead.get("discovery_questions") or [], ensure_ascii=False),
                "Likely Objection": str(lead.get("likely_objection") or ""),
                "Objection Response": str(lead.get("objection_response") or ""),
                "Reachability Pre-Score": str(lead.get("reachability_pre_score") or ""),
                "Reachability Summary": str(lead.get("reachability_summary") or ""),
                "Observed Tooling": json.dumps(lead.get("observed_tooling") or [], ensure_ascii=False),
                "Objection Context": str(lead.get("objection_context") or ""),
                "Notes": str(lead.get("notes") or lead.get("review_notes") or ""),
                "Date Added": str(lead.get("date_collected") or lead.get("created_at") or ""),
            }
        for field in USER_FACING_TEXT_FIELDS:
            if field in row:
                row[field] = sanitize_user_facing_text(row[field])
        rows.append(row)
    return rows


class ExportService:
    def __init__(self, export_dir: Path = EXPORTS_DIR):
        self.export_dir = export_dir
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def export(self, records: Iterable[Dict], export_format: str, filename: str | None = None) -> Path:
        rows = build_export_rows(records)
        if not rows:
            raise ValueError("No leads matched this export. Approve leads or choose a broader export scope.")
        date_str = datetime.now().strftime("%Y-%m-%d")
        base_name = filename or f"high_ticket_real_estate_leads_{date_str}"
        export_format = export_format.lower().strip(".")
        if export_format == "csv":
            return self.to_csv(rows, f"{base_name}.csv")
        if export_format == "json":
            return self.to_json(rows, f"{base_name}.json")
        if export_format in {"md", "markdown"}:
            return self.to_markdown(rows, f"{base_name}.md")
        if export_format == "docx":
            return self.to_docx(rows, f"{base_name}.docx")
        raise ValueError(f"Unsupported export format: {export_format}")

    def export_simple_sales(
        self,
        records: Iterable[Dict],
        export_format: str,
        filename: str,
        report_meta: Dict[str, str] | None = None,
    ) -> Path:
        rows = build_simple_sales_rows(records)
        if not rows:
            raise ValueError("No leads matched this simple sales export.")
        export_format = export_format.lower().strip(".")
        if export_format == "csv":
            return self.to_csv_with_columns(rows, f"{filename}.csv", SIMPLE_SALES_COLUMNS)
        if export_format == "docx":
            return self.to_simple_docx(rows, f"{filename}.docx", report_meta or {})
        raise ValueError(f"Unsupported simple sales export format: {export_format}")

    def export_sales_action(
        self,
        records: Iterable[Dict],
        export_format: str,
        filename: str,
        report_meta: Dict[str, str] | None = None,
    ) -> Path:
        rows = build_sales_action_rows(records)
        if not rows:
            raise ValueError("No leads matched this sales action export.")
        export_format = export_format.lower().strip(".")
        if export_format == "csv":
            return self.to_csv_with_columns(rows, f"{filename}.csv", SALES_ACTION_COLUMNS)
        if export_format == "docx":
            return self.to_sales_action_docx(rows, f"{filename}.docx", report_meta or {})
        raise ValueError(f"Unsupported sales action export format: {export_format}")

    def export_internal_research(self, records: Iterable[Dict], filename: str) -> Path:
        rows = build_export_rows(records)
        if not rows:
            raise ValueError("No leads matched this internal research export.")
        return self.to_csv(rows, f"{filename}.csv")

    def to_csv(self, rows: List[Dict[str, str]], filename: str) -> Path:
        return self.to_csv_with_columns(rows, filename, EXPORT_COLUMNS)

    def to_csv_with_columns(self, rows: List[Dict[str, str]], filename: str, columns: Sequence[str]) -> Path:
        path = self.export_dir / filename
        with path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(columns))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def to_json(self, rows: List[Dict[str, str]], filename: str) -> Path:
        path = self.export_dir / filename
        with path.open("w", encoding="utf-8") as handle:
            json.dump(rows, handle, indent=2, ensure_ascii=False)
        return path

    def to_markdown(self, rows: List[Dict[str, str]], filename: str) -> Path:
        path = self.export_dir / filename
        title = f"High-Ticket Real Estate Leads - {datetime.now().strftime('%Y-%m-%d')}"
        lines = [f"# {title}", ""]
        for row in rows:
            lines.extend(
                [
                    f"## {row['Business Name']}",
                    "",
                    f"- Lead ID: {row['Lead ID']}",
                    f"- Category: {row['Category']}",
                    f"- City / Area: {row['City']} / {row['Area']}",
                    f"- Website: {row['Website']}",
                    f"- Contact: {row['Public Email']} {row['Public Phone']} {row['WhatsApp']}".strip(),
                    f"- Decision maker: {row['Decision Maker Name']} {row['Decision Maker Title']}".strip(),
                    f"- Decision-maker contact: {row['Public Decision-Maker Email']} {row['Public Decision-Maker Phone']}".strip(),
                    f"- Score: {row['High-Ticket Score']}",
                    f"- Status: {row['Lead Status']}",
                    "",
                    f"Audit summary: {row['Website Audit Summary']}",
                    "",
                    f"Lead capture gap: {row['Lead Capture Gap']}",
                    "",
                    f"Pain point: {row['Pain Point']}",
                    "",
                    f"Pitch angle: {row['Pitch Angle']}",
                    "",
                    f"Suggested first message: {row['Suggested First Message']}",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def to_docx(self, rows: List[Dict[str, str]], filename: str) -> Path:
        try:
            from docx import Document
            from docx.enum.section import WD_ORIENT
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.shared import Inches, Pt
        except ImportError as exc:
            raise RuntimeError("python-docx is required for DOCX exports. Install requirements.txt.") from exc

        path = self.export_dir / filename
        doc = Document()
        section = doc.sections[0]
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = section.page_height, section.page_width
        section.left_margin = Inches(0.45)
        section.right_margin = Inches(0.45)
        section.top_margin = Inches(0.5)
        section.bottom_margin = Inches(0.5)

        title = doc.add_heading(f"High-Ticket Real Estate Leads - {datetime.now().strftime('%Y-%m-%d')}", 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subtitle = doc.add_paragraph("Human-reviewed local research export. No outreach has been sent by this system.")
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

        for row in rows:
            doc.add_heading(row["Business Name"] or "Unnamed Lead", level=1)
            table = doc.add_table(rows=0, cols=2)
            table.style = "Light Shading Accent 1"
            for key in EXPORT_COLUMNS:
                cells = table.add_row().cells
                cells[0].text = key
                cells[1].text = row.get(key, "")
            doc.add_paragraph("")

        for paragraph in doc.paragraphs:
            for run in paragraph.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(10)
        doc.save(path)
        return path

    def to_simple_docx(self, rows: List[Dict[str, str]], filename: str, report_meta: Dict[str, str]) -> Path:
        try:
            from docx import Document
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.shared import Pt
        except ImportError as exc:
            raise RuntimeError("python-docx is required for DOCX exports. Install requirements.txt.") from exc

        path = self.export_dir / filename
        doc = Document()
        title = doc.add_heading(report_meta.get("Report Name") or "Simple Sales Export", 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for key in [
            "Run ID",
            "Country/City/Niche",
            "Export Scope",
            "Includes Previously Exported Leads",
            "Total Leads Exported",
            "Generated At",
        ]:
            doc.add_paragraph(f"{key}: {report_meta.get(key, '')}")
        doc.add_paragraph("")
        for row in rows:
            doc.add_heading(row["Company Name"] or "Unnamed Lead", level=1)
            for key in SIMPLE_SALES_COLUMNS:
                if key == "Company Name":
                    continue
                value = row.get(key, "")
                if value:
                    doc.add_paragraph(f"{key}: {value}")
            doc.add_paragraph("")
        for paragraph in doc.paragraphs:
            for run in paragraph.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(10)
        doc.save(path)
        return path

    def to_sales_action_docx(self, rows: List[Dict[str, str]], filename: str, report_meta: Dict[str, str]) -> Path:
        try:
            from docx import Document
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.shared import Pt
        except ImportError as exc:
            raise RuntimeError("python-docx is required for DOCX exports. Install requirements.txt.") from exc

        path = self.export_dir / filename
        doc = Document()
        title = doc.add_heading(report_meta.get("Report Name") or "Action Records Export", 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for key in [
            "Run ID",
            "Country/City/Niche",
            "Export Scope",
            "Includes Previously Exported Leads",
            "Total Leads Exported",
            "Generated At",
        ]:
            doc.add_paragraph(f"{key}: {report_meta.get(key, '')}")
        doc.add_paragraph("")
        for row in rows:
            doc.add_heading(row["Company"] or "Unnamed Record", level=1)
            for key in SALES_ACTION_COLUMNS:
                if key == "Company":
                    continue
                value = row.get(key, "")
                if value:
                    doc.add_paragraph(f"{key}: {value}")
            doc.add_paragraph("")
        for paragraph in doc.paragraphs:
            for run in paragraph.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(10)
        doc.save(path)
        return path
