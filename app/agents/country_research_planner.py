from __future__ import annotations

from dataclasses import dataclass
from itertools import zip_longest
import re
from typing import Dict, Iterable, List, Optional

from app.core.database import create_research_run, create_search_tasks
from app.models.search_task import SearchTaskCreate


BASE_QUERY_TEMPLATES = [
    "luxury real estate developers in {city_phrase} {country} contact",
    "premium property developers {city_phrase} official website",
    "{city_phrase} {target_type} contact",
    "{city_phrase} luxury properties developer sales",
    "site:{tld_hint} real estate developer {city_phrase} contact",
    "{city_phrase} new luxury project developer",
    "{city_phrase} property consultant WhatsApp",
    "{target_type} in {city_phrase} official website",
]


HIGH_INTENT_QUERY_TEMPLATES = [
    "{city_phrase} {target_type} official website contact",
    "{city_phrase} {target_type} contact page",
    "{city_phrase} {target_type} inquiry form",
    "{city_phrase} {target_type} enquiry form",
    "{city_phrase} {target_type} register interest",
    "{city_phrase} new launch luxury project developer",
    "{city_phrase} luxury project register interest",
    "{city_phrase} property developer WhatsApp sales",
    "{city_phrase} project marketing real estate company contact",
]


FRESH_DISCOVERY_QUERY_TEMPLATES = [
    '{city_phrase} "register interest" "{target_type}" official website',
    '{city_phrase} "request callback" "{target_type}" contact',
    '{city_phrase} "book a viewing" "{target_type}" official website',
    '{city_phrase} "new launch" "{target_type}" register interest',
    '{city_phrase} "payment plan" "{target_type}" enquiry form',
    '{city_phrase} "off plan" "{target_type}" WhatsApp',
    '{city_phrase} "contact form" "luxury real estate" official website',
    '{city_phrase} "inquiry" "property developer" official website',
]


SALES_ACTION_YIELD_QUERY_TEMPLATES = [
    '{city_phrase} "{target_type}" "register your interest" official website',
    '{city_phrase} "{target_type}" "book an appointment" contact',
    '{city_phrase} "our projects" "contact us" property developer',
    '{city_phrase} "sales gallery" "request callback" property developer',
    '{city_phrase} "our developments" "payment plan" contact',
    '{city_phrase} "master community" "register interest" developer',
    '{city_phrase} "new launch" "register your interest" "contact us"',
    '{city_phrase} "book a viewing" "request callback" premium brokerage',
]


