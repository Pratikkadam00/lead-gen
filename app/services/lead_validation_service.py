from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, Optional
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

try:
    import phonenumbers
except Exception:  # pragma: no cover - fallback keeps the app usable until deps are installed.
    phonenumbers = None

from app.connectors.public_website_connector import business_name_from_url
from app.core.dedupe import normalize_domain, normalize_text
from app.services.decision_maker_extractor import (
    is_valid_decision_maker_name,
    sanitize_decision_maker_name_title,
)


NON_EVIDENCE_GAP_PHRASES = (
    "could not be audited",
    "did not load reliably",
    "without bypassing access controls",
    "safety layer blocked",
    "audit stopped",
    "could not be fully reviewed",
)


def usable_audit_gap(value: Optional[str]) -> str:
    """Return the audit gap text only when it describes a real observed gap.

    Blocked/error audits write placeholder text like "Unable to evaluate lead
    capture without bypassing access controls." Treating that as evidence
    inflated triggers, ICP scores, and outreach copy, so it is filtered here.
    """
    text = str(value or "").strip()
    lowered = text.lower()
    if any(phrase in lowered for phrase in NON_EVIDENCE_GAP_PHRASES):
        return ""
    return text


GENERIC_EMAIL_PREFIXES = {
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
}
SALES_EMAIL_PREFIXES = {"sales", "enquiry", "enquiries", "inquiry", "leasing", "partnerships", "partnership"}
GENERAL_EMAIL_PREFIXES = {"info", "contact", "hello", "office"}
MEDIA_PR_EMAIL_PREFIXES = {"media", "press", "communications", "communication", "pr"}
BLOCKED_EMAIL_PREFIXES = {"noreply", "no-reply", "privacy", "abuse", "support+spam"}
ORGANIZATION_TYPES = {
    "organization",
    "localbusiness",
    "realestateagent",
    "realestatebusiness",
    "corporation",
}
PLACEHOLDER_COMPANY_NAMES = {
    "example",
    "example company",
    "example corporation",
    "example corp",
    "example inc",
    "test company",
    "demo company",
    "your company",
    "company name",
}
SEO_TITLE_MARKERS = (
    " buy property ",
    " buy properties ",
    " for sale in ",
    " property for sale ",
    " new projects from ",
    " top developers",
    " top real estate agents",
    " best real estate agents",
    " property in ",
    " properties in ",
    " properties for sale",
    " apartments for sale",
    " villas for sale",
    " townhouses for sale",
    " off plan properties",
    " off-plan properties",
    " off plan property",
    " off-plan property",
    " off plan ",
    " off-plan ",
    " offplan ",
    " homes for sale",
    " search homes",
)
SEO_TITLE_RE = re.compile(
    r"^(?:top|best)\s+.+\s+real estate agents?$"
    r"|^(?:leading|top|best)\s+real estate agenc(?:y|ies)$"
    r"|^(?:leading|top|best)\s+.+\s+real estate agenc(?:y|ies)$"
    r"|^luxury real estate agents?\s+in\s+.+$"
    r"|^.+\s+real estate brokers?$"
    r"|^real estate agents?$"
    r"|^homes for sale$"
    r"|^properties for sale$"
    r"|^search homes$"
    r"|^buy\s+propert(?:y|ies)(?:\s+in\s+.+)?$"
    r"|^propert(?:y|ies)\s+in\s+.+$"
    r"|^off[-\s]?plan(?:\s+propert(?:y|ies))?(?:\s+in\s+.+|\s+.+)?$"
    r"|^real estate$",
    re.I,
)
LEGAL_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&.' -]{2,90}?\s+"
    r"(?:LLC|L\.L\.C\.|Ltd|Limited|Pvt\.?\s+Ltd\.?|Private Limited|LLP|Inc\.?|Corp\.?|"
    r"Realty|Properties|Developments|Developers|Estates|Homes|Group|Brokerage|Real Estate))\b"
)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
WHATSAPP_URL_RE = re.compile(r"(?i)(?:https?:)?//(?:www\.)?(?:wa\.me|api\.whatsapp\.com)[^\s<>'\"]*")
PERSON_NAME_RE = re.compile(r"^[A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+){1,3}$")
TITLE_TERMS = [
    "Founder",
    "Co-Founder",
    "CEO",
    "Chief",
    "Chief Executive Officer",
    "Managing Director",
    "Director",
    "Manager",
    "Principal",
    "Chairman",
    "Head",
    "Partner",
    "Broker Owner",
    "President",
]
TITLE_RE = r"(Founder|Co-Founder|CEO|Chief|Chief Executive Officer|Managing Director|Director|Manager|Principal|Chairman|Head|Partner|Broker Owner|President)"
NAME_RE = r"([A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+){1,3})"


@dataclass(frozen=True)
class CompanyNameResult:
    name: str
    confidence: int
    reason: str
    needs_manual_review: bool = False


@dataclass(frozen=True)
class EmailValidationResult:
    email: Optional[str]
    confidence: int
    status: str
    source_url: Optional[str] = None
    contact_intent: str = "weak_contact"


@dataclass(frozen=True)
class PhoneValidationResult:
    phone: Optional[str]
    confidence: int
    status: str
    source_url: Optional[str] = None


@dataclass(frozen=True)
class DecisionMakerValidationResult:
    name: Optional[str]
    title: Optional[str]
    confidence: int
    source_url: Optional[str]


@dataclass(frozen=True)
class ContactPathAssessment:
    contact_path_type: str
    contact_path_quality: str
    reason: str


@dataclass(frozen=True)
class ContactPathSelection:
    best_contact_path: Optional[str]
    best_contact_path_type: str
    best_contact_path_quality: str
    best_contact_source_url: Optional[str]
    reason: str


BUSINESS_ENTITY_TYPES = {
    "Individual luxury agent",
    "Agent team",
    "Brokerage office",
    "Estate agency",
    "Premium brokerage",
    "Real estate developer",
    "Project marketing company",
    "Property consultant",
    "Real estate company - needs review",
    "Unknown / needs review",
}
TARGET_MATCH_STATUSES = {"Exact fit", "Good adjacent fit", "Needs review", "Not a fit"}
BROKERAGE_OFFICE_PATH_TERMS = (
    "office",
    "brokerage",
    "estate-agents",
    "real-estate-agents",
    "san-francisco-brokerage",
    "branch",
    "locations",
)
BROKERAGE_BRAND_TERMS = (
    "brokerage",
    "brokerages",
    "realty",
    "sotheby",
    "sotheby's",
    "compass",
    "elliman",
    "coldwell banker",
    "corcoran",
    "christie's",
    "keller williams",
    "century 21",
)
DEVELOPER_TERMS = ("developer", "developments", "master developer", "property developer", "real estate development")
DEVELOPER_IDENTITY_TERMS = (
    "property developer",
    "real estate developer",
    "real estate development",
    "master developer",
    "residential developer",
    "commercial developer",
    "leading real estate developer",
    "leading property developer",
)
DEVELOPER_EVIDENCE_TERMS = (
    "our developments",
    "our projects",
    "our communities",
    "our master communities",
    "we develop",
    "we build",
    "we construct",
    "we deliver",
    "developed by us",
    "built by us",
    "delivered projects",
    "delivered communities",
    "project portfolio",
    "development portfolio",
    "construction progress",
    "under construction",
    "handover",
    "masterplan",
    "master community",
    "in-house projects",
    "own projects",
    "own developments",
    "project handover",
    "completion date",
    "developments portfolio",
)
PROJECT_MARKETING_TERMS = ("project marketing", "new launch marketing", "launch sales", "off plan sales", "off-plan sales")
PROPERTY_CONSULTANT_TERMS = ("property consultant", "real estate consultant", "investment advisor", "property advisory")
ESTATE_AGENCY_TERMS = (
    "estate agent",
    "estate agents",
    "estate agency",
    "real estate agency",
    "letting agent",
    "letting agents",
    "lettings",
    "property lettings",
    "sales and lettings",
    "lettings and sales",
    "property sales",
    "property management",
    "property managers",
    "our agents",
    "property agents",
    "real estate agents",
    "new homes for sale",
    "residential sales",
    "residential lettings",
)
AGENT_TEAM_TERMS = ("team", "group", "partners", "associates")
INDIVIDUAL_AGENT_TERMS = (
    "luxury real estate agent",
    "real estate agent",
    "realtor",
    "broker associate",
    "listing agent",
    "buyers agent",
    "seller agent",
)
LISTING_OR_PORTAL_TERMS = (
    "properties for sale",
    "property for sale",
    "homes for sale",
    "apartments for sale",
    "villas for sale",
    "search properties",
    "search homes",
    "browse properties",
    "featured properties",
    "latest properties",
    "property listings",
    "listing portal",
    "property portal",
    "buy property",
    "buy off plan",
    "off plan properties",
    "off-plan properties",
    "properties from top developers",
    "top developers",
    "all developers",
    "multiple developers",
    "developers in dubai",
)
BROKERAGE_SERVICE_TERMS = (
    "real estate brokerage",
    "estate agency",
    "real estate agency",
    "estate agents",
    "estate agent",
    "brokerage",
    "broker",
    "brokers",
    "realty",
    "our agents",
    "letting agents",
    "lettings",
    "property lettings",
    "sales and lettings",
    "lettings and sales",
    "property sales",
    "property management",
    "property consultants",
    "buying and selling",
    "renting and selling",
)
PREMIUM_BROKERAGE_TERMS = (
    "premium brokerage",
    "luxury brokerage",
    "luxury real estate",
    "prime property",
    "high-end property",
    "high end property",
    "ultra luxury",
    "sotheby",
    "sotheby's",
    "christie's",
    "compass luxury",
)


