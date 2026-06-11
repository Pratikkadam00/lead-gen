from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.core.config import (
    BING_SEARCH_API_KEY,
    ENABLE_PUBLIC_SEARCH_FALLBACK,
    REQUEST_TIMEOUT_SECONDS,
    USER_AGENT,
)
from app.core.database import get_connection
from app.models.source import SourceCandidate
from app.services.brave_search_service import (
    BraveConfigurationError,
    BraveLimitReached,
    BraveRateLimited,
    BraveSearchService,
)
from app.services.google_cse_search_service import (
    GoogleCSEConfigurationError,
    GoogleCSELimitReached,
    GoogleCSERateLimited,
    GoogleCSESearchService,
)
from app.services.lead_validation_service import clean_company_name, is_generic_company_name


EXCLUDED_DOMAINS = {
    "google.com",
    "maps.google.com",
    "bing.com",
    "duckduckgo.com",
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "x.com",
    "twitter.com",
    "magicbricks.com",
    "99acres.com",
    "housing.com",
    "squareyards.com",
    "nobroker.in",
    "makaan.com",
    "commonfloor.com",
    "proptiger.com",
    "justdial.com",
    "sulekha.com",
    "indiamart.com",
    "wikipedia.org",
    "bayut.com",
    "propertyfinder.ae",
    "dubizzle.com",
    "houza.com",
    "fazwaz.com",
    "rightmove.co.uk",
    "zoopla.co.uk",
    "zillow.com",
    "realtor.com",
    "trulia.com",
    "redfin.com",
    "loopnet.com",
}

PORTAL_SEED_DOMAINS = {
    "propertyfinder.ae": "Property Finder",
    "bayut.com": "Bayut",
    "99acres.com": "99acres",
    "housing.com": "Housing",
    "magicbricks.com": "MagicBricks",
    "justdial.com": "Justdial",
    "sulekha.com": "Sulekha",
}

PORTAL_SEED_MARKETS = {
    "united arab emirates": ["propertyfinder.ae", "bayut.com"],
    "uae": ["propertyfinder.ae", "bayut.com"],
    "dubai": ["propertyfinder.ae", "bayut.com"],
    "india": ["99acres.com", "housing.com", "magicbricks.com", "justdial.com", "sulekha.com"],
}

VISIBLE_URL_RE = re.compile(
    r"\b(?:https?://|www\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s,;)\]\"']*)?",
    re.I,
)

LOW_VALUE_PATH_HINTS = [
    "/login",
    "/signin",
    "/account",
    "/admin",
    "/captcha",
    "/search",
    "/maps",
    "/profile/",
    "/in/",
]

REAL_ESTATE_TERMS = [
    "real estate",
    "developer",
    "developers",
    "builder",
    "builders",
    "brokerage",
    "realty",
    "realtors",
    "properties",
    "property",
    "residences",
    "homes",
    "projects",
    "luxury",
    "premium",
]

MARKET_CONFIG = {
    "global": {"brave_country": None, "bing_market": "en-US", "query_suffix": ""},
    "india": {"brave_country": "IN", "bing_market": "en-IN", "query_suffix": "India"},
    "united arab emirates": {"brave_country": None, "bing_market": "en-AE", "query_suffix": "UAE"},
    "uae": {"brave_country": None, "bing_market": "en-AE", "query_suffix": "UAE"},
    "dubai": {"brave_country": None, "bing_market": "en-AE", "query_suffix": "UAE"},
    "saudi arabia": {"brave_country": "SA", "bing_market": "en-SA", "query_suffix": "Saudi Arabia"},
    # Brave Search does not currently accept every ISO country code. Keep
    # unsupported markets unscoped and let the localized query text carry the market.
    "qatar": {"brave_country": None, "bing_market": "en-QA", "query_suffix": "Qatar"},
    "singapore": {"brave_country": None, "bing_market": "en-SG", "query_suffix": "Singapore"},
    "united kingdom": {"brave_country": "GB", "bing_market": "en-GB", "query_suffix": "UK"},
    "uk": {"brave_country": "GB", "bing_market": "en-GB", "query_suffix": "UK"},
    "united states": {"brave_country": "US", "bing_market": "en-US", "query_suffix": "United States"},
    "usa": {"brave_country": "US", "bing_market": "en-US", "query_suffix": "United States"},
    "australia": {"brave_country": "AU", "bing_market": "en-AU", "query_suffix": "Australia"},
    "canada": {"brave_country": "CA", "bing_market": "en-CA", "query_suffix": "Canada"},
}