COUNTRY_QUERY_TEMPLATES: Dict[str, List[str]] = {
    "united arab emirates": [
        'site:{tld_hint} "{city}" "our projects" "contact us" developer',
        '"{city}" "sales gallery" "request callback" developer -site:bayut.com -site:propertyfinder.ae -site:dubizzle.com',
        '"{city}" "register your interest" "new launch" developer -site:bayut.com -site:propertyfinder.ae -site:dubizzle.com',
        '"{city}" "our developments" "payment plan" contact -site:bayut.com -site:propertyfinder.ae -site:dubizzle.com',
        "{city_phrase} off plan property developer official website",
        "{city_phrase} off-plan property developer contact",
        "{city_phrase} real estate developer register interest",
        "{city_phrase} new launch property developer enquiry form",
        "{city_phrase} luxury property developer inquiry page",
        "{city_phrase} payment plan off plan property developer",
        '"register interest" "{city}" real estate developer',
        '"new launch" luxury real estate {city_phrase} {country}',
        '"EOI" "{city}" real estate developer',
        'site:{tld_hint} "register interest" real estate developer {city_phrase}',
    ],
    "india": [
        "{city_phrase} RERA project developer official website",
        "{city_phrase} new launch real estate developer contact",
        "{city_phrase} luxury project developer register interest",
        "{city_phrase} property consultant WhatsApp",
        "{city_phrase} premium property developer enquiry",
        '"RERA" "{city}" "real estate developer"',
        'site:{tld_hint} "new launch" real estate developer {city_phrase}',
        'site:{tld_hint} "contact" "RERA" "{city}" developer',
    ],
    "united states": [
        "{city_phrase} luxury real estate brokerage contact",
        "{city_phrase} new construction sales real estate contact",
        "{city_phrase} high end realtor team official website",
        "{city_phrase} property development company contact",
        "{city_phrase} luxury homes brokerage inquiry",
        "{city_phrase} real estate developer new construction sales",
        '"new development" "{city}" real estate sales office',
        '"luxury brokerage" "{city}" "contact"',
    ],
    "united kingdom": [
        "{city_phrase} luxury estate agents contact",
        "{city_phrase} property developer new builds contact",
        "{city_phrase} new builds developer register interest",
        "{city_phrase} prime property agency contact",
        '"new homes" "{city}" "register interest"',
        'site:{tld_hint} "estate agents" "{city}" contact',
    ],
    "canada": [
        "{city_phrase} luxury real estate brokerage contact",
        "{city_phrase} new homes developer contact",
        "{city_phrase} pre-construction condo developer register",
        "{city_phrase} premium real estate team inquiry",
        '"new homes" "{city}" "register interest"',
        '"pre-construction" "{city}" "request information"',
        'site:{tld_hint} "real estate developer" "{city}" contact',
        'site:{tld_hint} "luxury real estate" "{city}" brokerage',
    ],
    "australia": [
        "{city_phrase} luxury real estate agency contact",
        "{city_phrase} property developer enquiry",
        "{city_phrase} new apartments developer register interest",
        "{city_phrase} project marketing real estate contact",
        '"display suite" "{city}" "register interest"',
        '"new apartments" "{city}" "enquire now"',
        'site:{tld_hint} "property developer" "{city}" contact',
        'site:{tld_hint} "real estate agency" "{city}" luxury',
    ],
}


MARKET_SEED_BRANDS: Dict[str, Dict[str, List[str]]] = {
    "united arab emirates": {
        "dubai": ["Emaar", "DAMAC", "Nakheel", "Meraas", "Sobha", "OMNIYAT", "Ellington", "Binghatti"],
        "*": ["Aldar", "RAK Properties", "Arada", "Reportage"],
    },
    "india": {
        "mumbai": ["Lodha", "Godrej Properties", "Oberoi Realty", "Hiranandani"],
        "pune": ["Kolte-Patil", "Godrej Properties", "VTP Realty", "Marvel Realtors"],
        "delhi ncr": ["DLF", "M3M", "Emaar India", "Godrej Properties"],
        "gurgaon": ["DLF", "M3M", "Emaar India", "Godrej Properties"],
        "bangalore": ["Prestige Group", "Brigade Group", "Sobha", "Godrej Properties"],
        "*": ["Lodha", "DLF", "Prestige Group", "Sobha", "Godrej Properties"],
    },
    "united states": {
        "new york city": ["Compass", "Douglas Elliman", "Sotheby's International Realty", "Related Companies"],
        "los angeles": ["The Agency", "Compass", "Douglas Elliman", "Sotheby's International Realty"],
        "miami": ["Douglas Elliman", "Compass", "The Agency", "Related Group"],
        "san francisco": ["Compass", "Sotheby's International Realty", "The Agency"],
        "*": ["Compass", "Sotheby's International Realty", "Douglas Elliman", "The Agency", "Toll Brothers"],
    },
    "united kingdom": {
        "london": ["Savills", "Knight Frank", "Foxtons", "Dexters"],
        "*": ["Savills", "Knight Frank", "Foxtons", "Strutt & Parker"],
    },
    "canada": {
        "toronto": ["Tridel", "Menkes", "Great Gulf", "Sotheby's International Realty Canada"],
        "*": ["Tridel", "Menkes", "Great Gulf", "RE/MAX Collection"],
    },
    "australia": {
        "sydney": ["Meriton", "Mirvac", "Lendlease", "McGrath"],
        "*": ["Meriton", "Mirvac", "Lendlease", "Marshall White"],
    },
}