COUNTRY_REGION = {
    "india": "IN",
    "united arab emirates": "AE",
    "uae": "AE",
    "dubai": "AE",
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "GB",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "singapore": "SG",
    "qatar": "QA",
    "saudi arabia": "SA",
}


def country_to_region(country: Optional[str]) -> Optional[str]:
    return COUNTRY_REGION.get(normalize_text(country))


def is_brokerage_office_url(url: Optional[str]) -> bool:
    path = urlparse(str(url or "")).path.lower()
    return any(term in path for term in BROKERAGE_OFFICE_PATH_TERMS)


INSTITUTIONAL_DOMAIN_LABELS = {
    "cityof",
    "townof",
    "countyof",
    "municipality",
    "municipal",
    "council",
    "chamber",
    "authority",
    "ministry",
    "department",
    "cityhall",
    "school",
    "college",
    "university",
}
REAL_ESTATE_ASSOCIATION_DOMAIN_LABELS = {
    "creb",
    "mls",
    "realtorsassociation",
    "realtorassociation",
    "boardofrealtors",
    "realestateboard",
    "realtorsboard",
    "realtorboard",
}
KNOWN_REAL_ESTATE_ASSOCIATION_DOMAINS = {
    "creb.com",
    "crebnow.com",
    "nar.realtor",
    "realtor.ca",
    "realtors.org",
    "car.org",
    "trebhome.com",
    "trreb.ca",
    "rebgv.org",
}
KNOWN_MUNICIPAL_CA_DOMAINS = {
    "barrie.ca",
    "brampton.ca",
    "burnaby.ca",
    "burlington.ca",
    "calgary.ca",
    "edmonton.ca",
    "guelph.ca",
    "halifax.ca",
    "hamilton.ca",
    "kelowna.ca",
    "kitchener.ca",
    "london.ca",
    "markham.ca",
    "mississauga.ca",
    "montreal.ca",
    "oakville.ca",
    "ottawa.ca",
    "regina.ca",
    "richmond.ca",
    "saskatoon.ca",
    "surrey.ca",
    "toronto.ca",
    "vancouver.ca",
    "victoria.ca",
    "waterloo.ca",
    "windsor.ca",
    "winnipeg.ca",
}
INSTITUTIONAL_TEXT_PATTERNS = (
    r"\bcity of\b",
    r"\btown of\b",
    r"\bcounty of\b",
    r"\bmunicipal government\b",
    r"\bofficial city\b",
    r"\bcity council\b",
    r"\btown council\b",
    r"\bcounty council\b",
    r"\bchamber of commerce\b",
    r"\bboard of trade\b",
    r"\bgovernment of\b",
    r"\bministry of\b",
    r"\bdepartment of\b",
    r"\buniversity\b",
    r"\bcollege\b",
    r"\bpublic school\b",
)
REAL_ESTATE_ASSOCIATION_TEXT_PATTERNS = (
    r"\bboard of realtors\b",
    r"\brealtors? association\b",
    r"\bassociation of realtors\b",
    r"\breal estate board\b",
    r"\bcalgary real estate board\b",
    r"\bmultiple listing service\b",
    r"\bmls\b.{0,80}\bassociation\b",
    r"\bmls\b.{0,80}\bboard\b",
    r"\breal estate association\b",
    r"\bindustry association\b",
    r"\bprofessional association\b",
    r"\bmember association\b",
)
INSTITUTIONAL_REJECTION_MESSAGE = (
    "Rejected because the domain appears to be a government, municipal, education, chamber, or public institution site."
)
INDUSTRY_ASSOCIATION_REJECTION_MESSAGE = (
    "Rejected as industry_association because the domain appears to be a real estate board, MLS body, realtor association, or industry association."
)


def institutional_rejection_reason(
    url: Optional[str],
    title: str = "",
    snippet: str = "",
    html: str = "",
) -> str:
    """Return a rejection reason when a candidate is an institution, not a sales lead."""
    domain = normalize_domain(url)
    if not domain:
        return ""
    labels = [part for part in domain.split(".") if part]
    suffix = ".".join(labels[-2:]) if len(labels) >= 2 else domain
    if suffix in KNOWN_REAL_ESTATE_ASSOCIATION_DOMAINS or domain in KNOWN_REAL_ESTATE_ASSOCIATION_DOMAINS:
        return INDUSTRY_ASSOCIATION_REJECTION_MESSAGE
    if suffix in KNOWN_MUNICIPAL_CA_DOMAINS or domain in KNOWN_MUNICIPAL_CA_DOMAINS:
        return INSTITUTIONAL_REJECTION_MESSAGE
    if domain.endswith((".gov", ".edu")) or ".gov." in domain or ".edu." in domain:
        return INSTITUTIONAL_REJECTION_MESSAGE
    if len(labels) >= 2 and labels[-2] in {"gov", "edu", "ac"}:
        return INSTITUTIONAL_REJECTION_MESSAGE
    compact_labels = {re.sub(r"[^a-z0-9]+", "", label.lower()) for label in labels}
    if compact_labels & REAL_ESTATE_ASSOCIATION_DOMAIN_LABELS:
        return INDUSTRY_ASSOCIATION_REJECTION_MESSAGE
    if compact_labels & INSTITUTIONAL_DOMAIN_LABELS:
        return INSTITUTIONAL_REJECTION_MESSAGE
    text = normalize_text(" ".join([title or "", snippet or "", BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)[:3000]]))
    if any(re.search(pattern, text, flags=re.I) for pattern in REAL_ESTATE_ASSOCIATION_TEXT_PATTERNS):
        return INDUSTRY_ASSOCIATION_REJECTION_MESSAGE
    if any(re.search(pattern, text, flags=re.I) for pattern in INSTITUTIONAL_TEXT_PATTERNS):
        return INSTITUTIONAL_REJECTION_MESSAGE
    return ""


def has_listing_or_portal_evidence(blob: str) -> bool:
    return any(term in blob for term in LISTING_OR_PORTAL_TERMS)


def has_brokerage_service_evidence(blob: str) -> bool:
    return any(term in blob for term in BROKERAGE_SERVICE_TERMS)


def has_estate_agency_evidence(blob: str) -> bool:
    return any(term in blob for term in ESTATE_AGENCY_TERMS)


def has_premium_brokerage_evidence(blob: str) -> bool:
    return any(term in blob for term in PREMIUM_BROKERAGE_TERMS)


def has_real_estate_company_evidence(blob: str) -> bool:
    return any(
        term in blob
        for term in [
            "real estate",
            "property",
            "properties",
            "homes",
            "residences",
            "off plan",
            "off-plan",
            "new launch",
            "register interest",
        ]
    )