VERIFIED_OFFICIAL_SOURCES = [
    {
        "business_name": "DAMAC Properties",
        "website": "https://www.damacproperties.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Emaar Properties",
        "website": "https://www.emaar.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Sobha Realty",
        "website": "https://www.sobharealty.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Nakheel",
        "website": "https://www.nakheel.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Meraas",
        "website": "https://www.meraas.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Ellington Properties",
        "website": "https://ellingtonproperties.ae",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "OMNIYAT",
        "website": "https://www.omniyat.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Select Group",
        "website": "https://www.select-group.ae",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Azizi Developments",
        "website": "https://www.azizidevelopments.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Binghatti",
        "website": "https://www.binghatti.com",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Danube Properties",
        "website": "https://danubeproperties.ae",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Deyaar",
        "website": "https://www.deyaar.ae",
        "city": "Dubai",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "dubai", "uae"],
    },
    {
        "business_name": "Lodha",
        "website": "https://www.lodhagroup.in",
        "city": "Mumbai",
        "country": "India",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "mumbai", "india"],
    },
    {
        "business_name": "Oberoi Realty",
        "website": "https://www.oberoirealty.com",
        "city": "Mumbai",
        "country": "India",
        "category": "luxury real estate developer",
        "tags": ["luxury", "developer", "projects", "mumbai", "india"],
    },
    {
        "business_name": "Godrej Properties",
        "website": "https://www.godrejproperties.com",
        "city": "Mumbai",
        "country": "India",
        "category": "real estate developer",
        "tags": ["developer", "projects", "mumbai", "india"],
    },
    {
        "business_name": "DLF",
        "website": "https://www.dlf.in",
        "city": "Gurugram",
        "country": "India",
        "category": "real estate developer",
        "tags": ["developer", "projects", "gurugram", "india"],
    },
    {
        "business_name": "Prestige Group",
        "website": "https://www.prestigeconstructions.com",
        "city": "Bengaluru",
        "country": "India",
        "category": "real estate developer",
        "tags": ["developer", "projects", "bengaluru", "bangalore", "india"],
    },
    {
        "business_name": "Brigade Group",
        "website": "https://www.brigadegroup.com",
        "city": "Bengaluru",
        "country": "India",
        "category": "real estate developer",
        "tags": ["developer", "projects", "bengaluru", "bangalore", "india"],
    },
    {
        "business_name": "Aldar",
        "website": "https://www.aldar.com",
        "city": "Abu Dhabi",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "abu dhabi", "uae"],
    },
    {
        "business_name": "Bloom Holding",
        "website": "https://bloomholding.com",
        "city": "Abu Dhabi",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "abu dhabi", "uae"],
    },
    {
        "business_name": "Arada",
        "website": "https://www.arada.com",
        "city": "Sharjah",
        "country": "United Arab Emirates",
        "category": "real estate developer",
        "tags": ["developer", "projects", "sharjah", "uae"],
    },
    {
        "business_name": "Douglas Elliman",
        "website": "https://www.elliman.com",
        "city": "New York",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "new york", "usa"],
    },
    {
        "business_name": "The Corcoran Group",
        "website": "https://www.corcoran.com",
        "city": "New York",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "new york", "usa"],
    },
    {
        "business_name": "Related Companies",
        "website": "https://www.related.com",
        "city": "New York",
        "country": "United States",
        "category": "real estate developer",
        "tags": ["developer", "projects", "new york", "usa"],
    },
    {
        "business_name": "The Agency",
        "website": "https://www.theagencyre.com",
        "city": "Los Angeles",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "los angeles", "usa"],
    },
    {
        "business_name": "Hilton & Hyland",
        "website": "https://www.hiltonhyland.com",
        "city": "Los Angeles",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "los angeles", "beverly hills", "usa"],
    },
    {
        "business_name": "ONE Sotheby's International Realty",
        "website": "https://www.onesothebysrealty.com",
        "city": "Miami",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "miami", "usa"],
    },
    {
        "business_name": "Briggs Freeman Sotheby's International Realty",
        "website": "https://www.briggsfreeman.com",
        "city": "Dallas",
        "country": "United States",
        "category": "luxury real estate brokerage",
        "tags": ["luxury", "brokerage", "dallas", "usa"],
    },
    {
        "business_name": "Ebby Halliday Realtors",
        "website": "https://www.ebby.com",
        "city": "Dallas",
        "country": "United States",
        "category": "real estate brokerage",
        "tags": ["brokerage", "dallas", "usa"],
    },
    {
        "business_name": "Savills",
        "website": "https://www.savills.co.uk",
        "city": "London",
        "country": "United Kingdom",
        "category": "estate agency",
        "tags": ["luxury", "estate agency", "london", "uk"],
    },
    {
        "business_name": "Knight Frank",
        "website": "https://www.knightfrank.co.uk",
        "city": "London",
        "country": "United Kingdom",
        "category": "estate agency",
        "tags": ["luxury", "estate agency", "london", "uk"],
    },
    {
        "business_name": "Berkeley Group",
        "website": "https://www.berkeleygroup.co.uk",
        "city": "London",
        "country": "United Kingdom",
        "category": "property developer",
        "tags": ["developer", "new builds", "london", "uk"],
    },
    {
        "business_name": "Tridel",
        "website": "https://www.tridel.com",
        "city": "Toronto",
        "country": "Canada",
        "category": "real estate developer",
        "tags": ["developer", "projects", "toronto", "canada"],
    },
    {
        "business_name": "Great Gulf",
        "website": "https://www.greatgulf.com",
        "city": "Toronto",
        "country": "Canada",
        "category": "real estate developer",
        "tags": ["developer", "projects", "toronto", "canada"],
    },
    {
        "business_name": "Westbank",
        "website": "https://westbankcorp.com",
        "city": "Vancouver",
        "country": "Canada",
        "category": "real estate developer",
        "tags": ["developer", "projects", "vancouver", "canada"],
    },
    {
        "business_name": "Mirvac",
        "website": "https://www.mirvac.com",
        "city": "Sydney",
        "country": "Australia",
        "category": "real estate developer",
        "tags": ["developer", "projects", "sydney", "australia"],
    },
    {
        "business_name": "Lendlease",
        "website": "https://www.lendlease.com",
        "city": "Sydney",
        "country": "Australia",
        "category": "real estate developer",
        "tags": ["developer", "projects", "sydney", "melbourne", "australia"],
    },
    {
        "business_name": "Meriton",
        "website": "https://www.meriton.com.au",
        "city": "Sydney",
        "country": "Australia",
        "category": "real estate developer",
        "tags": ["developer", "projects", "sydney", "australia"],
    },
    {
        "business_name": "CapitaLand",
        "website": "https://www.capitaland.com",
        "city": "Singapore",
        "country": "Singapore",
        "category": "real estate developer",
        "tags": ["developer", "projects", "singapore"],
    },
    {
        "business_name": "City Developments Limited",
        "website": "https://www.cdl.com.sg",
        "city": "Singapore",
        "country": "Singapore",
        "category": "real estate developer",
        "tags": ["developer", "projects", "singapore"],
    },
    {
        "business_name": "ROSHN",
        "website": "https://www.roshn.sa",
        "city": "Riyadh",
        "country": "Saudi Arabia",
        "category": "real estate developer",
        "tags": ["developer", "projects", "riyadh", "saudi"],
    },
    {
        "business_name": "Dar Al Arkan",
        "website": "https://www.daralarkan.com",
        "city": "Riyadh",
        "country": "Saudi Arabia",
        "category": "real estate developer",
        "tags": ["developer", "projects", "riyadh", "saudi"],
    },
    {
        "business_name": "United Development Company",
        "website": "https://www.udcqatar.com",
        "city": "Doha",
        "country": "Qatar",
        "category": "real estate developer",
        "tags": ["developer", "projects", "doha", "qatar"],
    },
    {
        "business_name": "Barwa Real Estate",
        "website": "https://www.barwa.com.qa",
        "city": "Doha",
        "country": "Qatar",
        "category": "real estate developer",
        "tags": ["developer", "projects", "doha", "qatar"],
    },
]


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""
    provider: str = "public_search"
    query: str = ""
    source_url: str = ""
    raw_data: Dict[str, Any] = Field(default_factory=dict)


