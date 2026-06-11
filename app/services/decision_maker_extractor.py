from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Iterable, List

from bs4 import BeautifulSoup


TITLE_KEYWORDS = [
    "Chairman",
    "Chief Executive Officer",
    "CEO",
    "Chief",
    "Managing Director",
    "MD",
    "Founder",
    "Co-Founder",
    "President",
    "Head of Sales",
    "Sales Director",
    "Marketing Director",
    "CMO",
    "COO",
    "CFO",
    "Head",
    "Director of Sales",
    "Director of Marketing",
    "Development Director",
    "Sales Manager",
    "Marketing Manager",
    "General Manager",
    "Manager",
]

TITLE_RE = r"(?:" + "|".join(re.escape(title) for title in sorted(TITLE_KEYWORDS, key=len, reverse=True)) + r")"
NAME_RE = r"(?-i:[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){1,3})"
QUOTE_VERBS_RE = r"(?:said|announced|commented|stated|added|noted|explained|shared|remarked)"
PLACE_NAME_TOKENS = {
    # Location words that pair into fake person names ("Indian Creek",
    # "Palm Beach"); real people are practically never surnamed these.
    "creek",
    "beach",
    "island",
    "islands",
    "avenue",
    "boulevard",
    "street",
    "road",
    "harbor",
    "harbour",
    "heights",
    "county",
    "lake",
    "river",
    "gardens",
    "towers",
    "plaza",
    "square",
    "downtown",
    "marina",
    "lagoon",
    "peninsula",
    "district",
}

GENERIC_NAME_TOKENS = {
    "admin",
    "business",
    "card",
    "careers",
    "client",
    "company",
    "contact",
    "customer",
    "development",
    "developer",
    "engineering",
    "estate",
    "finance",
    "human",
    "jobs",
    "leadership",
    "listing",
    "listings",
    "know",
    "management",
    "marketing",
    "menu",
    "more",
    "message",
    "office",
    "our",
    "partner",
    "people",
    "profile",
    "property",
    "properties",
    "resource",
    "resources",
    "sales",
    "service",
    "services",
    "support",
    "strategy",
    "team",
    "tech",
    "the",
}
NAV_BUTTON_PHRASES = {
    "know more",
    "read more",
    "learn more",
    "contact",
    "home",
    "about",
    "menu",
    "engineering",
    "services",
    "click here",
    "view all",
    "business card",
    "contact us",
    "our team",
    "meet the",
    "meet the team",
    "get in touch",
    "find us",
    "find an office",
    "head office",
    "leadership team",
    "our people",
    "team members",
    "view profile",
    "see profile",
}
VERB_NAME_TOKENS = {
    "apply",
    "browse",
    "call",
    "click",
    "contact",
    "discover",
    "download",
    "explore",
    "know",
    "learn",
    "read",
    "request",
    "search",
    "submit",
    "view",
}
INDUSTRY_NAME_TOKENS = {
    "agency",
    "brokerage",
    "construction",
    "consultancy",
    "developer",
    "development",
    "engineering",
    "estate",
    "group",
    "leadership",
    "listing",
    "listings",
    "management",
    "marketing",
    "office",
    "people",
    "profile",
    "property",
    "properties",
    "realty",
    "services",
    "strategy",
    "team",
}
HONORIFIC_RE = re.compile(r"^(?:mr|mrs|ms|miss|dr|eng|engineer)\.?\s+", re.I)
TITLE_NAME_FRAGMENTS = sorted(
    {
        *TITLE_KEYWORDS,
        "Director",
        "Manager",
        "Founder",
        "Head",
        "Chief",
    },
    key=len,
    reverse=True,
)


@dataclass
class DecisionMakerCandidate:
    name: str
    title: str
    source_url: str
    evidence_snippet: str
    confidence: str
    discovered_at: str
    mention_count: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _clean_html_text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "").lower()
        if "linkedin.com/in/" in href:
            anchor.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def _snippet(text: str, start: int, end: int, radius: int = 110) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return text[left:right].strip()