def has_developer_business_evidence(blob: str) -> bool:
    normalized = normalize_text(blob)
    if not normalized:
        return False
    listing_or_brokerage = has_listing_or_portal_evidence(normalized) or has_brokerage_service_evidence(normalized)
    third_party_developer_context = any(
        term in normalized
        for term in [
            "top developers",
            "all developers",
            "multiple developers",
            "developers in dubai",
            "from developers",
            "from top developers",
        ]
    )
    owner_evidence = any(term in normalized for term in DEVELOPER_EVIDENCE_TERMS)
    owner_language = any(
        term in normalized
        for term in [
            "our projects",
            "our developments",
            "our communities",
            "we develop",
            "we build",
            "we construct",
            "master developer",
            "developed by us",
            "built by us",
        ]
    )
    developer_identity = any(term in normalized for term in DEVELOPER_IDENTITY_TERMS)
    developer_brand_identity = developer_identity and any(
        term in normalized
        for term in [
            " development",
            " developments",
            " developer",
            " developers",
            " llc",
            " l.l.c",
            " group",
        ]
    )
    if developer_brand_identity and not listing_or_brokerage and not third_party_developer_context:
        return True
    if owner_evidence and developer_identity and not (third_party_developer_context and not owner_language):
        if listing_or_brokerage and not owner_language:
            return False
        return True
    if owner_evidence and owner_language and not (listing_or_brokerage and not owner_language):
        return True
    property_context = any(term in normalized for term in ["real estate", "property", "residential", "commercial"])
    project_context = any(term in normalized for term in ["project", "projects", "communities", "residences", "developments"])
    build_context = any(term in normalized for term in ["build", "built", "construct", "construction", "handover", "deliver"])
    return (
        property_context
        and project_context
        and build_context
        and (developer_identity or owner_language)
        and not third_party_developer_context
        and not (listing_or_brokerage and not owner_language)
    )


def classify_business_entity_type(
    *,
    url: str = "",
    title: str = "",
    html: str = "",
    business_category: str = "",
    target_type: str = "",
    company_name: str = "",
) -> str:
    soup_text = ""
    if html:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        soup_text = soup.get_text(" ", strip=True)[:8000]
    path = urlparse(url or "").path.lower()
    domain = normalize_domain(url)
    page_blob = normalize_text(" ".join([title, soup_text, company_name, path, domain]))
    blob = page_blob
    if institutional_rejection_reason(url, title=title, html=html):
        return "Unknown / needs review"

    has_brokerage_brand = any(term in blob for term in BROKERAGE_BRAND_TERMS)
    individual_agent_signal = any(term in blob for term in INDIVIDUAL_AGENT_TERMS)
    plural_or_agency_signal = any(
        term in blob
        for term in [
            "estate agents",
            "real estate agents",
            "our agents",
            "agency",
            "team",
            "group",
            "lettings",
            "sales and lettings",
            "property management",
        ]
    )
    if individual_agent_signal and not plural_or_agency_signal:
        return "Individual luxury agent"
    if is_brokerage_office_url(url) and (
        has_brokerage_brand or any(term in blob for term in ["brokerage", "estate agents", "real estate agents"])
    ):
        return "Brokerage office"

    listing_or_portal = has_listing_or_portal_evidence(blob)
    brokerage_service = has_brokerage_service_evidence(blob)

    if brokerage_service and not has_developer_business_evidence(blob):
        if any(term in blob for term in PROPERTY_CONSULTANT_TERMS):
            return "Property consultant"
        if has_premium_brokerage_evidence(blob) or has_brokerage_brand:
            return "Premium brokerage"
        if has_estate_agency_evidence(blob):
            return "Estate agency"
        return "Premium brokerage"
    if any(term in blob for term in PROJECT_MARKETING_TERMS) and not listing_or_portal:
        return "Project marketing company"
    if has_developer_business_evidence(blob) and not any(term in blob for term in INDIVIDUAL_AGENT_TERMS):
        return "Real estate developer"
    if any(term in blob for term in PROPERTY_CONSULTANT_TERMS):
        return "Property consultant"
    if any(term in blob for term in ["luxury brokerage", "premium brokerage", "real estate brokerage"]):
        return "Premium brokerage"
    if has_brokerage_brand and any(term in blob for term in ["luxury", "premium", "brokerage", "realty", "homes"]):
        return "Premium brokerage"
    if has_estate_agency_evidence(blob):
        return "Estate agency"
    if any(term in blob for term in AGENT_TEAM_TERMS) and any(term in blob for term in INDIVIDUAL_AGENT_TERMS):
        return "Agent team"
    if any(term in blob for term in INDIVIDUAL_AGENT_TERMS):
        return "Individual luxury agent"
    if any(term in blob for term in ["brokerage", "realty", "estate agency"]):
        return "Premium brokerage"
    if has_real_estate_company_evidence(blob):
        return "Real estate company - needs review"
    return "Unknown / needs review"


def classify_target_match_status(
    business_entity_type: Optional[str],
    target_type: Optional[str],
    strict_target_match: bool = False,
) -> str:
    entity = business_entity_type if business_entity_type in BUSINESS_ENTITY_TYPES else "Unknown / needs review"
    target = normalize_text(target_type)
    wants_developer = any(term in target for term in ["developer", "development", "off plan", "off-plan", "project"])
    wants_brokerage = any(
        term in target
        for term in ["brokerage", "broker", "agency", "estate agent", "realtor", "property consultant", "premium"]
    )
    wants_estate_agency = any(term in target for term in ["estate agency", "real estate agency", "estate agent", "lettings"])
    mixed_target = wants_developer and wants_brokerage

    if entity in {"Unknown / needs review", "Real estate company - needs review"}:
        return "Needs review"
    if mixed_target:
        if entity in {"Real estate developer", "Project marketing company", "Premium brokerage", "Brokerage office"}:
            return "Exact fit"
        if entity in {"Estate agency", "Property consultant", "Agent team"}:
            return "Good adjacent fit"
        if entity == "Individual luxury agent":
            return "Needs review" if strict_target_match else "Good adjacent fit"
    if wants_developer:
        if entity in {"Real estate developer", "Project marketing company"}:
            return "Exact fit"
        if entity in {"Premium brokerage", "Brokerage office", "Estate agency", "Property consultant", "Agent team"}:
            return "Good adjacent fit"
        if entity == "Individual luxury agent":
            return "Needs review"
    if wants_brokerage:
        if entity in {"Premium brokerage", "Brokerage office"}:
            return "Exact fit"
        if entity == "Estate agency":
            return "Exact fit" if wants_estate_agency else "Good adjacent fit"
        if entity in {"Agent team", "Individual luxury agent", "Real estate developer", "Project marketing company", "Property consultant"}:
            return "Good adjacent fit"
    return "Needs review"


def build_contact_review_note(lead: dict) -> str:
    notes: list[str] = []
    entity = str(lead.get("business_entity_type") or "")
    method = str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").lower()
    website_domain = normalize_domain(lead.get("official_website") or lead.get("website"))
    email = str(lead.get("public_email") or "").strip()
    if email and "@" in email:
        email_domain = email.rsplit("@", 1)[-1].lower().replace("www.", "")
        if website_domain and email_domain != website_domain and not email_domain.endswith(f".{website_domain}"):
            notes.append("Email may belong to a related branch. Review before using.")
        if classify_email_contact_intent(email) == "media_pr_contact":
            notes.append("This looks like a media/PR inbox. Use only if no better contact exists.")

    phone = str(lead.get("public_phone") or "").strip()
    if phone and method == "phone":
        source_url = str(lead.get("phone_source_url") or lead.get("best_contact_source_url") or "").lower()
        source_path = urlparse(source_url).path.lower()
        source_domain = normalize_domain(source_url)
        digits = re.sub(r"\D+", "", phone)
        if entity == "Brokerage office" and source_path.strip("/") in {"", "contact", "contact-us"}:
            notes.append("Phone may be a corporate/general number. Check before calling.")
        if website_domain and source_domain and source_domain != website_domain:
            notes.append("Phone source may belong to another branch. Review before using.")
        if digits.startswith(("800", "1800")) or "corporate" in source_url or "head-office" in source_url:
            notes.append("Phone may be a corporate/general number. Check before calling.")

    if not notes and entity in {"Brokerage office", "Agent team", "Individual luxury agent"} and lead.get("public_phone"):
        notes.append("Contact method looks usable, but verify it matches this location.")
    return " ".join(dict.fromkeys(notes))


