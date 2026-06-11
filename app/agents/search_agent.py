from __future__ import annotations

from typing import Iterable, List

from app.connectors.smart_web_search_connector import SmartWebSearchConnector
from app.core.database import get_active_run, mark_query_searched, should_skip_query
from app.core.logger import log_activity
from app.core.rate_limiter import RateLimiter
from app.core.security_guard import SecurityGuard
from app.models.global_research import CandidateURL, PlannedQuery, ResearchTarget
from app.services.brave_search_service import BraveLimitReached, BraveRateLimited, brave_cooldown_timestamp


class SearchAgent:
    """Runs public search queries and keeps candidate URLs, not final leads."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.connector = SmartWebSearchConnector(guard.conn)
        connector_config = guard.connectors.get("smart_web_research")
        self.rate_limiter = RateLimiter(
            default_delay_seconds=connector_config.rate_limit_seconds if connector_config else 3.0
        )

    def search(self, target: ResearchTarget, queries: Iterable[PlannedQuery]) -> List[CandidateURL]:
        connector_config = self.guard.assert_source_allowed("smart_web_research", confirmed=True)
        candidates: List[CandidateURL] = []
        seen = set()
        active_run = get_active_run(self.guard.conn)
        run_id = int(active_run["run_id"]) if active_run else None
        max_candidates = max(20, target.max_leads * 6)
        minimum_query_diversity = self._minimum_query_diversity(target)
        successful_queries = 0
        for planned in queries:
            skip_query, skip_reason = should_skip_query(self.guard.conn, planned.query, run_id=run_id)
            if skip_query:
                log_activity(
                    self.guard.conn,
                    "global_search_query_skipped",
                    skip_reason,
                    source="global_lead_hunter",
                    metadata={"query": planned.query, "run_id": run_id},
                )
                continue
            self.rate_limiter.wait("global_lead_hunter_search", target.rate_limit_seconds or connector_config.rate_limit_seconds)
            try:
                task_limit = 1 if str(target.research_depth or "").lower() == "fast" else 2
                results = self.connector.search(
                    planned.query,
                    limit=10,
                    country=target.country,
                    run_id=run_id,
                    request_type="discovery",
                    allow_paid_api=True,
                    task_limit_override=task_limit,
                )
            except (BraveLimitReached, BraveRateLimited) as exc:
                mark_query_searched(
                    self.guard.conn,
                    planned.query,
                    country=target.country,
                    state_region=target.state_region,
                    city=target.city,
                    niche=target.niche,
                    target_type=target.target_type,
                    run_id=run_id,
                    timeout_count=1,
                    quality_score=0,
                    cooldown_until=brave_cooldown_timestamp(hours=1),
                )
                log_activity(
                    self.guard.conn,
                    "brave_search_limited",
                    "Brave Search was skipped due to a configured limit or rate limit.",
                    source="global_lead_hunter",
                    metadata={"query": planned.query, "provider": self.connector.active_provider_name(), "reason": str(exc)},
                )
                continue
            except Exception as exc:
                mark_query_searched(
                    self.guard.conn,
                    planned.query,
                    country=target.country,
                    state_region=target.state_region,
                    city=target.city,
                    niche=target.niche,
                    target_type=target.target_type,
                    run_id=run_id,
                    timeout_count=1,
                    quality_score=0,
                )
                log_activity(
                    self.guard.conn,
                    "global_search_error",
                    f"Search query failed: {exc}",
                    source="global_lead_hunter",
                    metadata={"query": planned.query, "provider": self.connector.active_provider_name()},
                )
                continue
            mark_query_searched(
                self.guard.conn,
                planned.query,
                country=target.country,
                state_region=target.state_region,
                city=target.city,
                niche=target.niche,
                target_type=target.target_type,
                run_id=run_id,
                result_count=len(results),
            )
            log_activity(
                self.guard.conn,
                "global_search_query",
                f"Search query returned {len(results)} raw results.",
                source="global_lead_hunter",
                metadata={
                    "query": planned.query,
                    "provider": self.connector.active_provider_name(),
                    "successful_queries": successful_queries + 1,
                    "minimum_query_diversity": minimum_query_diversity,
                },
            )
            successful_queries += 1
            for result in results:
                normalized = self.connector._official_site_url(result.url)  # public filtering is centralized there
                if not normalized:
                    log_activity(
                        self.guard.conn,
                        "candidate_url_rejected",
                        "Search result skipped before verification because it is a blocked/social/listing/search URL.",
                        source="global_lead_hunter",
                        metadata={"query": planned.query, "url": result.url},
                    )
                    continue
                key = normalized.lower().rstrip("/")
                if key in seen:
                    continue
                seen.add(key)
                candidates.append(
                    CandidateURL(
                        title=result.title,
                        url=result.url,
                        snippet=result.snippet,
                        query=planned.query,
                        provider=result.provider,
                        normalized_url=normalized,
                    )
                )
                log_activity(
                    self.guard.conn,
                    "candidate_url_found",
                    "Candidate URL queued for official website verification.",
                    source="global_lead_hunter",
                    metadata={"query": planned.query, "url": result.url, "normalized_url": normalized},
                )
                if len(candidates) >= max_candidates and successful_queries >= minimum_query_diversity:
                    return candidates
        return candidates

    def _minimum_query_diversity(self, target: ResearchTarget) -> int:
        """Avoid stopping after one duplicate-heavy query fills the raw candidate buffer."""
        max_queries = max(1, int(target.max_search_queries or 1))
        if str(target.research_depth or "").lower() == "fast":
            return min(max_queries, 2)
        target_leads = max(1, int(target.max_leads or 1))
        return min(max_queries, max(4, min(8, (target_leads + 1) // 2)))
