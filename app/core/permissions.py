from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

from app.core.config import DATA_DIR, RATE_LIMIT_SECONDS
from app.models.source import SourceConnector, model_to_dict


CONNECTOR_CONFIG_PATH = DATA_DIR / "connectors.json"

BUSINESS_FIELDS = [
    "business_name",
    "category",
    "website",
    "location",
    "city",
    "area",
    "contact_page_url",
    "public_phone",
    "public_email",
    "whatsapp_link",
    "social_links",
    "source_url",
    "date_collected",
]


DEFAULT_CONNECTORS: Dict[str, SourceConnector] = {
    "manual_csv": SourceConnector(
        name="manual_csv",
        display_name="Manual CSV Upload",
        source_type="manual_csv",
        allowed_method="User-provided CSV import only.",
        rate_limit_seconds=0,
        data_fields=BUSINESS_FIELDS,
        compliance_notes=(
            "Uses data you manually upload. The system still validates fields, "
            "deduplicates leads, and avoids private/personal profile data."
        ),
        enabled=True,
        supports_external_requests=False,
    ),
    "manual_website_list": SourceConnector(
        name="manual_website_list",
        display_name="Manual Website / Business List",
        source_type="manual_text",
        allowed_method="User-pasted business names and public website URLs.",
        rate_limit_seconds=RATE_LIMIT_SECONDS,
        data_fields=BUSINESS_FIELDS,
        compliance_notes=(
            "Uses manual input. Website visits happen only after confirmation "
            "and only for public pages that are not login/captcha/paywall protected."
        ),
        enabled=True,
        supports_external_requests=True,
    ),
    "public_website": SourceConnector(
        name="public_website",
        display_name="Public Website Audit",
        source_type="public_website",
        allowed_method="Single-page public website visit with robots.txt check.",
        rate_limit_seconds=RATE_LIMIT_SECONDS,
        data_fields=[
            "website_load_status",
            "contact_form_presence",
            "public_contact_links",
            "lead_capture_signals",
            "public_cta_signals",
        ],
        compliance_notes=(
            "Visits public business pages only. Does not bypass login walls, "
            "captchas, paywalls, anti-bot systems, or hidden/private data."
        ),
        enabled=True,
        supports_external_requests=True,
    ),
    "decision_maker_research": SourceConnector(
        name="decision_maker_research",
        display_name="Decision Maker Research",
        source_type="public_website",
        allowed_method=(
            "Visits public official company pages such as About, Team, Leadership, Management, "
            "and Contact pages. It does not scrape personal LinkedIn profiles or private contact data."
        ),
        rate_limit_seconds=3,
        data_fields=[
            "decision_maker_name",
            "decision_maker_title",
            "decision_maker_source_url",
            "public_business_email",
            "public_business_phone",
        ],
        compliance_notes=(
            "Collects only business-relevant public information from official company pages. "
            "Personal emails/phones are stored only when explicitly published on official company pages. "
            "LinkedIn personal profile scraping is blocked."
        ),
        enabled=True,
        supports_external_requests=True,
    ),
    "social_enrichment": SourceConnector(
        name="social_enrichment",
        display_name="Social Profile Enrichment",
        source_type="public_website",
        allowed_method=(
            "Uses official company pages and public search result URLs/snippets to identify company social pages "
            "and public professional decision-maker profile links. It does not log in, use cookies, scrape profile "
            "content, or send messages."
        ),
        rate_limit_seconds=3,
        data_fields=[
            "company_linkedin_url",
            "company_instagram_url",
            "company_facebook_url",
            "company_x_url",
            "company_youtube_url",
            "decision_maker_linkedin_url",
            "decision_maker_instagram_url",
            "public_leadership_page_url",
            "confidence_scores",
        ],
        compliance_notes=(
            "Stores only public business/professional URLs with confidence notes. Personal profile content is not "
            "scraped, login-only pages are not opened, and uncertain personal profiles require manual review."
        ),
        enabled=True,
        supports_external_requests=True,
    ),
    "smart_web_research": SourceConnector(
        name="smart_web_research",
        display_name="Global Lead Hunter",
        source_type="public_website",
        allowed_method=(
            "Runs public search queries, verifies official real-estate business websites, discovers public "
            "business contact paths, validates sources, audits lead-capture gaps, and rejects weak/random results."
        ),
        rate_limit_seconds=3,
        data_fields=[
            "search_query",
            "result_title",
            "result_url",
            "snippet",
            "official_website_candidate",
            "official_website_confidence_score",
            "business_name",
            "category",
            "target_type",
            "city",
            "state_region",
            "country_or_market",
            "public_business_email",
            "public_business_phone",
            "whatsapp_url",
            "contact_form_url",
            "company_social_pages",
            "validation_sources",
            "source_url",
        ],
        compliance_notes=(
            "Uses official search APIs when configured, otherwise a low-volume DuckDuckGo public HTML fallback. "
            "It uses Playwright Chromium or HTTP requests only for normal public browsing, blocks personal LinkedIn "
            "profiles and login/captcha/paywall pages, does not guess emails, and stores only public business contact data."
        ),
        enabled=True,
        supports_external_requests=True,
    ),
    "public_directory": SourceConnector(
        name="public_directory",
        display_name="Public Directory URL",
        source_type="public_directory",
        allowed_method=(
            "Disabled by default. Add a compliant API/export or manually pasted "
            "results before enabling."
        ),
        rate_limit_seconds=10,
        data_fields=BUSINESS_FIELDS,
        compliance_notes=(
            "Directory access varies by site. Respect robots.txt, terms, API "
            "availability, and rate limits. Never crawl aggressively."
        ),
        enabled=False,
        supports_external_requests=True,
        reason_disabled="Requires site-specific legal and robots.txt review.",
    ),
    "google_maps_placeholder": SourceConnector(
        name="google_maps_placeholder",
        display_name="Google Maps Placeholder",
        source_type="disabled_placeholder",
        allowed_method="Use official APIs or manual exports only.",
        rate_limit_seconds=0,
        data_fields=BUSINESS_FIELDS,
        compliance_notes=(
            "Disabled. Do not scrape Google Maps pages. Use approved APIs or "
            "manual, compliant exports."
        ),
        enabled=False,
        supports_external_requests=False,
        reason_disabled="Avoids platform scraping and terms violations.",
    ),
    "meta_ad_library_helper": SourceConnector(
        name="meta_ad_library_helper",
        display_name="Meta Ad Library Research Helper",
        source_type="research_helper",
        allowed_method=(
            "Human-in-the-loop workflow using public Meta Ad Library pages; "
            "no automated login, scraping, or ad interaction."
        ),
        rate_limit_seconds=0,
        data_fields=["business_name", "ad_library_url", "observed_ad_activity", "notes"],
        compliance_notes=(
            "Use as a manual research checklist. The system stores your notes "
            "and source URLs; it does not automate platform scraping."
        ),
        enabled=False,
        supports_external_requests=False,
        reason_disabled="Manual helper template; enable only if you use public URLs manually.",
    ),
    "rera_public_data_placeholder": SourceConnector(
        name="rera_public_data_placeholder",
        display_name="RERA Public Data Placeholder",
        source_type="disabled_placeholder",
        allowed_method="Use official public downloads/APIs where legally accessible.",
        rate_limit_seconds=10,
        data_fields=BUSINESS_FIELDS,
        compliance_notes=(
            "RERA portals differ by state and terms. Keep this disabled until "
            "a compliant portal-specific connector is reviewed."
        ),
        enabled=False,
        supports_external_requests=False,
        reason_disabled="Requires portal-specific compliance review.",
    ),
    "linkedin_sales_navigator_placeholder": SourceConnector(
        name="linkedin_sales_navigator_placeholder",
        display_name="LinkedIn Sales Navigator Placeholder",
        source_type="disabled_placeholder",
        allowed_method="Manual notes or official export/API only, if permitted.",
        rate_limit_seconds=0,
        data_fields=["company_name", "company_url", "notes"],
        compliance_notes="Disabled. Never scrape personal LinkedIn profiles or login-only pages.",
        enabled=False,
        supports_external_requests=False,
        reason_disabled="Login-gated platform; scraping is blocked.",
    ),
    "apollo_hunter_lusha_placeholder": SourceConnector(
        name="apollo_hunter_lusha_placeholder",
        display_name="Apollo / Hunter / Lusha Placeholder",
        source_type="disabled_placeholder",
        allowed_method="Approved API connector only with your own keys and terms review.",
        rate_limit_seconds=0,
        data_fields=["business_name", "company_website", "public_business_contact"],
        compliance_notes=(
            "Disabled. Only use approved enrichment APIs. Do not store private "
            "personal data or bypass platform restrictions."
        ),
        enabled=False,
        supports_external_requests=False,
        reason_disabled="Requires API keys and a compliance review.",
    ),
}


def load_connectors() -> Dict[str, SourceConnector]:
    if not CONNECTOR_CONFIG_PATH.exists():
        save_connectors(DEFAULT_CONNECTORS)
        return DEFAULT_CONNECTORS.copy()

    with CONNECTOR_CONFIG_PATH.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)

    connectors: Dict[str, SourceConnector] = {}
    for name, config in raw.items():
        connectors[name] = SourceConnector(**config)

    for name, default in DEFAULT_CONNECTORS.items():
        connectors.setdefault(name, default)
    return connectors


def save_connectors(connectors: Dict[str, SourceConnector]) -> None:
    CONNECTOR_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw = {name: model_to_dict(connector) for name, connector in connectors.items()}
    with CONNECTOR_CONFIG_PATH.open("w", encoding="utf-8") as handle:
        json.dump(raw, handle, indent=2, ensure_ascii=False)
