from __future__ import annotations

from typing import Dict, List

from app.agents.decision_maker_agent import DecisionMakerAgent
from app.agents.lead_collection_agent import LeadCollectionAgent
from app.agents.pitch_angle_agent import PitchAngleAgent
from app.agents.qualification_agent import QualificationAgent
from app.agents.website_audit_agent import WebsiteAuditAgent
from app.connectors.smart_web_search_connector import SearchResult, SmartWebSearchConnector
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.source import SourceCandidate


class SmartResearchAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.connector = SmartWebSearchConnector(guard.conn)
        connector_config = guard.connectors.get("smart_web_research")
        self.rate_limiter = RateLimiter(
            default_delay_seconds=connector_config.rate_limit_seconds if connector_config else 3.0
        )
        self.collector = LeadCollectionAgent(guard)
        self.decision_maker = DecisionMakerAgent(guard)
        self.auditor = WebsiteAuditAgent(guard)
        self.pitcher = PitchAngleAgent(guard)
        self.qualifier = QualificationAgent(guard)
        self.diagnostics: List[Dict] = []

    def discover(
        self,
        city: str,
        segment: str,
        max_leads: int,
        confirmed: bool,
        country: str = "Global",
    ) -> List[SourceCandidate]:
        connector_config = self.guard.assert_source_allowed("smart_web_research", confirmed=confirmed)
        self.diagnostics = []
        queries = self.connector.build_queries(city=city, segment=segment, country=country)
        for portal_query in self.connector.build_portal_seed_queries(
            city=city,
            segment=segment,
            country=country,
            max_queries=4,
        ):
            if portal_query not in queries:
                queries.append(portal_query)
        all_results: List[SearchResult] = []
        for query in queries:
            self.rate_limiter.wait("smart_web_research", connector_config.rate_limit_seconds)
            try:
                results = self.connector.search(query, limit=10, country=country, request_type="discovery")
                all_results.extend(results)
                self.diagnostics.append(
                    {
                        "query": query,
                        "provider": results[0].provider if results else self.connector.active_provider_name(),
                        "raw_result_count": len(results),
                        "error": "",
                    }
                )
                log_activity(
                    self.guard.conn,
                    "smart_search_query",
                    f"Search query returned {len(results)} results.",
                    source="smart_web_research",
                    metadata={"query": query, "country": country},
                )
            except Exception as exc:
                self.diagnostics.append(
                    {
                        "query": query,
                        "provider": self.connector.active_provider_name(),
                        "raw_result_count": 0,
                        "error": str(exc),
                    }
                )
                log_activity(
                    self.guard.conn,
                    "smart_search_error",
                    f"Search query failed: {exc}",
                    source="smart_web_research",
                    metadata={"query": query, "country": country},
                )
        candidates = self.connector.results_to_candidates(
            all_results,
            city=city,
            category=segment,
            max_candidates=max_leads,
            country=country,
        )
        fallback_candidates: List[SourceCandidate] = []
        if not candidates:
            fallback_candidates = self.connector.seed_candidates(
                city=city,
                country=country,
                category=segment,
                max_candidates=max_leads,
            )
            candidates = fallback_candidates
            self.diagnostics.append(
                {
                    "query": "VERIFIED_SEED_FALLBACK",
                    "provider": "verified_seed_fallback",
                    "raw_result_count": len(fallback_candidates),
                    "error": ""
                    if fallback_candidates
                    else "No verified seed fallback exists for this city/market/segment.",
                }
            )
        self.diagnostics.append(
            {
                "query": "FILTERED_OFFICIAL_WEBSITE_CANDIDATES",
                "provider": "local_filter",
                "raw_result_count": len(candidates),
                "error": "",
            }
        )
        log_activity(
            self.guard.conn,
            "smart_discovery",
            f"Smart research produced {len(candidates)} official website candidates.",
            source="smart_web_research",
            metadata={"city": city, "country": country, "segment": segment, "max_leads": max_leads},
        )
        return candidates

    def run(
        self,
        city: str,
        segment: str,
        max_leads: int,
        confirmed: bool,
        country: str = "Global",
        audit_websites: bool = True,
        enrich_public_contact: bool = True,
        research_decision_maker: bool = True,
    ) -> Dict:
        candidates = self.discover(
            city=city,
            segment=segment,
            max_leads=max_leads,
            confirmed=confirmed,
            country=country,
        )
        saved = self.collector.collect(
            candidates,
            confirmed=confirmed,
            allow_without_website=False,
            enrich_public_contact=enrich_public_contact,
        )
        for lead_id, _is_duplicate in saved:
            if research_decision_maker:
                self.decision_maker.research_lead(lead_id, confirmed=confirmed)
            if audit_websites:
                self.auditor.audit_lead(lead_id, confirmed=confirmed)
            self.pitcher.generate_for_lead(lead_id)
            self.qualifier.score_lead(lead_id)
        return {
            "candidate_count": len(candidates),
            "saved_count": len(saved),
            "lead_ids": [lead_id for lead_id, _duplicate in saved],
            "duplicates": [lead_id for lead_id, duplicate in saved if duplicate],
            "diagnostics": self.diagnostics,
            "candidate_previews": [
                {
                    "business_name": candidate.business_name,
                    "website": candidate.website,
                    "source_url": candidate.source_url,
                }
                for candidate in candidates[:10]
            ],
        }
