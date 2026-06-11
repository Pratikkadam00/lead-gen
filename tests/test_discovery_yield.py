from __future__ import annotations

from urllib.parse import urlparse

from app.agents.global_lead_hunter_agent import GlobalLeadHunterAgent
from app.agents.query_planning_agent import QueryPlanningAgent
from app.agents.search_agent import SearchAgent
from app.connectors.smart_web_search_connector import SearchResult
from app.core.database import get_full_lead_records, get_lead
from app.core.security_guard import SecurityGuard
from app.models.global_research import CandidateURL, ContactDiscoveryResult, OfficialWebsiteVerification, PlannedQuery, QualityDecision, ResearchTarget, ValidationResult
from app.agents.export_agent import ExportAgent
from scripts.provider_smoke_test import _smoke_query_plan
from tests.backend_test_utils import insert_lead, make_run


class FakeHighVolumeConnector:
    def __init__(self):
        self.calls = []

    def search(self, query, **kwargs):
        self.calls.append(query)
        index = len(self.calls)
        return [
            SearchResult(
                title=f"Dubai developer {index}-{item}",
                url=f"https://yield{index}-{item}.example",
                snippet="real estate developer contact",
                provider="fake",
                query=query,
            )
            for item in range(12)
        ]

    def active_provider_name(self):
        return "fake"

    def _official_site_url(self, url):
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else None


def test_search_agent_keeps_query_diversity_before_candidate_cap(temp_db):
    make_run(temp_db, status="running")
    agent = SearchAgent(SecurityGuard(conn=temp_db))
    fake = FakeHighVolumeConnector()
    agent.connector = fake
    agent.rate_limiter.wait = lambda *_args, **_kwargs: None
    target = ResearchTarget(
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_leads=10,
        max_search_queries=5,
        research_depth="deep",
        rate_limit_seconds=0,
    )
    queries = [PlannedQuery(query=f"Dubai high-yield query {index}", intent="test") for index in range(8)]

    candidates = agent.search(target, queries)

    assert len(fake.calls) == 5
    assert len(candidates) >= 50


def test_query_planner_front_loads_lead_capture_queries_for_uae():
    target = ResearchTarget(
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=12,
        research_depth="deep",
        high_ticket_mode=True,
    )
    queries = [item.query.lower() for item in QueryPlanningAgent().plan(target)]
    joined_first_queries = " | ".join(queries[:10])

    assert "register interest" in joined_first_queries
    assert "request callback" in joined_first_queries or "book a viewing" in joined_first_queries
    assert "-site:bayut.com" in joined_first_queries or "site:.ae" in joined_first_queries


def test_query_planner_includes_sales_action_intent_queries_for_uae():
    target = ResearchTarget(
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=15,
        research_depth="deep",
        high_ticket_mode=True,
    )
    queries = [item.query.lower() for item in QueryPlanningAgent().plan(target)]
    joined_first_queries = " | ".join(queries[:12])

    assert any(term in joined_first_queries for term in ["our projects", "sales gallery", "register your interest"])
    assert any(term in joined_first_queries for term in ["book an appointment", "request callback", "contact us"])


def test_provider_smoke_plan_can_use_full_request_budget():
    target = ResearchTarget(
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=25,
        research_depth="deep",
        high_ticket_mode=True,
    )
    queries = _smoke_query_plan(target, 25)

    assert len(queries) >= 12
    assert any("register interest" in item.query.lower() for item in queries)
    assert any("-site:bayut.com" in item.query.lower() or "site:.ae" in item.query.lower() for item in queries)


def test_provider_smoke_plan_front_loads_sales_action_yield_queries():
    target = ResearchTarget(
        country="United Arab Emirates",
        city="Dubai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=25,
        research_depth="deep",
        high_ticket_mode=True,
    )
    first_queries = [item.query.lower() for item in _smoke_query_plan(target, 25)[:8]]
    joined = " | ".join(first_queries)

    assert "register your interest" in joined
    assert "book an appointment" in joined
    assert "our projects" in joined
    assert "sales gallery" in joined
    assert all("bayut.com" in query or "propertyfinder.ae" in query for query in first_queries[:8])