def is_url_like_company_name(value: Optional[str]) -> bool:
    raw = re.sub(r"\s+", " ", value or "").strip(" /")
    if not raw:
        return False
    if re.search(r"!?\[[^\]]+\]\(https?://[^)]+\)", raw, flags=re.I):
        return True
    lowered = raw.lower()
    if "http://" in lowered or "https://" in lowered or lowered.startswith("www."):
        return True
    return bool(re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/.*)?", lowered))


def strip_company_noise(value: str) -> str:
    clean = re.sub(r"\s+", " ", value or "").strip()
    clean = re.sub(r"^/+", "", clean).strip()
    clean = re.sub(r"!\[([^\]]*)\]\(https?://[^)]+\)", r"\1", clean, flags=re.I)
    clean = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", clean, flags=re.I)
    clean = re.sub(r"\bhttps?://[^\s)]+", " ", clean, flags=re.I)
    clean = re.sub(r"\s*(?:\||-|–|—|:)\s*(official website|home|contact us|about us)\s*$", "", clean, flags=re.I)
    clean = re.sub(r"\b(official website|homepage|home page)\b", "", clean, flags=re.I)
    return re.sub(r"\s+", " ", clean).strip(" -|:,.")


def clean_company_name(name: Optional[str], website: Optional[str] = None) -> str:
    raw = strip_company_noise(name or "")
    domain_fallback = domain_brand_fallback(website)
    if not raw:
        return domain_fallback
    if is_url_like_company_name(name) and domain_fallback:
        return domain_fallback
    if raw.startswith("@") and domain_fallback:
        return domain_fallback
    raw_compact = re.sub(r"[^A-Za-z0-9]+", "", raw)
    fallback_compact = re.sub(r"[^A-Za-z0-9]+", "", domain_fallback)
    if (
        raw_compact
        and domain_fallback
        and raw_compact.lower() == fallback_compact.lower()
        and domain_fallback != raw
        and not re.search(r"\s|&", raw)
        and " " in domain_fallback
        and not is_generic_company_name(domain_fallback)
    ):
        return domain_fallback
    brand = _domain_brand(website)
    candidates = _split_title_candidates(raw)
    useful = [candidate for candidate in candidates if not is_generic_company_name(candidate)]
    if brand:
        brand_norm = normalized_company_name(brand)
        for candidate in useful:
            candidate_norm = normalized_company_name(candidate)
            if candidate_norm and (candidate_norm == brand_norm or candidate_norm in brand_norm):
                return strip_company_noise(candidate)
        for candidate in useful:
            candidate_norm = normalized_company_name(candidate)
            if candidate_norm and brand_norm in candidate_norm:
                return strip_company_noise(candidate)
        for candidate in useful:
            if re.search(rf"\b{re.escape(brand)}\b", candidate, flags=re.I):
                return strip_company_noise(candidate)
    if useful:
        return strip_company_noise(useful[0])
    if domain_fallback and not is_generic_company_name(domain_fallback):
        return domain_fallback
    if domain_fallback:
        return domain_fallback
    return _title_brand_part(raw)


NON_BRAND_SUBDOMAINS = {
    "www",
    "web",
    "support",
    "blog",
    "shop",
    "mail",
    "app",
    "apps",
    "portal",
    "m",
    "en",
    "info",
    "my",
    "go",
    "home",
}


def _domain_brand(website: Optional[str]) -> str:
    domain = normalize_domain(website)
    if not domain:
        return ""
    parts = domain.split(".")
    while len(parts) > 2 and parts[0] in NON_BRAND_SUBDOMAINS:
        parts = parts[1:]
    if len(parts) >= 3 and parts[-2] in {"co", "com", "net", "org"}:
        brand = parts[-3]
    else:
        brand = parts[0]
    return re.sub(r"[-_]+", " ", brand).strip()


DOMAIN_BRAND_SUFFIXES = (
    "developments",
    "development",
    "developers",
    "developer",
    "properties",
    "property",
    "realestate",
    "realty",
    "estates",
    "estate",
    "homes",
    "group",
    "brokerage",
    "brokers",
    "broker",
    "realtors",
    "realtor",
    "consultants",
    "consultant",
)

DOMAIN_BRAND_OVERRIDES = {
    "aeontrisl": "Aeon Trisl",
}


BRAND_ACRONYMS = {
    "uae",
    "usa",
    "uk",
    "us",
    "dxb",
    "nyc",
    "la",
    "sf",
}


def _title_brand_part(value: str) -> str:
    value = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value or "")
    value = re.sub(r"[-_]+", " ", value)
    parts = []
    for part in value.split():
        lowered = part.lower()
        if lowered in BRAND_ACRONYMS or (part.isalpha() and part.isupper() and len(part) <= 4):
            parts.append(lowered.upper())
        else:
            parts.append(part.capitalize())
    return " ".join(parts)


BRAND_WORD_HINTS = (
    "noble",
    "black",
    "partners",
    "partner",
    "and",
    "real",
    "estate",
    "property",
    "properties",
    "development",
    "developments",
    "developer",
    "developers",
    "realty",
    "homes",
    "group",
    "brokerage",
    "agency",
    "luxury",
    # Common english/geo/real-estate tokens so concatenated domains such as
    # "thenewyorkcitybroker" can be split into "The New York City Broker".
    "the",
    "new",
    "york",
    "city",
    "broker",
    "brokers",
    "realtor",
    "realtors",
    "agent",
    "agents",
    "home",
    "house",
    "houses",
    "housing",
    "villa",
    "villas",
    "apartment",
    "apartments",
    "condo",
    "condos",
    "residence",
    "residences",
    "residential",
    "living",
    "capital",
    "invest",
    "investment",
    "investments",
    "premier",
    "premium",
    "prime",
    "elite",
    "first",
    "best",
    "top",
    "one",
    "team",
    "global",
    "international",
    "coastal",
    "urban",
    "metro",
    "bay",
    "lake",
    "hill",
    "hills",
    "park",
    "view",
    "views",
    "land",
    "lands",
    "key",
    "keys",
    "gold",
    "golden",
    "royal",
    "crown",
    "star",
    "blue",
    "green",
    "white",
    "silver",
    "sun",
    "sea",
    "ocean",
    "beach",
    "palm",
    "springs",
    "valley",
    "ridge",
    "point",
    "place",
    "square",
    "plaza",
    "tower",
    "towers",
    "dubai",
    "london",
    "miami",
    "texas",
    "florida",
    "california",
    "chicago",
    "boston",
    "austin",
    "denver",
    "seattle",
    "sydney",
    "melbourne",
    "toronto",
    "vancouver",
    "mumbai",
    "delhi",
    "bangalore",
    "pune",
    "your",
    "our",
    "all",
    "pro",
    "smart",
    "modern",
    "signature",
    "select",
    "exclusive",
    "trust",
    "north",
    "south",
    "east",
    "west",
    "central",
    "dallas",
    "houston",
    "phoenix",
    "atlanta",
    "builders",
    "builder",
    "build",
    "construction",
)


def _split_concatenated_brand(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "", (value or "").lower())
    if not lowered or not lowered.isalpha() or len(lowered) < 10:
        return value

    memo: dict[int, list[str] | None] = {}

    def split_from(index: int) -> list[str] | None:
        if index == len(lowered):
            return []
        if index in memo:
            return memo[index]
        for word in sorted(BRAND_WORD_HINTS, key=len, reverse=True):
            if lowered.startswith(word, index):
                rest = split_from(index + len(word))
                if rest is not None:
                    memo[index] = [word, *rest]
                    return memo[index]
        memo[index] = None
        return None

    parts = split_from(0)
    if not parts or "".join(parts) != lowered or len(parts) < 2:
        return value
    return " ".join(parts)