SEED_QUERY_TEMPLATES = [
    '"{seed_brand}" {city_phrase} official website contact',
    '"{seed_brand}" {city_phrase} register interest',
    '"{seed_brand}" {city_phrase} new launch property',
    '"{seed_brand}" {city_phrase} real estate sales enquiry',
]


PORTAL_SEED_QUERY_TEMPLATES: Dict[str, List[str]] = {
    "united arab emirates": [
        'site:propertyfinder.ae "{city}" {target_type} official website',
        'site:bayut.com "{city}" {target_type} official website',
        'site:propertyfinder.ae "{city}" property developer contact',
        'site:bayut.com "{city}" premium brokerage contact',
    ],
    "india": [
        'site:99acres.com "{city}" {target_type} official website',
        'site:housing.com "{city}" {target_type} official website',
        'site:magicbricks.com "{city}" real estate builder official website',
        'site:justdial.com "{city}" property consultant official website',
        'site:sulekha.com "{city}" real estate consultant official website',
    ],
}


# Backwards-compatible name used by older tests and imports.
QUERY_TEMPLATES = BASE_QUERY_TEMPLATES + HIGH_INTENT_QUERY_TEMPLATES


TLD_HINTS = {
    "united states": ".com",
    "usa": ".com",
    "united arab emirates": ".ae",
    "uae": ".ae",
    "india": ".in",
    "united kingdom": ".co.uk",
    "uk": ".co.uk",
    "canada": ".ca",
    "australia": ".com.au",
}


@dataclass(frozen=True)
class PlannerLocation:
    state_region: Optional[str]
    city: str
    area: Optional[str] = None
    priority: int = 50


@dataclass(frozen=True)
class CountryPlan:
    locations: List[PlannerLocation]
    target_types: List[str]
    tld_hint: str