def _normalize_title(title: str, context: str = "") -> str:
    clean = re.sub(r"\s+", " ", str(title or "")).strip(" ,.-")
    lowered = clean.lower()
    if lowered == "ceo":
        return "CEO"
    if lowered == "md":
        return "MD"
    if lowered == "chief":
        context_lower = str(context or "").lower()
        if "ceo" in context_lower or "chief executive officer" in context_lower:
            return "Chief Executive Officer"
        return "Chief"
    if lowered == "head":
        return "Head"
    if lowered == "manager":
        return "Manager"
    for keyword in TITLE_KEYWORDS:
        if lowered == keyword.lower():
            return keyword
    return clean


def is_valid_decision_maker_name(name: str) -> bool:
    clean = re.sub(r"\s+", " ", str(name or "")).strip()
    lowered = clean.lower()
    blocked = {
        "real estate",
        "press release",
        "media room",
        "contact us",
        "about us",
        "privacy policy",
        "terms conditions",
    }
    if lowered in blocked:
        return False
    if any(phrase in lowered for phrase in NAV_BUTTON_PHRASES):
        return False
    if any(word in lowered for word in ["company", "properties", "developer", "development", "brokerage"]):
        return False
    if any(re.search(rf"\b{re.escape(fragment.lower())}\b", lowered) for fragment in TITLE_NAME_FRAGMENTS):
        return False
    raw_tokens = [token.strip(".,'-") for token in clean.split()]
    tokens = [token.lower() for token in raw_tokens]
    if len(tokens) < 2 or len(tokens) > 3:
        return False
    if any(token in GENERIC_NAME_TOKENS or token in VERB_NAME_TOKENS or token in INDUSTRY_NAME_TOKENS for token in tokens):
        return False
    if tokens[-1] in PLACE_NAME_TOKENS:
        return False
    if any(token.isupper() and 2 <= len(token) <= 4 for token in raw_tokens):
        return False
    if len(set(tokens)) < len(tokens):
        return False
    if any(title.lower() == lowered for title in TITLE_KEYWORDS):
        return False
    return bool(re.fullmatch(r"(?-i:[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){1,2})", clean))


def sanitize_decision_maker_name_title(name: str, title: str = "", context: str = "") -> tuple[str, str] | None:
    raw_name = re.sub(r"\s+", " ", str(name or "")).strip(" ,.-")
    raw_title = re.sub(r"\s+", " ", str(title or "")).strip(" ,.-")
    if not raw_name:
        return None
    lowered_name = raw_name.lower()
    if any(phrase in lowered_name for phrase in NAV_BUTTON_PHRASES):
        return None
    clean_name = HONORIFIC_RE.sub("", raw_name).strip(" ,.-")
    fragments_in_name: list[str] = []
    for fragment in TITLE_NAME_FRAGMENTS:
        pattern = re.compile(rf"\b{re.escape(fragment)}\b", re.I)
        if pattern.search(clean_name):
            fragments_in_name.append(fragment)
            clean_name = pattern.sub(" ", clean_name)
    clean_name = re.sub(r"\b(?:and|&)\b", " ", clean_name, flags=re.I)
    clean_name = re.sub(r"\s+", " ", clean_name).strip(" ,.-")
    selected_title = raw_title or (fragments_in_name[0] if fragments_in_name else "")
    clean_title = _normalize_title(selected_title, context=context)
    if not clean_title:
        return None
    if not is_valid_decision_maker_name(clean_name):
        return None
    return clean_name, clean_title


def _valid_name(name: str) -> bool:
    return is_valid_decision_maker_name(name)


def _confidence_for(pattern_name: str, mention_count: int) -> str:
    if mention_count >= 2 or pattern_name in {"quote_attribution", "possessive_title", "statement_from"}:
        return "high"
    if pattern_name in {"byline", "comma_title", "title_name"}:
        return "medium"
    return "low"