def domain_brand_fallback(website: Optional[str]) -> str:
    brand = _domain_brand(website)
    if not brand:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9]+", " ", brand).strip()
    override = DOMAIN_BRAND_OVERRIDES.get(re.sub(r"[^a-z0-9]+", "", cleaned.lower()))
    if override:
        return override
    split_cleaned = _split_concatenated_brand(cleaned)
    if split_cleaned != cleaned:
        cleaned = split_cleaned
    if " " in cleaned:
        tokens = cleaned.split()
        last = tokens[-1]
        lowered_last = last.lower()
        for suffix in DOMAIN_BRAND_SUFFIXES:
            if lowered_last.endswith(suffix) and len(lowered_last) > len(suffix) + 2:
                prefix = last[: -len(suffix)]
                suffix_label = "Real Estate" if suffix == "realestate" else suffix
                tokens[-1:] = [prefix, suffix_label]
                return _title_brand_part(" ".join(part for part in tokens if part)).strip()
        return _title_brand_part(cleaned).replace(" And ", " & ")
    lowered = cleaned.lower()
    for suffix in DOMAIN_BRAND_SUFFIXES:
        if lowered.endswith(suffix) and len(lowered) > len(suffix) + 2:
            prefix = cleaned[: -len(suffix)]
            suffix_label = "Real Estate" if suffix == "realestate" else suffix
            return f"{_title_brand_part(prefix)} {_title_brand_part(suffix_label)}".strip()
    if cleaned.isalpha() and len(cleaned) <= 4:
        return cleaned.upper()
    return _title_brand_part(cleaned).replace(" And ", " & ")


def is_generic_company_name(name: Optional[str], target_terms: Iterable[str] = ()) -> bool:
    if not name:
        return True
    if is_url_like_company_name(name):
        return True
    clean = strip_company_noise(name)
    if is_url_like_company_name(clean):
        return True
    if clean.startswith("@") or re.fullmatch(r"@?[A-Za-z0-9_]+", clean or "") and "_" in clean:
        return True
    if "[[" in clean or "]]" in clean or "{{" in clean or "}}" in clean:
        # Template artifacts like "[[Organization]]" scraped from schema markup.
        return True
    lowered = normalize_text(clean)
    blocked_exact = {
        "",
        "home",
        "homepage",
        "homes",
        "support",
        "organization",
        "company",
        "index",
        "welcome",
        "contact",
        "contact us",
        "about",
        "about us",
        "blog",
        "from our blog",
        "news",
        "privacy policy",
        "terms conditions",
        "luxury real estate",
        "luxury real estate developer",
        "real estate developer",
        "real estate developers",
        "real estate agents",
        "real estate agency",
        "premium real estate",
        "property developer",
        "property in uae",
        "properties in uae",
        "buy property in uae",
        "buy properties in uae",
        "buy off plan property",
        "buy offplan property",
        "off plan property",
        "off plan properties",
        "off plan property in dubai",
        "off plan properties in dubai",
        "offplan dubai",
        "uae offplan",
        "navigation home real estate",
        "property",
        "properties",
        "development",
        "developer",
        "lead",
        "projects",
    }
    if lowered in blocked_exact:
        return True
    if lowered in PLACEHOLDER_COMPANY_NAMES:
        return True
    if SEO_TITLE_RE.search(clean):
        return True
    if any(marker in f" {lowered} " for marker in SEO_TITLE_MARKERS):
        return True
    if _keyword_phrase_without_brand(clean, target_terms):
        return True
    if lowered in {normalize_text(term) for term in target_terms if term}:
        return True
    if len(clean) < 3 or len(clean) > 100:
        return True
    if re.search(r"\d{4}", clean):
        return True
    generic_words = {
        "real",
        "estate",
        "property",
        "properties",
        "development",
        "developer",
        "developers",
        "agents",
        "agency",
    }
    words = set(lowered.split())
    if words and words.issubset(generic_words):
        return True
    return False


KEYWORD_PHRASE_WORDS = {
    "buy",
    "buyoffplan",
    "sell",
    "rent",
    "property",
    "properties",
    "real",
    "estate",
    "off",
    "plan",
    "offplan",
    "developer",
    "developers",
    "broker",
    "brokerage",
    "agency",
    "agent",
    "agents",
    "new",
    "project",
    "projects",
    "home",
    "homes",
    "villa",
    "villas",
    "apartment",
    "apartments",
    "luxury",
    "premium",
    "uae",
    "dubai",
    "abu",
    "dhabi",
    "india",
    "usa",
    "uk",
    "in",
    "for",
    "sale",
}


def _keyword_phrase_without_brand(name: str, target_terms: Iterable[str] = ()) -> bool:
    lowered = normalize_text(name)
    if not lowered:
        return True
    markers = ["buy", "property", "properties", "off plan", "offplan", "real estate", "dubai", "uae"]
    if not any(marker in lowered for marker in markers):
        return False
    words = re.findall(r"[a-z0-9]+", lowered)
    if not words:
        return True
    target_words = {
        word
        for term in target_terms
        for word in re.findall(r"[a-z0-9]+", normalize_text(str(term or "")))
    }
    generic_words = KEYWORD_PHRASE_WORDS | target_words
    distinct_words = [word for word in words if word not in generic_words]
    if not distinct_words:
        return True
    return False


def extract_company_name(
    url: str,
    html: str,
    fallback_title: str = "",
    target_terms: Iterable[str] = (),
) -> CompanyNameResult:
    soup = BeautifulSoup(html or "", "html.parser")
    target_terms = [term for term in target_terms if term]

    for candidate in _logo_alt_names(soup):
        clean = clean_company_name(candidate, url)
        if not is_generic_company_name(clean, target_terms):
            return CompanyNameResult(clean, 92, "logo alt text")

    for candidate in _footer_copyright_names(soup):
        clean = clean_company_name(candidate, url)
        if not is_generic_company_name(clean, target_terms):
            return CompanyNameResult(clean, 90, "footer copyright line")

    for candidate in _about_heading_names(soup):
        clean = clean_company_name(candidate, url)
        if not is_generic_company_name(clean, target_terms):
            return CompanyNameResult(clean, 86, "about heading")

    tag = soup.find("meta", attrs={"property": "og:site_name"})
    if tag and tag.get("content"):
        clean = clean_company_name(str(tag["content"]), url)
        if not is_generic_company_name(clean, target_terms):
            return CompanyNameResult(clean, 84, "Open Graph site name")

    for candidate in _structured_org_names(soup):
        clean = clean_company_name(candidate, url)
        if not is_generic_company_name(clean, target_terms):
            return CompanyNameResult(clean, 82, "schema.org organization name")

    title = soup.title.string if soup.title and soup.title.string else fallback_title
    for candidate in _split_title_candidates(title or ""):
        if is_generic_company_name(candidate, target_terms):
            continue
        clean = clean_company_name(candidate, url)
        if not is_generic_company_name(clean, target_terms):
            confidence = 72 if _has_brand_signal(clean) else 62
            return CompanyNameResult(clean, confidence, "official site title")

    for selector in ["h1", "[class*=brand]", "[class*=logo]", "[id*=brand]", "[id*=logo]"]:
        for node in soup.select(selector):
            clean = strip_company_noise(node.get_text(" ", strip=True))
            if not is_generic_company_name(clean, target_terms):
                return CompanyNameResult(clean, 68, "homepage brand signal", needs_manual_review=True)

    fallback = business_name_from_url(url)
    fallback = clean_company_name(fallback, url)
    generic_fallback = is_generic_company_name(fallback, target_terms)
    confidence = 55 if not generic_fallback else 30
    return CompanyNameResult(
        fallback,
        confidence,
        "domain fallback; verify company name before outreach",
        needs_manual_review=True,
    )


def _logo_alt_names(soup: BeautifulSoup) -> list[str]:
    names: list[str] = []
    for image in soup.find_all("img"):
        alt = str(image.get("alt") or "").strip()
        if not alt:
            continue
        image_context = " ".join(
            str(value or "")
            for value in [
                image.get("src"),
                image.get("class"),
                image.get("id"),
                image.get("aria-label"),
                alt,
            ]
        ).lower()
        if "logo" not in image_context and "brand" not in image_context:
            continue
        clean = strip_company_noise(re.sub(r"\blogo\b", "", alt, flags=re.I))
        if clean:
            names.append(clean)
    return names