COUNTRY_PLANS: Dict[str, CountryPlan] = {
    "united states": CountryPlan(
        tld_hint=".com",
        locations=[
            PlannerLocation("New York", "New York City", None, 100),
            PlannerLocation("New York", "New York City", "Manhattan", 98),
            PlannerLocation("New York", "New York City", "Brooklyn", 92),
            PlannerLocation("New York", "Hamptons", None, 95),
            PlannerLocation("California", "Los Angeles", None, 99),
            PlannerLocation("California", "Beverly Hills", None, 98),
            PlannerLocation("California", "San Francisco", None, 92),
            PlannerLocation("California", "San Diego", None, 90),
            PlannerLocation("California", "Orange County", None, 91),
            PlannerLocation("Florida", "Miami", None, 98),
            PlannerLocation("Florida", "Palm Beach", None, 96),
            PlannerLocation("Florida", "Tampa", None, 86),
            PlannerLocation("Florida", "Orlando", None, 84),
            PlannerLocation("Texas", "Dallas", None, 90),
            PlannerLocation("Texas", "Austin", None, 88),
            PlannerLocation("Texas", "Houston", None, 86),
            PlannerLocation("Massachusetts", "Boston", None, 84),
            PlannerLocation("Nevada", "Las Vegas", None, 82),
            PlannerLocation("Arizona", "Scottsdale", None, 88),
        ],
        target_types=[
            "luxury real estate brokerage",
            "real estate developer",
            "new construction sales",
            "high-end realtor team",
            "property development company",
        ],
    ),
    "united arab emirates": CountryPlan(
        tld_hint=".ae",
        locations=[
            PlannerLocation(None, "Dubai", None, 100),
            PlannerLocation(None, "Abu Dhabi", None, 94),
            PlannerLocation(None, "Sharjah", None, 82),
            PlannerLocation(None, "Ras Al Khaimah", None, 80),
            PlannerLocation(None, "Dubai", "Palm Jumeirah", 98),
            PlannerLocation(None, "Dubai", "Downtown Dubai", 96),
            PlannerLocation(None, "Dubai", "Dubai Marina", 94),
        ],
        target_types=[
            "luxury real estate developer",
            "off-plan property developer",
            "premium real estate brokerage",
            "property consultant",
            "project marketing company",
        ],
    ),
    "india": CountryPlan(
        tld_hint=".in",
        locations=[
            PlannerLocation("Maharashtra", "Mumbai", None, 100),
            PlannerLocation("Maharashtra", "Pune", None, 94),
            PlannerLocation("Delhi NCR", "Delhi NCR", None, 96),
            PlannerLocation("Haryana", "Gurgaon", None, 95),
            PlannerLocation("Karnataka", "Bangalore", None, 94),
            PlannerLocation("Telangana", "Hyderabad", None, 90),
            PlannerLocation("Tamil Nadu", "Chennai", None, 84),
            PlannerLocation("Gujarat", "Ahmedabad", None, 82),
            PlannerLocation("Maharashtra", "Pune", "Baner", 91),
            PlannerLocation("Maharashtra", "Pune", "Koregaon Park", 90),
            PlannerLocation("Maharashtra", "Pune", "Kalyani Nagar", 89),
            PlannerLocation("Maharashtra", "Pune", "Hinjewadi", 88),
            PlannerLocation("Maharashtra", "Pune", "Viman Nagar", 87),
        ],
        target_types=[
            "real estate developer",
            "luxury property consultant",
            "premium brokerage",
            "new project developer",
            "RERA project developer",
        ],
    ),
    "united kingdom": CountryPlan(
        tld_hint=".co.uk",
        locations=[
            PlannerLocation("England", "London", None, 100),
            PlannerLocation("England", "Manchester", None, 88),
            PlannerLocation("England", "Birmingham", None, 84),
            PlannerLocation("Scotland", "Edinburgh", None, 82),
            PlannerLocation("England", "Bristol", None, 80),
            PlannerLocation("England", "Oxford", None, 86),
            PlannerLocation("England", "Cambridge", None, 85),
        ],
        target_types=[
            "estate agency",
            "luxury estate agent",
            "property developer",
            "new builds developer",
        ],
    ),
    "canada": CountryPlan(
        tld_hint=".ca",
        locations=[
            PlannerLocation("Ontario", "Toronto", None, 100),
            PlannerLocation("Ontario", "Toronto", "Yorkville", 96),
            PlannerLocation("Ontario", "Toronto", "King West", 92),
            PlannerLocation("British Columbia", "Vancouver", None, 94),
            PlannerLocation("Quebec", "Montreal", None, 86),
            PlannerLocation("Alberta", "Calgary", None, 84),
        ],
        target_types=[
            "new homes developer",
            "pre-construction condo developer",
            "luxury real estate brokerage",
            "premium real estate team",
        ],
    ),
    "australia": CountryPlan(
        tld_hint=".com.au",
        locations=[
            PlannerLocation("New South Wales", "Sydney", None, 100),
            PlannerLocation("New South Wales", "Sydney", "Double Bay", 96),
            PlannerLocation("Victoria", "Melbourne", None, 94),
            PlannerLocation("Queensland", "Brisbane", None, 88),
            PlannerLocation("Western Australia", "Perth", None, 84),
            PlannerLocation("South Australia", "Adelaide", None, 82),
        ],
        target_types=[
            "property developer",
            "luxury real estate agency",
            "new apartments developer",
            "project marketing company",
        ],
    ),
}

COUNTRY_PLANS["usa"] = COUNTRY_PLANS["united states"]
COUNTRY_PLANS["uae"] = COUNTRY_PLANS["united arab emirates"]
COUNTRY_PLANS["uk"] = COUNTRY_PLANS["united kingdom"]