def _candidate_key(name: str, title: str) -> str:
    return f"{name.lower()}|{title.lower()}"


def extract_decision_maker_candidates(html: str, source_url: str) -> List[DecisionMakerCandidate]:
    """Extract public executive names from press/news text.

    This parser reads already-loaded public page HTML only. It does not follow
    personal profile links or collect private contact data.
    """

    text = _clean_html_text(html)
    if not text:
        return []
    patterns: list[tuple[str, re.Pattern[str]]] = [
        (
            "quote_attribution",
            re.compile(
                rf"(?P<name>{NAME_RE}),\s*(?P<title>{TITLE_RE})(?:\s+of\s+[A-Z][A-Za-z0-9&.,' -]+?)?,?\s+{QUOTE_VERBS_RE}\b",
                re.I,
            ),
        ),
        (
            "possessive_title",
            re.compile(
                rf"[A-Z][A-Za-z0-9&.,' -]+?'s\s+(?P<title>{TITLE_RE})\s+(?P<name>{NAME_RE})\s+(?:{QUOTE_VERBS_RE}|announced|unveiled)\b",
                re.I,
            ),
        ),
        (
            "statement_from",
            re.compile(rf"\bStatement from\s+(?P<name>{NAME_RE}),\s*(?P<title>{TITLE_RE})\b", re.I),
        ),
        (
            "byline",
            re.compile(rf"\bBy\s+(?P<name>{NAME_RE}),\s*(?P<title>{TITLE_RE})\b", re.I),
        ),
        (
            "comma_title",
            re.compile(rf"(?P<name>{NAME_RE}),\s*(?P<title>{TITLE_RE})(?:\s+of\s+[A-Z][A-Za-z0-9&.,' -]+)?", re.I),
        ),
        (
            "title_name",
            re.compile(rf"\b(?P<title>{TITLE_RE})\s+(?P<name>{NAME_RE})\b", re.I),
        ),
    ]

    found: dict[str, DecisionMakerCandidate] = {}
    pattern_rank = {
        "quote_attribution": 5,
        "possessive_title": 5,
        "statement_from": 5,
        "byline": 3,
        "comma_title": 3,
        "title_name": 2,
    }
    found_rank: dict[str, int] = {}
    for pattern_name, pattern in patterns:
        for match in pattern.finditer(text):
            raw_name = re.sub(r"\s+", " ", match.group("name")).strip(" ,.-")
            raw_title = match.group("title")
            evidence = _snippet(text, match.start(), match.end())
            sanitized = sanitize_decision_maker_name_title(raw_name, raw_title, context=evidence)
            if not sanitized:
                continue
            name, title = sanitized
            key = _candidate_key(name, title)
            if key in found:
                found[key].mention_count += 1
                found[key].confidence = _confidence_for(pattern_name, found[key].mention_count)
                if pattern_rank[pattern_name] > found_rank[key]:
                    found[key].evidence_snippet = evidence
                    found_rank[key] = pattern_rank[pattern_name]
                continue
            found[key] = DecisionMakerCandidate(
                name=name,
                title=title,
                source_url=source_url,
                evidence_snippet=evidence,
                confidence=_confidence_for(pattern_name, 1),
                discovered_at=_utc_now(),
                mention_count=1,
            )
            found_rank[key] = pattern_rank[pattern_name]

    ordered = sorted(
        found.values(),
        key=lambda candidate: (
            {"high": 3, "medium": 2, "low": 1}.get(candidate.confidence, 0),
            candidate.mention_count,
            len(candidate.title),
        ),
        reverse=True,
    )
    return ordered


def candidate_dicts(candidates: Iterable[DecisionMakerCandidate]) -> list[dict]:
    return [candidate.to_dict() for candidate in candidates]