def test_provider_smoke_plan_uses_india_terms_not_dubai_fallback():
    target = ResearchTarget(
        country="India",
        city="Mumbai",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=12,
        research_depth="deep",
        high_ticket_mode=True,
    )
    queries = [item.query.lower() for item in _smoke_query_plan(target, 12)]
    joined = " | ".join(queries[:8])

    assert "mumbai" in joined
    assert "rera" in joined or "new launch" in joined
    assert "dubai" not in joined
    assert "bayut.com" not in joined
    assert "propertyfinder.ae" not in joined


def test_provider_smoke_plan_uses_us_and_uk_local_terms():
    us_target = ResearchTarget(
        country="United States",
        city="New York",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=10,
        research_depth="deep",
        high_ticket_mode=True,
    )
    uk_target = ResearchTarget(
        country="United Kingdom",
        city="London",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=10,
        research_depth="deep",
        high_ticket_mode=True,
    )

    us_queries = " | ".join(item.query.lower() for item in _smoke_query_plan(us_target, 8))
    uk_queries = " | ".join(item.query.lower() for item in _smoke_query_plan(uk_target, 8))

    assert "new construction" in us_queries or "sales office" in us_queries
    assert "dubai" not in us_queries
    assert "estate agents" in uk_queries or "new homes" in uk_queries
    assert "dubai" not in uk_queries


def test_query_planner_has_canada_and_australia_profiles():
    canada = ResearchTarget(
        country="Canada",
        city="Toronto",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=10,
        research_depth="deep",
        high_ticket_mode=True,
    )
    australia = ResearchTarget(
        country="Australia",
        city="Sydney",
        niche="real estate",
        target_type="developer / premium brokerage",
        max_search_queries=10,
        research_depth="deep",
        high_ticket_mode=True,
    )

    canada_queries = " | ".join(item.query.lower() for item in QueryPlanningAgent().plan(canada))
    australia_queries = " | ".join(item.query.lower() for item in QueryPlanningAgent().plan(australia))

    assert "pre-construction" in canada_queries or "new homes" in canada_queries
    assert "site:.ca" in canada_queries
    assert "display suite" in australia_queries or "new apartments" in australia_queries
    assert "site:.com.au" in australia_queries