class SmartWebSearchConnector:
    name = "smart_web_research"

    def __init__(self, conn=None):
        self.conn = conn
        self._owned_conn = None

    def build_queries(
        self, city: str, segment: str, country: str = "Global", max_queries: int = 8
    ) -> List[str]:
        city = city.strip()
        segment = segment.strip() or "luxury real estate developers"
        market = self._market_config(country)
        market_suffix = market["query_suffix"] or ""
        location = f"{city} {market_suffix}".strip()
        templates = [
            "{segment} {location} official website",
            "luxury real estate developers {location} contact",
            "premium real estate brokerage {location} official website",
            "new launch real estate projects {location} developer website",
            "property consultants luxury properties {location} official website",
            "luxury residences developer {location} enquiry",
            "premium property consultants {location} contact website",
            "real estate developer {location} book site visit",
        ]
        queries = []
        for template in templates:
            query = template.format(segment=segment, city=city, location=location).strip()
            if query not in queries:
                queries.append(query)
        return queries[:max_queries]

    def build_portal_seed_queries(
        self,
        city: str,
        segment: str,
        country: str = "Global",
        max_queries: int = 6,
    ) -> List[str]:
        """Build search-API-only portal seed queries without scraping portal pages."""
        city = city.strip() or "major cities"
        segment = segment.strip() or "real estate developer"
        country_key = (country or "global").strip().lower()
        portal_domains = PORTAL_SEED_MARKETS.get(country_key, [])
        if not portal_domains and any(term in country_key for term in ["emirates", "uae", "dubai"]):
            portal_domains = PORTAL_SEED_MARKETS["united arab emirates"]
        if not portal_domains and "india" in country_key:
            portal_domains = PORTAL_SEED_MARKETS["india"]
        if not portal_domains:
            return []

        intent_templates = [
            'site:{portal_domain} "{city}" "{segment}" "official website"',
            'site:{portal_domain} "{city}" real estate developer official website',
            'site:{portal_domain} "{city}" premium brokerage contact',
            'site:{portal_domain} "{city}" property consultant official website',
        ]
        if any(domain in {"propertyfinder.ae", "bayut.com"} for domain in portal_domains):
            intent_templates.extend(
                [
                    'site:{portal_domain} "{city}" off plan developer official website',
                    'site:{portal_domain} "{city}" luxury real estate brokerage contact',
                ]
            )
        if any(domain in {"99acres.com", "housing.com", "magicbricks.com"} for domain in portal_domains):
            intent_templates.extend(
                [
                    'site:{portal_domain} "{city}" builder official website',
                    'site:{portal_domain} "{city}" RERA developer official website',
                ]
            )

        queries: List[str] = []
        for portal_domain in portal_domains:
            for template in intent_templates:
                query = template.format(portal_domain=portal_domain, city=city, segment=segment)
                query = " ".join(query.split())
                if query not in queries:
                    queries.append(query)
                if len(queries) >= max_queries:
                    return queries
        return queries

    def search(
        self,
        query: str,
        limit: int = 10,
        country: str = "Global",
        *,
        run_id: int | None = None,
        task_id: int | None = None,
        request_type: str = "discovery",
        allow_paid_api: bool = True,
        task_limit_override: int | None = None,
    ) -> List[SearchResult]:
        if allow_paid_api:
            service = BraveSearchService(self._conn())
            if service.is_enabled():
                try:
                    return self._with_portal_seed_expansion(self._search_brave(
                        query,
                        limit,
                        country,
                        run_id=run_id,
                        task_id=task_id,
                        request_type=request_type,
                        task_limit_override=task_limit_override,
                    ))
                except (BraveLimitReached, BraveRateLimited):
                    google_service = GoogleCSESearchService(self._conn())
                    if google_service.is_enabled():
                        return self._with_portal_seed_expansion(self._search_google_cse(
                            query,
                            limit,
                            country,
                            run_id=run_id,
                            task_id=task_id,
                            request_type=f"{request_type}:fallback",
                        ))
                    raise
                except BraveConfigurationError:
                    pass
            google_service = GoogleCSESearchService(self._conn())
            if google_service.is_enabled():
                return self._with_portal_seed_expansion(self._search_google_cse(
                    query,
                    limit,
                    country,
                    run_id=run_id,
                    task_id=task_id,
                    request_type=request_type,
                ))
        if BING_SEARCH_API_KEY:
            return self._with_portal_seed_expansion(self._search_bing(query, limit, country))
        if ENABLE_PUBLIC_SEARCH_FALLBACK:
            return self._with_portal_seed_expansion(self._search_duckduckgo_html(query, limit))
        raise PermissionError(
            "No search provider is configured. Add BRAVE_SEARCH_API_KEY or BING_SEARCH_API_KEY, "
            "or enable ENABLE_PUBLIC_SEARCH_FALLBACK."
        )

    def active_provider_name(self) -> str:
        service = BraveSearchService(self._conn())
        if service.is_enabled():
            return "brave_api_metered"
        google_service = GoogleCSESearchService(self._conn())
        if google_service.is_enabled():
            return "google_cse_api_metered"
        if BING_SEARCH_API_KEY:
            return "bing_api"
        if ENABLE_PUBLIC_SEARCH_FALLBACK:
            return "duckduckgo_public_html"
        return "not_configured"

    def _conn(self):
        if self.conn is not None:
            return self.conn
        if self._owned_conn is None:
            self._owned_conn = get_connection()
        return self._owned_conn

    def results_to_candidates(
        self,
        results: Iterable[SearchResult],
        city: str,
        category: str,
        max_candidates: int,
        country: str = "Global",
    ) -> List[SourceCandidate]:
        candidates: List[SourceCandidate] = []
        seen_domains = set()
        for result in results:
            official_url = self._official_site_url(result.url)
            official_urls = [official_url] if official_url else self._official_urls_from_portal_result(result)
            for official_url in official_urls:
                if not official_url:
                    continue
                domain = urlparse(official_url).netloc.lower().replace("www.", "")
                if domain in seen_domains:
                    continue
                title_text = f"{result.title} {result.snippet}".lower()
                domain_text = domain.replace(".", " ").replace("-", " ")
                if not any(term in f"{title_text} {domain_text}" for term in REAL_ESTATE_TERMS):
                    continue
                seen_domains.add(domain)
                portal_source_url = result.source_url or result.raw_data.get("portal_result_url", "")
                portal_seed = bool(portal_source_url) or self._portal_domain(result.url) is not None
                candidates.append(
                    SourceCandidate(
                        business_name=self._business_name_from_result(result.title, domain),
                        category=category,
                        website=official_url,
                        location="" if country.strip().lower() == "global" else country,
                        city=city,
                        source_url=portal_source_url or result.url,
                        source_name=self.name,
                        notes=(
                            "Portal search-result seed only. Official website was visible in the public "
                            "search result; portal page is not exported as the lead."
                            if portal_seed
                            else f"Discovered from search query: {result.query}. Provider: {result.provider}."
                        ),
                        raw_data={
                            "search_query": result.query,
                            "result_title": result.title,
                            "result_url": result.url,
                            "snippet": result.snippet,
                            "provider": result.provider,
                            "country": country,
                            "portal_seed": portal_seed,
                            "portal_result_url": portal_source_url or (result.url if portal_seed else ""),
                            "visible_official_website": official_url if portal_seed else "",
                            "portal_page_exportable": False if portal_seed else None,
                            "requires_official_website_verification": bool(portal_seed),
                        },
                    )
                )
                if len(candidates) >= max_candidates:
                    return candidates
        return candidates

    def seed_candidates(
        self,
        city: str,
        country: str,
        category: str,
        max_candidates: int,
    ) -> List[SourceCandidate]:
        city_key = city.strip().lower()
        country_key = country.strip().lower()
        category_key = category.strip().lower()
        candidates: List[SourceCandidate] = []
        for source in VERIFIED_OFFICIAL_SOURCES:
            source_city = source["city"].lower()
            source_country = source["country"].lower()
            tags = " ".join(source.get("tags", [])).lower()
            category_text = f"{source['category']} {tags}".lower()
            city_matches = city_key in source_city or source_city in city_key
            country_matches = (
                country_key in {"", "global"}
                or country_key in source_country
                or ("uae" in country_key and "united arab emirates" in source_country)
            )
            category_matches = any(term in category_text for term in category_key.split())
            if city_matches and country_matches and category_matches:
                candidates.append(
                    SourceCandidate(
                        business_name=source["business_name"],
                        category=source["category"],
                        website=source["website"],
                        location=source["country"],
                        city=source["city"],
                        source_url=source["website"],
                        source_name=self.name,
                        notes=(
                            "Verified official-site seed fallback used because the public search provider "
                            "returned no parseable results. Confirm official website before outreach."
                        ),
                        raw_data={"provider": "verified_seed_fallback", **source},
                    )
                )
            if len(candidates) >= max_candidates:
                break
        return candidates

    def _search_brave(
        self,
        query: str,
        limit: int,
        country: str,
        *,
        run_id: int | None = None,
        task_id: int | None = None,
        request_type: str = "discovery",
        task_limit_override: int | None = None,
    ) -> List[SearchResult]:
        brave_country = self._market_config(country)["brave_country"]
        try:
            normalized = BraveSearchService(self._conn()).search(
                query,
                run_id=run_id,
                task_id=task_id,
                request_type=request_type,
                count=limit,
                country=brave_country,
                task_limit_override=task_limit_override,
            )
        except (BraveLimitReached, BraveRateLimited):
            raise
        except BraveConfigurationError:
            return []
        return [
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("snippet", ""),
                provider="brave_api_metered",
                query=item.get("query", query),
            )
            for item in normalized
        ]

    def _search_bing(self, query: str, limit: int, country: str) -> List[SearchResult]:
        market = self._market_config(country)["bing_market"]
        with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = client.get(
                "https://api.bing.microsoft.com/v7.0/search",
                params={"q": query, "count": min(limit, 20), "mkt": market},
                headers={"Ocp-Apim-Subscription-Key": BING_SEARCH_API_KEY},
            )
            response.raise_for_status()
        results = response.json().get("webPages", {}).get("value", [])
        return [
            SearchResult(
                title=item.get("name", ""),
                url=item.get("url", ""),
                snippet=item.get("snippet", ""),
                provider="bing_api",
                query=query,
            )
            for item in results
        ]

    def _search_google_cse(
        self,
        query: str,
        limit: int,
        country: str,
        *,
        run_id: int | None = None,
        task_id: int | None = None,
        request_type: str = "discovery",
    ) -> List[SearchResult]:
        google_country = self._market_config(country)["brave_country"]
        try:
            normalized = GoogleCSESearchService(self._conn()).search(
                query,
                run_id=run_id,
                task_id=task_id,
                request_type=request_type,
                count=limit,
                country=google_country,
            )
        except (GoogleCSELimitReached, GoogleCSERateLimited):
            raise
        except GoogleCSEConfigurationError:
            return []
        return [
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("snippet", ""),
                provider="google_cse_api_metered",
                query=item.get("query", query),
            )
            for item in normalized
        ]

    def _search_duckduckgo_html(self, query: str, limit: int) -> List[SearchResult]:
        with httpx.Client(
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        ) as client:
            response = client.get("https://html.duckduckgo.com/html/", params={"q": query}, follow_redirects=True)
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        results: List[SearchResult] = []
        for node in soup.select(".result"):
            anchor = node.select_one(".result__a")
            if not anchor:
                continue
            title = anchor.get_text(" ", strip=True)
            url = self._decode_duckduckgo_url(str(anchor.get("href", "")))
            snippet_node = node.select_one(".result__snippet")
            snippet = snippet_node.get_text(" ", strip=True) if snippet_node else ""
            if title and url:
                results.append(
                    SearchResult(
                        title=title,
                        url=url,
                        snippet=snippet,
                        provider="duckduckgo_public_html",
                        query=query,
                    )
                )
            if len(results) >= limit:
                break
        return results

    def _with_portal_seed_expansion(self, results: List[SearchResult]) -> List[SearchResult]:
        """Append official-site candidates found visibly in portal search snippets.

        This does not fetch portal pages. It only reads provider-returned public
        result text, and the original portal URL remains non-exportable evidence.
        """
        expanded: List[SearchResult] = list(results)
        seen_urls = {result.url.rstrip("/") for result in results if result.url}
        for result in results:
            portal_domain = self._portal_domain(result.url)
            if not portal_domain:
                continue
            for official_url in self._visible_official_urls_from_text(f"{result.title} {result.snippet}"):
                key = official_url.rstrip("/")
                if key in seen_urls:
                    continue
                seen_urls.add(key)
                expanded.append(
                    SearchResult(
                        title=result.title,
                        url=official_url,
                        snippet=result.snippet,
                        provider=f"{result.provider}:portal_seed",
                        query=result.query,
                        source_url=result.url,
                        raw_data={
                            "portal_seed": True,
                            "portal_domain": portal_domain,
                            "portal_result_url": result.url,
                            "portal_page_exportable": False,
                        },
                    )
                )
        return expanded

    def _official_urls_from_portal_result(self, result: SearchResult) -> List[str]:
        if not self._portal_domain(result.url):
            return []
        return self._visible_official_urls_from_text(f"{result.title} {result.snippet}")

    def _visible_official_urls_from_text(self, text: str) -> List[str]:
        official_urls: List[str] = []
        seen_domains = set()
        for match in VISIBLE_URL_RE.findall(text or ""):
            url = match.strip().rstrip(".,;)")
            if url.startswith("www."):
                url = f"https://{url}"
            official_url = self._official_site_url(url)
            if not official_url:
                continue
            domain = urlparse(official_url).netloc.lower().replace("www.", "")
            if domain in seen_domains:
                continue
            seen_domains.add(domain)
            official_urls.append(official_url)
        return official_urls

    def _portal_domain(self, url: str) -> Optional[str]:
        if not url:
            return None
        parsed = urlparse(url)
        domain = parsed.netloc.lower().replace("www.", "")
        for portal_domain in PORTAL_SEED_DOMAINS:
            if domain == portal_domain or domain.endswith("." + portal_domain):
                return portal_domain
        return None

    def _decode_duckduckgo_url(self, url: str) -> str:
        if not url:
            return ""
        if url.startswith("//"):
            url = "https:" + url
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        if "uddg" in query and query["uddg"]:
            return unquote(query["uddg"][0])
        return url

    def _official_site_url(self, url: str) -> Optional[str]:
        if not url or not url.startswith(("http://", "https://")):
            return None
        parsed = urlparse(url)
        domain = parsed.netloc.lower().replace("www.", "")
        if not domain or any(domain == excluded or domain.endswith("." + excluded) for excluded in EXCLUDED_DOMAINS):
            return None
        lowered_url = url.lower()
        if any(hint in lowered_url for hint in LOW_VALUE_PATH_HINTS):
            return None
        if parsed.path.lower().endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp", ".zip")):
            return None
        return f"{parsed.scheme}://{parsed.netloc}"

    def _business_name_from_result(self, title: str, domain: str) -> str:
        website = f"https://{domain}" if domain and not domain.startswith(("http://", "https://")) else domain
        title = re.sub(r"\s+", " ", title or "").strip()
        cleaned = clean_company_name(title, website)
        if cleaned and not is_generic_company_name(cleaned):
            return cleaned[:140]
        title = re.sub(r"\b(official website|home|contact us|real estate|properties)\b", "", title, flags=re.I)
        for separator in [" | ", " - ", " – ", " — ", ":"]:
            if separator in title:
                title = title.split(separator)[0].strip()
        title = title.strip(" -|:,.")
        title = clean_company_name(title, website)
        if len(title) >= 3 and not is_generic_company_name(title):
            return title[:140]
        fallback = clean_company_name("", website) or domain.split(".")[0].replace("-", " ").replace("_", " ").title()
        return fallback or domain

    def _market_config(self, country: str) -> Dict[str, Optional[str]]:
        key = (country or "global").strip().lower()
        return MARKET_CONFIG.get(key, MARKET_CONFIG["global"])
