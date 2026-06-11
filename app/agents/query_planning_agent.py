from __future__ import annotations

from typing import List

from app.models.global_research import PlannedQuery, ResearchTarget


COUNTRY_DIALECTS = {
    "india": {
        "domain": ".in",
        "terms": ["property consultant", "real estate developer", "RERA project", "luxury project"],
        "queries": [
            "luxury real estate developers in {city} contact",
            "premium property consultants in {city}",
            "{city} real estate developer official website",
            "{city} new luxury project developer contact",
            "site:.in real estate developer {city} contact",
            '"{city}" "real estate developer" "sales@"',
            '"{city}" "luxury properties" "contact"',
        ],
    },
    "united arab emirates": {
        "domain": ".ae",
        "terms": ["off-plan developer", "property consultant", "brokerage", "developer"],
        "queries": [
            "luxury real estate developers in {city} contact",
            "{city} off plan property developer official website",
            'site:.ae "{city}" "our projects" "contact us" developer',
            '"{city}" "sales gallery" "request callback" developer -site:bayut.com -site:propertyfinder.ae',
            '"{city}" "register your interest" "new launch" developer -site:bayut.com -site:propertyfinder.ae',
            '"{city}" "book an appointment" "property developer" official website',
            "premium real estate brokerage {city} contact",
            "{city} property consultant sales email",
            "site:.ae real estate developer {city} contact",
            'site:.ae "{city}" "register interest" "real estate"',
            'site:.ae "{city}" "request callback" "off plan"',
            'site:.ae "{city}" "book a viewing" "property"',
            '"{city}" "new launch" "register interest" "developer" -site:bayut.com -site:propertyfinder.ae',
            '"{city}" "payment plan" "request callback" "developer"',
            '"{city}" "real estate developer" "contact"',
            '"{city} luxury properties" "sales@"',
            '"{city} real estate" "WhatsApp"',
        ],
    },
    "uae": {
        "domain": ".ae",
        "terms": ["off-plan developer", "property consultant", "brokerage", "developer"],
        "queries": [
            "luxury real estate developers in {city} contact",
            "{city} off plan property developer official website",
            "premium real estate brokerage {city} contact",
            "{city} property consultant sales email",
            "site:.ae real estate developer {city} contact",
        ],
    },
    "united states": {
        "domain": ".com",
        "terms": ["real estate agency", "realtor team", "brokerage", "developer"],
        "queries": [
            "luxury real estate brokerage {city}",
            "real estate developer {city} contact",
            "new construction sales {city}",
            "high end realtor team {city} contact",
            "{city} luxury homes brokerage contact",
            '"{city}" "new development" "sales office"',
            '"{city}" "new construction" "request information"',
            '"{city}" "luxury brokerage" "contact us"',
        ],
    },
    "usa": {
        "domain": ".com",
        "terms": ["real estate agency", "realtor team", "brokerage", "developer"],
        "queries": [
            "luxury real estate brokerage {city}",
            "real estate developer {city} contact",
            "new construction sales {city}",
            "high end realtor team {city} contact",
        ],
    },
    "united kingdom": {
        "domain": ".co.uk",
        "terms": ["estate agents", "property developer", "new builds", "luxury homes"],
        "queries": [
            "estate agents {city} luxury homes",
            "property developer {city} contact",
            "new builds developer {city}",
            "luxury property agency {city}",
            "site:.co.uk property developer {city} contact",
            '"{city}" "new homes" "register interest"',
            '"{city}" "estate agents" "book a valuation"',
            '"{city}" "property developer" "enquiry form"',
        ],
    },
    "uk": {
        "domain": ".co.uk",
        "terms": ["estate agents", "property developer", "new builds", "luxury homes"],
        "queries": [
            "estate agents {city} luxury homes",
            "property developer {city} contact",
            "new builds developer {city}",
            "luxury property agency {city}",
        ],
    },
    "canada": {
        "domain": ".ca",
        "terms": ["real estate brokerage", "new homes developer", "pre-construction", "luxury homes"],
        "queries": [
            "luxury real estate brokerage {city} contact",
            "new homes developer {city} contact",
            "pre-construction condo developer {city} register",
            "{city} luxury homes brokerage inquiry",
            "site:.ca real estate developer {city} contact",
            '"{city}" "new homes" "register interest"',
            '"{city}" "pre-construction" "request information"',
        ],
    },
    "australia": {
        "domain": ".com.au",
        "terms": ["property developer", "real estate agency", "new apartments", "project marketing"],
        "queries": [
            "luxury real estate agency {city} contact",
            "property developer {city} enquiry",
            "new apartments developer {city} register interest",
            "{city} project marketing real estate contact",
            "site:.com.au property developer {city} contact",
            '"{city}" "display suite" "register interest"',
            '"{city}" "new apartments" "enquire now"',
        ],
    },
}


class QueryPlanningAgent:
    """Builds focused search queries from the user's business target."""

    def plan(self, target: ResearchTarget) -> List[PlannedQuery]:
        city = target.city.strip()
        country_key = (target.country or "global").strip().lower()
        country = target.country.strip()
        region = (target.state_region or "").strip()
        area = (target.area or "").strip()
        niche = target.niche.strip() or "luxury real estate developers"
        target_type = target.target_type.strip() or "developer"
        keyword = (target.optional_keyword or "").strip()
        location = " ".join(part for part in [area, city, region, country] if part).strip()
        if not location:
            location = city

        dialect = COUNTRY_DIALECTS.get(country_key, {})
        templates = list(dialect.get("queries", []))
        templates.extend(
            [
                "{niche} {location} official website contact",
                "{target_type} {location} real estate contact",
                "{location} premium property developer sales email",
                "{location} luxury real estate company WhatsApp",
                '"{city}" "{target_type}" "contact"',
                '"{city}" "real estate" "official website"',
            ]
        )
        if target.high_ticket_mode:
            templates.extend(
                [
                    "{location} luxury residences developer contact",
                    "{location} high value property consultant official website",
                    "{location} new project launch real estate developer",
                    '{location} "our projects" "register interest" "contact us"',
                    '{location} "sales gallery" "request callback" developer',
                    '{location} "book an appointment" "property developer"',
                    '{location} "register interest" "official website" real estate',
                    '{location} "book a viewing" "request callback" property',
                    '{location} "new launch" "payment plan" enquiry',
                ]
            )
        if keyword:
            templates.insert(0, "{keyword} {location} real estate official website contact")

        queries: List[PlannedQuery] = []
        seen = set()
        for template in templates:
            query = template.format(
                city=city,
                country=country,
                region=region,
                area=area,
                location=location,
                niche=niche,
                target_type=target_type,
                keyword=keyword,
            )
            query = " ".join(query.split())
            if not query or query.lower() in seen:
                continue
            seen.add(query.lower())
            intent = "official business website and contact path"
            if "sales@" in query or "email" in query.lower():
                intent = "public business email discovery"
            elif "whatsapp" in query.lower():
                intent = "public WhatsApp/contact path discovery"
            elif "site:" in query:
                intent = "country-domain official site discovery"
            queries.append(PlannedQuery(query=query, intent=intent))
            if len(queries) >= max(1, target.max_search_queries):
                break
        return queries