def _footer_copyright_names(soup: BeautifulSoup) -> list[str]:
    names: list[str] = []
    footer_text = " | ".join(
        node.get_text(" | ", strip=True) for node in soup.find_all(["footer", "address"])
    )
    if not footer_text:
        return names
    for segment in re.split(r"\s+[|•]\s+|[\n\r]+", footer_text):
        if not re.search(r"(?:\u00a9|&copy;|\(c\)|copyright)", segment, flags=re.I):
            continue
        clean = re.sub(r"(?:\u00a9|&copy;|\(c\)|copyright)", " ", segment, flags=re.I)
        clean = re.sub(r"\b(?:19|20)\d{2}(?:\s*[-/]\s*(?:19|20)\d{2})?\b", " ", clean)
        clean = re.sub(r"\ball rights reserved\b.*$", " ", clean, flags=re.I)
        clean = re.sub(r"\bprivacy policy\b.*$", " ", clean, flags=re.I)
        clean = strip_company_noise(clean)
        if clean:
            names.append(clean)
    for match in LEGAL_SUFFIX_RE.finditer(footer_text):
        clean = strip_company_noise(match.group(1))
        if clean:
            names.append(clean)
    return names


def _about_heading_names(soup: BeautifulSoup) -> list[str]:
    names: list[str] = []
    for heading in soup.find_all(re.compile(r"^h[1-4]$", re.I)):
        text = strip_company_noise(heading.get_text(" ", strip=True))
        if not text:
            continue
        match = re.match(r"^about\s+(?!us\b|our\b|the\b)(?P<name>[A-Z0-9][A-Za-z0-9&.' -]{2,90})$", text, flags=re.I)
        if match:
            names.append(match.group("name"))
            continue
        match = re.match(r"^about\s+(?:us|our company)\s*[-:|]\s*(?P<name>[A-Z0-9][A-Za-z0-9&.' -]{2,90})$", text, flags=re.I)
        if match:
            names.append(match.group("name"))
    return names


def _structured_org_names(soup: BeautifulSoup) -> list[str]:
    names: list[str] = []
    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        raw = script.string or script.get_text(strip=True)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for node in _walk_jsonld(data):
            node_type = node.get("@type") or node.get("type") or ""
            if isinstance(node_type, list):
                node_types = {normalize_text(item) for item in node_type}
            else:
                node_types = {normalize_text(str(node_type))}
            if node_types & ORGANIZATION_TYPES and node.get("name"):
                names.append(str(node["name"]))
    return names