class CountryResearchPlanner:
    """Creates a diverse search task queue before any web research runs."""

    def plan(
        self,
        *,
        country: str,
        target_verified_leads: int,
        niche: str,
        high_ticket_mode: bool = True,
        research_depth: str = "deep",
        state_region: str | None = None,
        city: str | None = None,
        run_id: int = 0,
    ) -> List[SearchTaskCreate]:
        country = (country or "Global").strip()
        country_key = self._canonical_country_key(country.lower())
        plan = COUNTRY_PLANS.get(country_key) or self._generic_plan(country, state_region, city)
        locations = self._rotated_locations(self._selected_locations(plan, state_region, city))
        target_types = self._target_types(plan, niche=niche, high_ticket_mode=high_ticket_mode)
        templates = self._query_templates(country_key, locations, high_ticket_mode=high_ticket_mode, research_depth=research_depth)
        task_goal = max(12, min(250, int(target_verified_leads or 10) * (5 if research_depth == "deep" else 3)))
        tasks: List[SearchTaskCreate] = []
        seen_queries = set()
        template_offset = 0
        while len(tasks) < task_goal:
            added_in_cycle = 0
            for target_index, target_type in enumerate(target_types):
                for location_index, location in enumerate(locations):
                    template = templates[(template_offset + target_index + location_index) % len(templates)]
                    final_query = self._format_query(template, country, plan.tld_hint, location, target_type)
                    normalized = self._normalize_query_key(final_query)
                    if normalized in seen_queries:
                        continue
                    seen_queries.add(normalized)
                    priority = self._priority(location, target_index, template, high_ticket_mode)
                    tasks.append(
                        SearchTaskCreate(
                            run_id=run_id,
                            country=country,
                            state_region=location.state_region,
                            city=location.city,
                            area=location.area,
                            niche=niche,
                            target_type=target_type,
                            query_template=template,
                            final_query=final_query,
                            priority=priority,
                            max_attempts=3 if research_depth == "deep" else 2,
                        )
                    )
                    added_in_cycle += 1
                    if len(tasks) >= task_goal:
                        return tasks
            template_offset += 1
            if added_in_cycle == 0:
                break
        return tasks

    def create_queue(
        self,
        conn,
        *,
        country: str,
        target_verified_leads: int,
        niche: str,
        high_ticket_mode: bool = True,
        research_depth: str = "deep",
        state_region: str | None = None,
        city: str | None = None,
        run_id: int | None = None,
    ) -> Dict:
        if run_id is None:
            run_id = create_research_run(
                conn,
                run_name=f"{country} search queue",
                country=country,
                state_region=state_region,
                city=city or "",
                niche=niche,
                target_type="queued multi-target plan",
                high_ticket_mode=high_ticket_mode,
                research_depth=research_depth,
                target_verified_leads=target_verified_leads,
                status="created",
                notes="Search task queue created. No web research has run yet.",
            )
        tasks = self.plan(
            country=country,
            state_region=state_region,
            city=city,
            target_verified_leads=target_verified_leads,
            niche=niche,
            high_ticket_mode=high_ticket_mode,
            research_depth=research_depth,
            run_id=run_id,
        )
        task_ids = create_search_tasks(conn, tasks)
        return {
            "run_id": run_id,
            "tasks_created": len(task_ids),
            "tasks_planned": len(tasks),
            "tasks": [task.model_dump() for task in tasks],
        }

    def _generic_plan(self, country: str, state_region: str | None, city: str | None) -> CountryPlan:
        city_name = (city or "").strip() or "major cities"
        return CountryPlan(
            tld_hint=TLD_HINTS.get(country.lower(), ".com"),
            locations=[
                PlannerLocation(state_region, city_name, None, 80),
                PlannerLocation(state_region, city_name, "luxury district", 70),
            ],
            target_types=[
                "luxury real estate developer",
                "premium real estate brokerage",
                "property consultant",
                "new project developer",
            ],
        )

    def _rotated_locations(self, locations: Iterable[PlannerLocation]) -> List[PlannerLocation]:
        groups: Dict[str, List[PlannerLocation]] = {}
        for location in sorted(locations, key=lambda item: item.priority, reverse=True):
            key = location.state_region or location.city
            groups.setdefault(key, []).append(location)
        ordered_groups = sorted(groups.values(), key=lambda group: group[0].priority, reverse=True)
        rotated: List[PlannerLocation] = []
        for batch in zip_longest(*ordered_groups):
            for location in batch:
                if location is not None:
                    rotated.append(location)
        return rotated

    def _selected_locations(
        self,
        plan: CountryPlan,
        state_region: str | None,
        city: str | None,
    ) -> List[PlannerLocation]:
        requested_state = (state_region or "").strip().lower()
        requested_city = (city or "").strip().lower()
        if requested_city in {"", "any", "all", "all cities", "latest run"} and not requested_state:
            return list(plan.locations)

        selected: List[PlannerLocation] = []
        for location in plan.locations:
            state_matches = (
                not requested_state
                or requested_state in (location.state_region or "").lower()
                or (location.state_region or "").lower() in requested_state
            )
            city_text = " ".join(part for part in [location.area, location.city] if part).lower()
            city_matches = (
                not requested_city
                or requested_city in city_text
                or location.city.lower() in requested_city
            )
            if state_matches and city_matches:
                selected.append(location)

        if selected:
            return selected
        fallback_city = (city or "").strip() or (plan.locations[0].city if plan.locations else "major cities")
        return [PlannerLocation(state_region, fallback_city, None, 90)]

    def _target_types(self, plan: CountryPlan, *, niche: str, high_ticket_mode: bool) -> List[str]:
        target_types = list(plan.target_types)
        if niche and niche.strip().lower() not in {item.lower() for item in target_types}:
            target_types.insert(0, niche.strip())
        if high_ticket_mode:
            target_types = sorted(
                target_types,
                key=lambda item: 0 if any(term in item.lower() for term in ["luxury", "premium", "developer", "project"]) else 1,
            )
        return target_types

    def _canonical_country_key(self, country_key: str) -> str:
        aliases = {
            "usa": "united states",
            "us": "united states",
            "u.s.": "united states",
            "uae": "united arab emirates",
            "u.a.e.": "united arab emirates",
            "uk": "united kingdom",
            "great britain": "united kingdom",
        }
        return aliases.get(country_key.strip().lower(), country_key.strip().lower())

    def _query_templates(
        self,
        country_key: str,
        locations: List[PlannerLocation],
        *,
        high_ticket_mode: bool,
        research_depth: str,
    ) -> List[str]:
        templates: List[str] = []
        country_templates = COUNTRY_QUERY_TEMPLATES.get(country_key, [])
        seed_templates = self._seed_query_templates(country_key, locations, limit=4 if research_depth == "deep" else 2)
        portal_seed_templates = self._portal_seed_templates(country_key, limit=4 if research_depth == "deep" else 2)
        if high_ticket_mode:
            if country_key == "united arab emirates":
                templates.extend(SALES_ACTION_YIELD_QUERY_TEMPLATES[:4])
                templates.extend(seed_templates[:1])
                templates.extend(SALES_ACTION_YIELD_QUERY_TEMPLATES[4:6])
                templates.extend(country_templates[:6])
                templates.extend(FRESH_DISCOVERY_QUERY_TEMPLATES[:5])
                templates.extend(portal_seed_templates[:1])
                templates.extend(SALES_ACTION_YIELD_QUERY_TEMPLATES[6:])
                templates.extend(FRESH_DISCOVERY_QUERY_TEMPLATES[5:6])
                templates.extend(portal_seed_templates[1:2])
                templates.extend(seed_templates[1:2])
                templates.extend(country_templates[6:8])
            else:
                templates.extend(country_templates[:4])
                templates.extend(FRESH_DISCOVERY_QUERY_TEMPLATES[:4])
                templates.extend(portal_seed_templates[:2])
                templates.extend(seed_templates[:1])
                templates.extend(SALES_ACTION_YIELD_QUERY_TEMPLATES[:4])
                templates.extend(country_templates[4:6])
                templates.extend(seed_templates[1:2])
            templates.extend(HIGH_INTENT_QUERY_TEMPLATES)
            templates.extend(BASE_QUERY_TEMPLATES)
            templates.extend(seed_templates[2:4])
        else:
            templates.extend(BASE_QUERY_TEMPLATES)
            templates.extend(FRESH_DISCOVERY_QUERY_TEMPLATES[:3])
            templates.extend(portal_seed_templates[:1])
            templates.extend(country_templates[:4])
            templates.extend(HIGH_INTENT_QUERY_TEMPLATES[:4])
            templates.extend(seed_templates[:2])

        if research_depth == "deep":
            if country_key == "united arab emirates":
                templates.extend(country_templates[8:])
            else:
                templates.extend(country_templates[6:])
            templates.extend(FRESH_DISCOVERY_QUERY_TEMPLATES[6:])
            templates.extend(portal_seed_templates[2:])
            templates.extend(seed_templates[4:])

        return self._dedupe_templates(templates) or list(QUERY_TEMPLATES)

    def _seed_query_templates(self, country_key: str, locations: List[PlannerLocation], *, limit: int) -> List[str]:
        seeds_by_city = MARKET_SEED_BRANDS.get(country_key, {})
        if not seeds_by_city:
            return []
        seed_names: List[str] = []
        for location in locations:
            city_key = location.city.strip().lower()
            area_key = (location.area or "").strip().lower()
            for key in [area_key, city_key, "*"]:
                for seed in seeds_by_city.get(key, []):
                    if seed not in seed_names:
                        seed_names.append(seed)
                    if len(seed_names) >= limit:
                        break
                if len(seed_names) >= limit:
                    break
            if len(seed_names) >= limit:
                break
        seed_templates: List[str] = []
        for seed in seed_names:
            for template in SEED_QUERY_TEMPLATES[:2]:
                seed_templates.append(template.replace("{seed_brand}", seed))
        return seed_templates

    def _portal_seed_templates(self, country_key: str, *, limit: int) -> List[str]:
        templates = PORTAL_SEED_QUERY_TEMPLATES.get(country_key, [])
        return templates[:limit]

    def _dedupe_templates(self, templates: Iterable[str]) -> List[str]:
        result: List[str] = []
        seen = set()
        for template in templates:
            key = self._normalize_query_key(template)
            if key in seen:
                continue
            seen.add(key)
            result.append(template)
        return result

    def _normalize_query_key(self, query: str) -> str:
        lowered = query.lower().replace("&", " and ")
        lowered = re.sub(r"[\"'`.,:;|/\\()\[\]{}_-]+", " ", lowered)
        lowered = re.sub(r"\s+", " ", lowered).strip()
        return lowered

    def _format_query(
        self,
        template: str,
        country: str,
        tld_hint: str,
        location: PlannerLocation,
        target_type: str,
    ) -> str:
        city_phrase = self._city_phrase(location)
        query = template.format(
            city=location.city,
            area=location.area or "",
            city_phrase=city_phrase or location.city,
            country=country,
            state_region=location.state_region or "",
            target_type=target_type,
            company_type=target_type,
            tld_hint=tld_hint,
        )
        return " ".join(query.split())

    def _city_phrase(self, location: PlannerLocation) -> str:
        area = (location.area or "").strip()
        city = (location.city or "").strip()
        if area and city and city.lower() in area.lower():
            return area
        return " ".join(part for part in [area, city] if part).strip()

    def _priority(
        self,
        location: PlannerLocation,
        target_index: int,
        template: str,
        high_ticket_mode: bool,
    ) -> int:
        score = location.priority - target_index * 2
        template_lower = template.lower()
        if high_ticket_mode and any(term in template_lower for term in ["luxury", "premium", "developer", "off plan", "new launch"]):
            score += 5
        if "official website" in template_lower:
            score += 3
        if any(term in template_lower for term in ["contact", "inquiry", "enquiry", "register interest", "whatsapp"]):
            score += 2
        if any(
            term in template_lower
            for term in ["request callback", "book a viewing", "payment plan", "contact form", "register interest"]
        ):
            score += 4
        if any(
            term in template_lower
            for term in [
                "register your interest",
                "book an appointment",
                "our projects",
                "our developments",
                "sales gallery",
                "master community",
            ]
        ):
            score += 6
        return max(1, min(100, score))