def test_global_hunter_continues_until_sales_action_ready_target(temp_db):
    class FakeSearchAgent:
        def search(self, *_args, **_kwargs):
            return [
                CandidateURL(title="Lead", url="https://generic-keyword.example", provider="test"),
                CandidateURL(title="Yield Ready Developments", url="https://yieldready.example", provider="test"),
            ]

    class FakeVerifier:
        def verify(self, candidate, target, confirmed=True):
            if "generic-keyword" in candidate.url:
                return OfficialWebsiteVerification(
                    url=candidate.url,
                    official_website="https://generic-keyword.example",
                    company_name="Lead",
                    clean_company_name="Lead",
                    raw_company_title="Lead",
                    company_name_confidence_score=30,
                    business_entity_type="Real estate developer",
                    target_match_status="Exact fit",
                    title="Lead",
                    confidence_score=85,
                    real_estate_relevance_score=82,
                    location_match=True,
                    has_valid_website=True,
                    has_contact_signal=True,
                    html="<html><body>our projects register your interest contact us</body></html>",
                )
            return OfficialWebsiteVerification(
                url=candidate.url,
                official_website="https://yieldready.example",
                company_name="Yield Ready Developments",
                clean_company_name="Yield Ready Developments",
                raw_company_title="Yield Ready Developments | Our Projects",
                company_name_confidence_score=92,
                business_entity_type="Real estate developer",
                target_match_status="Exact fit",
                title="Yield Ready Developments | Our Projects",
                confidence_score=88,
                real_estate_relevance_score=84,
                location_match=True,
                has_valid_website=True,
                has_contact_signal=True,
                html="<html><body>our projects register your interest contact us</body></html>",
            )

    class FakeContactDiscovery:
        def discover(self, website, *_args, **_kwargs):
            domain = website.replace("https://", "")
            return ContactDiscoveryResult(
                public_email=f"sales@{domain}",
                email_status="sales_contact",
                email_contact_intent="sales_contact",
                email_source_url=f"{website}/contact",
                email_confidence_score=95,
                email_verification_status="deliverable",
                email_verification_checked_at="2026-05-17T00:00:00+00:00",
                email_verification_notes="Mailbox accepted the address during SMTP verification.",
                email_verification_mx_host=f"mx.{domain}",
                best_contact_path=f"sales@{domain}",
                best_contact_path_type="email",
                best_contact_path_quality="strong",
                best_contact_source_url=f"{website}/contact",
                contact_path=f"sales@{domain}",
                contact_path_type="email",
                contact_path_quality="strong",
                source_urls=[f"{website}/contact"],
            )

    class FakeValidator:
        def validate(self, *_args, **_kwargs):
            return ValidationResult(
                validation_status="verified",
                validation_sources_count=2,
                validation_sources=["official website", "contact page"],
                confidence_score=90,
                company_appears_active=True,
            )

    class FakeQuality:
        def decide(self, *_args, **_kwargs):
            return QualityDecision(passed=True, reasons=["Passed quality gate."])

    class Noop:
        def research_lead(self, *_args, **_kwargs):
            return None

        def enrich_lead(self, *_args, **_kwargs):
            return {}

        def generate_for_lead(self, *_args, **_kwargs):
            return {}

    agent = GlobalLeadHunterAgent(SecurityGuard(temp_db))
    agent.query_planner.plan = lambda _target: [PlannedQuery(query="test", intent="test")]
    agent.search_agent = FakeSearchAgent()
    agent.verifier = FakeVerifier()
    agent.contact_discovery = FakeContactDiscovery()
    agent.validator = FakeValidator()
    agent.quality_filter = FakeQuality()
    agent.decision_maker = Noop()
    agent.social_enrichment = Noop()
    agent.pitcher = Noop()
    agent.account_intelligence = Noop()

    result = agent.run(
        ResearchTarget(
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer / premium brokerage",
            max_leads=1,
            max_search_queries=1,
            research_depth="fast",
            rate_limit_seconds=0,
            max_runtime_seconds=60,
        )
    )

    assert len(result["lead_ids"]) == 2
    assert result["sales_action_ready_count"] == 1
    export_agent = ExportAgent(SecurityGuard(temp_db))
    records = get_full_lead_records(temp_db, lead_ids=result["lead_ids"])
    statuses = [
        export_agent._passes_final_export_quality_check(
            record,
            run_context={"country": "United Arab Emirates", "city": "Dubai", "run_id": result["run_id"]},
        )[0]
        for record in records
    ]
    assert statuses.count(True) == 1


def test_global_hunter_reuses_fresh_sales_action_ready_canonical_without_reprocessing(temp_db):
    previous_run_id = make_run(temp_db, status="completed")
    lead_id = insert_lead(
        temp_db,
        run_id=previous_run_id,
        domain="freshreuse.example",
        name="Fresh Reuse Developments",
        target_type="developer / premium brokerage",
    )

    class FakeSearchAgent:
        def search(self, *_args, **_kwargs):
            return [CandidateURL(title="Fresh Reuse Developments", url="https://freshreuse.example", provider="test")]

    class VerifierShouldNotRun:
        def verify(self, *_args, **_kwargs):
            raise AssertionError("Fresh Sales Action-ready canonical lead should be reused without reprocessing.")

    agent = GlobalLeadHunterAgent(SecurityGuard(temp_db))
    agent.query_planner.plan = lambda _target: [PlannedQuery(query="test", intent="test")]
    agent.search_agent = FakeSearchAgent()
    agent.verifier = VerifierShouldNotRun()

    result = agent.run(
        ResearchTarget(
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer / premium brokerage",
            max_leads=1,
            max_search_queries=1,
            research_depth="fast",
            rate_limit_seconds=0,
            max_runtime_seconds=60,
        )
    )
    updated = get_lead(temp_db, lead_id)

    assert result["sales_action_ready_count"] == 1
    assert result["lead_ids"] == []
    assert any(item.get("result_status") == "existing_record_reused" for item in result["diagnostics"])
    assert int(updated["last_seen_run_id"]) == int(result["run_id"])