def _walk_jsonld(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_jsonld(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_jsonld(child)


def _split_title_candidates(title: str) -> list[str]:
    clean = re.sub(r"\s+", " ", title or "").strip()
    if not clean:
        return []
    candidates = []
    for separator in [" – ", " — "]:
        if separator in clean:
            candidates.extend(part.strip() for part in clean.split(separator) if part.strip())
    for separator in [" | ", " - ", " – ", " — ", ":", " / "]:
        if separator in clean:
            candidates.extend(part.strip() for part in clean.split(separator) if part.strip())
    if clean not in candidates:
        candidates.append(clean)
    return candidates


def _has_brand_signal(name: str) -> bool:
    lowered = normalize_text(name)
    return bool(
        re.search(r"\b(realty|properties|developments|developers|estates|homes|group|brokerage|llc|ltd|limited)\b", lowered)
    )


def normalized_company_name(name: Optional[str]) -> str:
    value = normalize_text(strip_company_noise(name or ""))
    value = re.sub(
        r"\b(llc|l\.l\.c|ltd|limited|pvt|private|llp|inc|corp|realty|properties|developments|developers|estates|homes|group|brokerage|real estate)\b",
        "",
        value,
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def company_name_similarity(left: Optional[str], right: Optional[str]) -> float:
    left_norm = normalized_company_name(left)
    right_norm = normalized_company_name(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    return SequenceMatcher(None, left_norm, right_norm).ratio()


def extract_emails_from_html(html: str) -> list[str]:
    soup = BeautifulSoup(html or "", "html.parser")
    text = soup.get_text(" ", strip=True)
    emails = extract_emails_from_text(text)
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if href.lower().startswith("mailto:"):
            emails.extend(extract_emails_from_text(href[7:].split("?")[0]))
    return sorted(set(emails))


def extract_emails_from_text(text: str) -> list[str]:
    blocked_suffixes = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")
    values = []
    for email in EMAIL_RE.findall(text or ""):
        value = email.strip(".,;:()[]{}<>").lower()
        prefix = value.split("@", 1)[0]
        if value.endswith(blocked_suffixes) or prefix in BLOCKED_EMAIL_PREFIXES:
            continue
        values.append(value)
    return sorted(set(values))


def choose_best_business_email(
    emails: Iterable[str],
    official_url: str,
    source_url: Optional[str] = None,
) -> EmailValidationResult:
    domain = normalize_domain(official_url)
    source = source_url or official_url
    values = sorted(set(email.lower() for email in emails if email))
    validated = [validate_business_email(email, domain, source) for email in values]
    validated = [item for item in validated if item.email and item.confidence >= 70]
    if not validated:
        return EmailValidationResult(None, 0, "not_found_publicly", None, "weak_contact")
    intent_priority = {"sales_contact": 3, "general_contact": 2, "media_pr_contact": 1, "weak_contact": 0}
    validated.sort(key=lambda item: (intent_priority.get(item.contact_intent, 0), item.confidence), reverse=True)
    return validated[0]


def classify_email_contact_intent(email: Optional[str]) -> str:
    if not email or "@" not in email:
        return "weak_contact"
    prefix = email.split("@", 1)[0].lower().strip()
    prefix = re.sub(r"[^a-z0-9_.+-]+", "", prefix)
    primary = prefix.split(".", 1)[0].split("-", 1)[0].split("_", 1)[0]
    if primary in SALES_EMAIL_PREFIXES:
        return "sales_contact"
    if primary in GENERAL_EMAIL_PREFIXES:
        return "general_contact"
    if primary in MEDIA_PR_EMAIL_PREFIXES:
        return "media_pr_contact"
    return "general_contact"


def validate_business_email(email: str, official_domain: str, source_url: str) -> EmailValidationResult:
    value = (email or "").strip().lower()
    if not EMAIL_RE.fullmatch(value):
        return EmailValidationResult(None, 0, "invalid_email", source_url, "weak_contact")
    prefix, domain = value.split("@", 1)
    if prefix in BLOCKED_EMAIL_PREFIXES:
        return EmailValidationResult(None, 0, "blocked_email_type", source_url, "weak_contact")
    same_domain = domain.replace("www.", "") == official_domain.replace("www.", "")
    intent = classify_email_contact_intent(value)
    generic = prefix in GENERIC_EMAIL_PREFIXES or intent in {"sales_contact", "general_contact", "media_pr_contact"}
    if same_domain and generic:
        confidence = 95 if intent == "sales_contact" else 90 if intent == "general_contact" else 76
        return EmailValidationResult(value, confidence, intent, source_url, intent)
    if same_domain:
        return EmailValidationResult(value, 82, intent, source_url, intent)
    return EmailValidationResult(None, 45, "rejected_unrelated_email_domain", source_url, "weak_contact")


def extract_best_phone(text: str, country: Optional[str], source_url: str) -> PhoneValidationResult:
    if not text:
        return PhoneValidationResult(None, 0, "not_found_publicly", None)
    region = country_to_region(country)
    if phonenumbers is not None:
        best: Optional[PhoneValidationResult] = None
        for match in phonenumbers.PhoneNumberMatcher(text, region):
            raw = match.raw_string
            if _bad_numeric_context(text, match.start, match.end, raw):
                continue
            number = match.number
            if not phonenumbers.is_possible_number(number):
                continue
            if not phonenumbers.is_valid_number(number):
                continue
            confidence = 88
            if region and phonenumbers.region_code_for_number(number) == region:
                confidence = 94
            formatted = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
            candidate = PhoneValidationResult(formatted, confidence, "found_public_business_phone", source_url)
            if best is None or candidate.confidence > best.confidence:
                best = candidate
        if best:
            return best

    for match in re.finditer(r"(?:\+\d{1,3}[\s().-]?)?\d[\d\s().-]{7,}\d", text):
        raw = match.group(0)
        if _bad_numeric_context(text, match.start(), match.end(), raw):
            continue
        digits = re.sub(r"\D+", "", raw)
        if 8 <= len(digits) <= 15 and len(set(digits)) > 2:
            return PhoneValidationResult(re.sub(r"\s+", " ", raw).strip(" .,-"), 70, "found_public_business_phone", source_url)
    return PhoneValidationResult(None, 0, "not_found_publicly", None)


def _bad_numeric_context(text: str, start: int, end: int, raw: str) -> bool:
    digits = re.sub(r"\D+", "", raw)
    if len(digits) < 8 or len(digits) > 15:
        return True
    if re.fullmatch(r"(19|20)\d{2}", digits):
        return True
    window = (text[max(0, start - 45): min(len(text), end + 45)] or "").lower()
    bad_terms = [
        "sq ft",
        "sqft",
        "sq. ft",
        "sq m",
        "sqm",
        "square feet",
        "square meter",
        "aed",
        "inr",
        "usd",
        "price",
        "crore",
        "million",
        "bedroom",
        "bathroom",
        "views",
        "posted",
        "published",
        "updated",
        "copyright",
    ]
    if any(term in window for term in bad_terms):
        return True
    if re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", window):
        return True
    if re.search(r"\b(19|20)\d{2}\b", raw) and len(digits) <= 8:
        return True
    if re.search(r"\d+\.\d+", raw):
        return True
    return False


def extract_decision_maker(html: str, source_url: str) -> DecisionMakerValidationResult:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer"]):
        tag.decompose()
    page_text = soup.get_text(" ", strip=True)
    if not _has_decision_maker_context(source_url, page_text):
        return DecisionMakerValidationResult(None, None, 0, None)

    blocks = [
        re.sub(r"\s+", " ", element.get_text(" ", strip=True))
        for element in soup.find_all(["p", "li", "h1", "h2", "h3", "h4", "div", "section", "article"])
    ]
    for block in blocks:
        if not any(term.lower() in block.lower() for term in TITLE_TERMS):
            continue
        parsed = _extract_name_title_from_block(block)
        if parsed.name and parsed.confidence >= 70:
            return DecisionMakerValidationResult(parsed.name, parsed.title, parsed.confidence, source_url)
    return DecisionMakerValidationResult(None, None, 0, None)


def _has_decision_maker_context(url: str, text: str) -> bool:
    lowered_url = url.lower()
    if any(part in lowered_url for part in ["/blog", "/news", "/article", "/press"]):
        return False
    lowered_text = normalize_text(text[:2000])
    context_terms = ["about", "team", "leadership", "management", "founder", "chairman", "board", "directors", "partners"]
    return any(term in lowered_url for term in context_terms) or any(term in lowered_text for term in context_terms)


def _extract_name_title_from_block(block: str) -> DecisionMakerValidationResult:
    patterns = [
        re.compile(NAME_RE + r".{0,80}\b" + TITLE_RE + r"\b", re.I),
        re.compile(r"\b" + TITLE_RE + r"\b.{0,80}" + NAME_RE, re.I),
    ]
    for pattern in patterns:
        for match in pattern.finditer(block):
            groups = [item for item in match.groups() if item]
            if len(groups) < 2:
                continue
            first, second = groups[0], groups[-1]
            if _looks_like_title(first):
                title, name = first, second
            else:
                name, title = first, second
            sanitized = sanitize_decision_maker_name_title(name, title, context=block)
            if not sanitized:
                continue
            clean_name, clean_title = sanitized
            confidence = 75
            if clean_title.lower() in {"founder", "co-founder", "ceo", "chief executive officer", "managing director", "chairman"}:
                confidence += 15
            if re.search(r"\b(team|leadership|management|founder|director)\b", block, flags=re.I):
                confidence += 5
            return DecisionMakerValidationResult(clean_name, clean_title, min(95, confidence), None)
    return DecisionMakerValidationResult(None, None, 0, None)


def clean_person_name(name: str) -> str:
    sanitized = sanitize_decision_maker_name_title(name, "Director", context=name)
    if sanitized:
        return sanitized[0]
    clean = re.sub(r"\s+", " ", name or "").strip(" -|:,.")
    for title in TITLE_TERMS:
        clean = re.sub(rf"\b{re.escape(title)}\b.*$", "", clean, flags=re.I).strip(" -|:,.")
    return clean


def valid_person_name(name: Optional[str]) -> bool:
    if not name:
        return False
    clean = clean_person_name(name)
    return is_valid_decision_maker_name(clean)


def _looks_like_title(value: str) -> bool:
    return normalize_text(value) in {normalize_text(term) for term in TITLE_TERMS}


def normalize_title(title: str) -> str:
    lowered = normalize_text(title)
    for term in TITLE_TERMS:
        if lowered == normalize_text(term):
            return "CEO" if lowered == "ceo" else term
    return title.strip()


def has_valid_contact_path(lead: dict) -> bool:
    selection = select_best_contact_path(
        contact_path=lead.get("contact_path"),
        public_email=lead.get("public_email"),
        email_source_url=lead.get("email_source_url"),
        public_phone=lead.get("public_phone"),
        phone_source_url=lead.get("phone_source_url"),
        whatsapp_url=lead.get("whatsapp_url") or lead.get("whatsapp_link"),
        whatsapp_source_url=lead.get("whatsapp_source_url"),
        contact_form_url=lead.get("contact_form_url") or lead.get("contact_page_url"),
        inquiry_form_url=lead.get("inquiry_form_url"),
        crm_form_url=lead.get("crm_form_url"),
        company_linkedin_url=lead.get("company_linkedin_url"),
        email_confidence_score=int(lead.get("email_confidence_score") or 0),
        phone_confidence_score=int(lead.get("phone_confidence_score") or 0),
    )
    return selection.best_contact_path_quality in {"strong", "medium"}


def is_valid_company_for_export(lead: dict) -> bool:
    target_terms = [lead.get("city"), lead.get("country"), lead.get("area")]
    name = lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name")
    website = lead.get("official_website") or lead.get("website")
    display_name = clean_company_name(name, website)
    confidence = int(lead.get("company_name_confidence_score") or 0)
    return not is_generic_company_name(display_name, target_terms) and confidence >= 60


def assess_contact_path(
    contact_path: Optional[str] = None,
    public_email: Optional[str] = None,
    public_phone: Optional[str] = None,
    whatsapp_url: Optional[str] = None,
    contact_form_url: Optional[str] = None,
    contact_page_url: Optional[str] = None,
    company_linkedin_url: Optional[str] = None,
    email_confidence_score: int = 0,
    phone_confidence_score: int = 0,
) -> ContactPathAssessment:
    path = contact_path or public_email or public_phone or whatsapp_url or contact_form_url or contact_page_url or company_linkedin_url or ""
    lowered = path.lower()
    if _is_email_path(path):
        return ContactPathAssessment("email", "strong", "Validated public business email.")
    if _is_phone_path(path) and (phone_confidence_score >= 70 or str(path).lower().startswith("tel:")):
        return ContactPathAssessment("phone", "strong", "Validated public business phone.")
    if _is_whatsapp_path(path):
        return ContactPathAssessment("whatsapp", "strong", "Public WhatsApp path.")
    if not path:
        return ContactPathAssessment("none", "weak", "No contact path found.")
    if any(term in lowered for term in ["newsletter", "subscribe", "blog", "search", "?s=", "/search"]):
        return ContactPathAssessment("weak_generic_url", "weak", "Newsletter/search/generic page is not a useful sales contact path.")
    if "linkedin.com/company" in lowered or "facebook.com" in lowered or "instagram.com" in lowered:
        return ContactPathAssessment("social_page", "medium", "Company social page is a usable research/contact path but should be reviewed.")
    if any(term in lowered for term in ["crm.", "/crm", "salesforce", "hubspot", "zoho"]):
        return ContactPathAssessment("crm_form", "medium", "CRM lead form or routed sales form.")
    if any(term in lowered for term in ["register-interest", "register_interest", "enquire", "enquiry", "inquiry", "request-callback", "book-a-visit"]):
        return ContactPathAssessment("inquiry_form", "strong", "Official inquiry/register-interest path.")
    if any(term in lowered for term in ["contact", "contact-us", "contact_us"]):
        return ContactPathAssessment("contact_form", "strong", "Official contact form or contact page.")
    if any(term in lowered for term in ["sales", "office", "project"]):
        return ContactPathAssessment("crm_form", "medium", "Sales/project enquiry page.")
    parsed = urlparse(path if path.startswith(("http://", "https://")) else "")
    if parsed and parsed.path.strip("/") in {"", "home", "index"}:
        return ContactPathAssessment("weak_generic_url", "weak", "Homepage-only path is too weak.")
    return ContactPathAssessment("weak_generic_url", "weak", "Generic URL is not a clear contact path.")


def normalize_whatsapp_url(value: Optional[str]) -> str:
    """Return one clean WhatsApp URL with no appended URLs or free-text payload."""

    text = str(value or "").strip()
    if not text:
        return ""
    match = WHATSAPP_URL_RE.search(text)
    candidate = match.group(0) if match else text.split()[0]
    candidate = candidate.strip(" \t\r\n\"'<>),;")
    if candidate.startswith("//"):
        candidate = f"https:{candidate}"
    if not candidate.startswith(("http://", "https://")) and (
        "wa.me" in candidate.lower() or "api.whatsapp.com" in candidate.lower()
    ):
        candidate = f"https://{candidate.lstrip('/')}"
    parsed = urlparse(candidate)
    if parsed.scheme.lower() == "whatsapp":
        query = parse_qs(parsed.query)
        phone_digits = re.sub(r"\D+", "", "".join(query.get("phone", [""])))
        if not phone_digits and parsed.netloc.lower() == "send":
            phone_digits = re.sub(r"\D+", "", "".join(query.get("phone", [""])))
        return f"https://wa.me/{phone_digits}" if phone_digits else ""
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "wa.me":
        phone_digits = re.sub(r"\D+", "", parsed.path.strip("/").split("/", 1)[0])
        return f"https://wa.me/{phone_digits}" if phone_digits else "https://wa.me/"
    if host == "api.whatsapp.com":
        query = parse_qs(parsed.query)
        phone_digits = re.sub(r"\D+", "", "".join(query.get("phone", [""])))
        path = parsed.path or "/send"
        return f"https://api.whatsapp.com{path}?phone={phone_digits}" if phone_digits else f"https://api.whatsapp.com{path}"
    return candidate


def select_best_contact_path(
    *,
    contact_path: Optional[str] = None,
    public_email: Optional[str] = None,
    email_source_url: Optional[str] = None,
    public_phone: Optional[str] = None,
    phone_source_url: Optional[str] = None,
    whatsapp_url: Optional[str] = None,
    whatsapp_source_url: Optional[str] = None,
    contact_form_url: Optional[str] = None,
    inquiry_form_url: Optional[str] = None,
    crm_form_url: Optional[str] = None,
    company_linkedin_url: Optional[str] = None,
    facebook_url: Optional[str] = None,
    instagram_url: Optional[str] = None,
    email_confidence_score: int = 0,
    phone_confidence_score: int = 0,
    email_contact_intent: Optional[str] = None,
) -> ContactPathSelection:
    candidates: list[ContactPathSelection] = []

    def add(path: Optional[str], kind: str, quality: str, source_url: Optional[str], reason: str) -> None:
        if path:
            candidates.append(ContactPathSelection(str(path), kind, quality, source_url or str(path), reason))

    if public_email and email_confidence_score >= 70:
        intent = email_contact_intent or classify_email_contact_intent(public_email)
        quality = "medium" if intent == "media_pr_contact" else "strong"
        add(public_email, "email", quality, email_source_url, f"Validated public business email ({intent}).")
    clean_whatsapp = normalize_whatsapp_url(whatsapp_url)
    if clean_whatsapp:
        add(clean_whatsapp, "whatsapp", "strong", whatsapp_source_url or clean_whatsapp, "Public WhatsApp URL.")
    if public_phone and phone_confidence_score >= 70:
        add(public_phone, "phone", "strong", phone_source_url, "Validated public business phone.")
    if contact_form_url:
        assessment = assess_contact_path(contact_path=contact_form_url)
        quality = "strong" if assessment.contact_path_type == "contact_form" else assessment.contact_path_quality
        add(contact_form_url, assessment.contact_path_type, quality, contact_form_url, assessment.reason)
    if inquiry_form_url:
        assessment = assess_contact_path(contact_path=inquiry_form_url)
        quality = "strong" if assessment.contact_path_type == "inquiry_form" else assessment.contact_path_quality
        add(inquiry_form_url, assessment.contact_path_type, quality, inquiry_form_url, assessment.reason)
    if crm_form_url:
        assessment = assess_contact_path(contact_path=crm_form_url)
        quality = "medium" if assessment.contact_path_type == "crm_form" else assessment.contact_path_quality
        add(crm_form_url, assessment.contact_path_type, quality, crm_form_url, assessment.reason)
    for social_url in [company_linkedin_url, facebook_url, instagram_url]:
        if social_url:
            assessment = assess_contact_path(contact_path=social_url)
            add(social_url, assessment.contact_path_type, assessment.contact_path_quality, social_url, assessment.reason)
            break
    if contact_path:
        assessment = assess_contact_path(
            contact_path=contact_path,
            public_email=public_email,
            public_phone=public_phone,
            whatsapp_url=whatsapp_url,
            contact_form_url=contact_form_url,
            email_confidence_score=email_confidence_score,
            phone_confidence_score=phone_confidence_score,
        )
        add(contact_path, assessment.contact_path_type, assessment.contact_path_quality, contact_path, assessment.reason)

    def priority(item: ContactPathSelection) -> int:
        if item.best_contact_path_type == "email" and classify_email_contact_intent(item.best_contact_path) == "media_pr_contact":
            return 6
        return {
            "email": 1,
            "whatsapp": 2,
            "phone": 3,
            "contact_form": 4,
            "inquiry_form": 5,
            "crm_form": 7,
            "social_page": 8,
            "weak_generic_url": 9,
            "none": 10,
        }.get(item.best_contact_path_type, 99)
    if not candidates:
        return ContactPathSelection(None, "none", "weak", None, "No contact path found.")
    candidates.sort(key=priority)
    return candidates[0]


def _is_email_path(path: Optional[str]) -> bool:
    value = str(path or "").strip()
    if value.lower().startswith("mailto:"):
        value = value[7:].split("?", 1)[0]
    return bool(EMAIL_RE.fullmatch(value))


def _is_phone_path(path: Optional[str]) -> bool:
    value = str(path or "").strip()
    if value.lower().startswith("tel:"):
        value = value[4:]
    digits = re.sub(r"\D+", "", value)
    return bool(8 <= len(digits) <= 15 and len(set(digits)) > 2 and not value.lower().startswith(("http://", "https://")))


def _is_whatsapp_path(path: Optional[str]) -> bool:
    lowered = str(path or "").lower()
    return "wa.me/" in lowered or "api.whatsapp.com" in lowered or "whatsapp" in lowered


def same_company_by_identity(left: dict, right: dict) -> bool:
    left_domain = normalize_domain(left.get("official_website") or left.get("website"))
    right_domain = normalize_domain(right.get("official_website") or right.get("website"))
    if left_domain and right_domain and left_domain == right_domain:
        return True
    left_email = normalize_text(left.get("public_email"))
    right_email = normalize_text(right.get("public_email"))
    if left_email and right_email and left_email == right_email:
        return True
    left_phone = re.sub(r"\D+", "", str(left.get("public_phone") or ""))
    right_phone = re.sub(r"\D+", "", str(right.get("public_phone") or ""))
    if left_phone and right_phone and left_phone == right_phone:
        return True
    return company_name_similarity(left.get("business_name"), right.get("business_name")) >= 0.9
