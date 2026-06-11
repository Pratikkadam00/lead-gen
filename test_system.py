from __future__ import annotations

import py_compile
import csv
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
import app.services.export_service as export_service_module

from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.agents.contact_discovery_agent import ContactDiscoveryAgent
from app.agents.country_research_planner import CountryResearchPlanner
from app.agents.export_agent import ExportAgent
from app.agents.official_website_verification_agent import OfficialWebsiteVerificationAgent
from app.agents.query_planning_agent import QueryPlanningAgent
from app.agents.review_agent import HumanReviewAgent
from app.agents.search_agent import SearchAgent
from app.agents.social_enrichment_agent import SocialEnrichmentAgent
from app.core.database import (
    assign_lead_to_run,
    calculate_search_task_quality_score,
    complete_research_run,
    create_search_task,
    create_search_tasks,
    create_research_run,
    get_active_run,
    get_domain_memory,
    get_full_lead_records,
    get_leads_for_export,
    get_lead,
    get_next_search_task,
    get_query_memory,
    get_reusable_existing_lead_for_domain,
    get_run_checkpoint,
    get_run_item_state,
    get_run_progress,
    get_api_usage_summary,
    get_research_run,
    get_scheduler_progress,
    get_scheduler_state,
    init_db,
    insert_or_update_lead,
    list_evidence_records,
    list_search_tasks,
    list_trigger_records,
    list_api_usage,
    mark_domain_visited,
    mark_query_searched,
    mark_run_item_state,
    pause_run,
    record_api_usage,
    resume_run,
    save_review,
    save_run_checkpoint,
    should_skip_domain,
    should_skip_query,
    should_skip_run_item,
    stop_run,
    update_search_task,
    update_lead_fields,
    update_research_run_progress,
    update_scheduler_settings,
)
from app.core.dedupe import normalize_domain
from app.connectors.smart_web_search_connector import SearchResult
from app.core.security_guard import RobotsDecision, SecurityGuard
from app.models.global_research import CandidateURL, ContactDiscoveryResult, OfficialWebsiteVerification, ResearchTarget, ValidationResult
from app.models.audit import WebsiteAuditResult
from app.models.lead import LeadCreate, LeadStatus
from app.services.autonomous_research_runner import AutonomousResearchRunner, RunnerLimits
from app.services.brave_search_service import (
    BraveLimitReached,
    BraveRateLimited,
    BraveSearchError,
    BraveSearchService,
    mask_brave_api_key,
)
from app.services.research_scheduler import ResearchScheduler
from app.services.account_intelligence_service import AccountIntelligenceService
from app.services.ceo_report_service import CeoReportService
from app.services.discovery_health_service import get_discovery_source_health
from app.services.export_service import (
    ExportService,
    SALES_ACTION_COLUMNS,
    build_plain_sales_rows,
    contact_trust_level,
    contact_trust_reason,
    plain_contact_quality,
    plain_validation_status,
)
from app.services.lead_yield_report_service import export_lead_yield_report, generate_lead_yield_report
from app.services.memory_service import (
    clear_memory_cooldown,
    get_memory_snapshot,
    set_lead_archive_status,
    set_lead_do_not_export_status,
)
from app.services.run_visibility_service import (
    EXPORT_SCOPE_EXPLANATIONS,
    EXPORT_SCOPE_LABELS,
    RUN_SAVED_NEXT_ACTION,
    build_current_run_summary,
    build_export_preview_summary,
    build_run_export_filename,
    build_run_saved_confirmation,
    candidate_records_for_export_scope,
    filter_records_by_run,
    freshness_label,
    records_for_run,
    resolve_run_selection,
)
from app.services.system_check_service import run_system_check
from app.services.lead_validation_service import (
    assess_contact_path,
    build_contact_review_note,
    classify_business_entity_type,
    classify_email_contact_intent,
    classify_target_match_status,
    clean_company_name,
    domain_brand_fallback,
    extract_best_phone,
    extract_company_name,
    extract_decision_maker,
    is_generic_company_name,
    normalized_company_name,
    select_best_contact_path,
)
from app.services.scoring_service import ScoringService
from app.services.social_enrichment_service import SocialEnrichmentService
from scripts.live_acceptance_test import AcceptanceConfig, run_live_acceptance_test
from scripts.provider_smoke_test import _status_for_usable_count


GOOD_DEVELOPER_HTML = """
<html>
<head><title>Aurum Heights Developments - Luxury Real Estate Developer Dubai</title></head>
<body>
  <nav><a href="/about">About</a><a href="/projects">Projects</a><a href="/contact">Contact</a></nav>
  <h1>Aurum Heights Developments</h1>
  <p>Luxury real estate developer in Dubai with premium residences, villas, and new project launches.</p>
  <form action="/enquiry"><input name="email"><input name="phone"></form>
  <a href="mailto:sales@aurumheights.example">sales@aurumheights.example</a>
  <a href="https://wa.me/971501112222">WhatsApp sales</a>
  <a href="https://www.linkedin.com/company/aurum-heights">LinkedIn</a>
  <address>Downtown Dubai, UAE</address>
</body>
</html>
"""

BROKERAGE_HTML = """
<html>
<head><title>PrimeEstate Signature Realty - Premium Brokerage Dubai</title></head>
<body>
  <a href="/contact-us">Contact us</a><a href="/team">Team</a>
  <h1>Premium real estate brokerage in Dubai</h1>
  <p>Luxury properties, penthouses, villas, and project sales.</p>
  <p>Call +971 4 555 1000</p>
</body>
</html>
"""

RANDOM_BLOG_HTML = """
<html><head><title>Top 10 real estate websites</title></head>
<body><article>Blog list of the best real estate companies and portals.</article></body></html>
"""

CONTACT_FORM_ONLY_HTML = """
<html><head><title>Form Only Estates - Dubai Property Developer</title></head>
<body>
  <a href="/about">About</a><a href="/contact">Contact</a>
  <p>Real estate developer in Dubai with luxury residences.</p>
  <form action="/contact"><input name="name"><input name="phone"></form>
</body></html>
"""

BLOG_DECISION_MAKER_HTML = """
<html><head><title>From Our Blog</title></head>
<body><h1>Market Update 12 May 2026</h1>
<p>Founder Insights: How Dubai property prices moved in 2026.</p></body></html>
"""

GENERIC_CITY_TITLE_HTML = """
<html><head><title>Dubai</title></head>
<body><h1>Luxury Real Estate Developer</h1><p>Contact us for property news.</p></body></html>
"""

SEARCH_PAGE_HTML = """
<html><head><title>Search</title></head>
<body><form action="/search"><input name="q"></form></body></html>
"""

NEWSLETTER_HTML = """
<html><head><title>Newsletter</title></head>
<body><form action="/newsletter/subscribe"><input name="email"></form></body></html>
"""

CRM_FORM_HTML = """
<html><head><title>CRM Form</title></head>
<body><form action="https://crm.example/forms/project-lead"><input name="phone"></form></body></html>
"""

PHONE_HTML = """
<html><head><title>Phone</title></head>
<body><a href="tel:+97145551000">Call sales</a></body></html>
"""

WHATSAPP_HTML = """
<html><head><title>WhatsApp</title></head>
<body><a href="https://wa.me/971501112222">WhatsApp sales</a></body></html>
"""

SOCIAL_HTML = """
<html><head><title>Aurum Heights</title></head>
<body>
  <footer>
    <a href="https://www.linkedin.com/company/aurum-heights">LinkedIn</a>
    <a href="https://www.instagram.com/aurumheights">Instagram</a>
    <a href="https://www.facebook.com/aurumheights">Facebook</a>
  </footer>
  <a href="/team">Leadership</a>
</body></html>
"""

SOCIAL_TEAM_HTML = """
<html><head><title>Aurum Heights Team</title></head>
<body>
  <h1>Leadership</h1>
  <p>Riya Sharma, CEO of Aurum Heights Developments</p>
</body></html>
"""

RETRY_HOME_HTML = """
<html><head><title>Retry Estates</title></head>
<body><p>Luxury real estate developer in Dubai.</p></body></html>
"""

RETRY_REGISTER_HTML = """
<html><head><title>Register Interest</title></head>
<body><form action="/register-interest"><input name="name"><input name="phone"></form></body></html>
"""


def make_guard(db_path: Path) -> SecurityGuard:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    init_db(conn)
    guard = SecurityGuard(conn=conn)
    for connector in guard.connectors.values():
        connector.rate_limit_seconds = 0
    guard.check_robots_txt = lambda url: RobotsDecision(True, f"{url.rstrip('/')}/robots.txt", "test allowed")
    return guard


class MockSearchConnector:
    def __init__(self, results_by_query: dict[str, list[str]], failures: set[str] | None = None):
        self.results_by_query = results_by_query
        self.failures = failures or set()
        self.calls: list[str] = []

    def search(self, query: str, limit: int = 10, country: str = "Global", **kwargs):
        self.calls.append(query)
        if query in self.failures:
            raise TimeoutError("mock search timeout")
        return [
            SearchResult(
                title=urlparse(url).netloc.replace("www.", "").split(".")[0].title(),
                url=url,
                snippet="Luxury real estate developer contact",
                query=query,
                provider="mock",
            )
            for url in self.results_by_query.get(query, [])[:limit]
        ]

    def _official_site_url(self, url: str) -> str | None:
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return None
        return f"{parsed.scheme}://{parsed.netloc.replace('www.', '')}"

    def active_provider_name(self) -> str:
        return "mock"


class MockSchedulerRunner:
    def __init__(self, guard: SecurityGuard, limits: RunnerLimits):
        self.guard = guard
        self.limits = limits

    def run_autonomous_research(self, run_id: int, confirmed: bool = True):
        task = get_next_search_task(self.guard.conn, run_id)
        if not task:
            save_run_checkpoint(self.guard.conn, run_id, last_error_summary="No pending tasks remain.")
            return {"run_id": run_id, "status": "completed", "stop_reason": "No pending tasks remain."}
        item_key = f"scheduler-item-{task['task_id']}.example"
        mark_run_item_state(
            self.guard.conn,
            run_id,
            item_key,
            task_id=int(task["task_id"]),
            normalized_domain=item_key,
            source_url=f"https://{item_key}",
            status="completed",
        )
        update_search_task(
            self.guard.conn,
            int(task["task_id"]),
            status="completed",
            leads_found=1,
            verified_leads_found=1,
        )
        save_run_checkpoint(
            self.guard.conn,
            run_id,
            last_completed_task_id=int(task["task_id"]),
            last_completed_item_key=item_key,
            tasks_completed=1,
            items_processed=1,
            new_records_created=1,
        )
        return {"run_id": run_id, "status": "completed", "stop_reason": "Mock session completed."}


class MockLiveAcceptanceRunner:
    def __init__(self, guard: SecurityGuard, limits: RunnerLimits):
        self.guard = guard
        self.limits = limits

    def run_autonomous_research(self, run_id: int, confirmed: bool = True):
        task = get_next_search_task(self.guard.conn, run_id)
        task_id = int(task["task_id"]) if task else None
        if task_id:
            update_search_task(
                self.guard.conn,
                task_id,
                status="completed",
                leads_found=4,
                verified_leads_found=1,
                duplicate_count=1,
                rejected_count=1,
            )

        old_run_id = create_research_run(
            self.guard.conn,
            run_name="mock live old run",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            status="completed",
        )
        self._make_export_ready_lead("Old Live Estates", "oldlive.example", old_run_id)
        good_id = self._make_export_ready_lead("Live Acceptance Estates", "liveacceptance.example", run_id)
        self._make_export_ready_lead(
            "Already Exported Live Estates",
            "alreadyexportedlive.example",
            run_id,
            export_status="exported",
            updated_since_last_export=False,
            last_exported_at="2026-05-01T00:00:00+00:00",
            export_count=1,
        )
        self._make_export_ready_lead(
            "Rejected Live Estates",
            "rejectedlive.example",
            run_id,
            status=LeadStatus.REJECTED,
            rejection_type="system_rejected",
            rejection_reason="Mock rejected record.",
        )
        self._make_export_ready_lead(
            "Duplicate Child Live Estates",
            "duplicatechildlive.example",
            run_id,
            is_duplicate_of=good_id,
            not_duplicate=False,
        )

        if task_id:
            for item_key, status, lead_id in [
                ("liveacceptance.example", "completed", good_id),
                ("alreadyexportedlive.example", "skipped_duplicate", None),
                ("rejectedlive.example", "skipped_low_quality", None),
                ("duplicatechildlive.example", "skipped_duplicate", None),
            ]:
                mark_run_item_state(
                    self.guard.conn,
                    run_id,
                    item_key,
                    task_id=task_id,
                    normalized_domain=item_key,
                    source_url=f"https://{item_key}",
                    status=status,
                    lead_id=lead_id,
                )

        update_research_run_progress(
            self.guard.conn,
            run_id,
            tasks_completed=1,
            items_processed=4,
            new_records_created=2,
            existing_records_updated=1,
            duplicate_records_skipped=2,
            duplicates_skipped=2,
            rejected_count=1,
            verified_leads_found=1,
            strong_leads_found=1,
        )
        save_run_checkpoint(
            self.guard.conn,
            run_id,
            tasks_completed=1,
            items_processed=4,
            new_records_created=2,
            existing_records_updated=1,
            duplicate_records_skipped=2,
            last_completed_task_id=task_id,
        )
        complete_research_run(self.guard.conn, run_id, status="completed", notes="Mock live acceptance completed.")
        return {
            "run_id": run_id,
            "status": "completed",
            "stop_reason": "Mock live acceptance completed.",
            "progress": {"items_processed": 4, "new_records_created": 2},
        }

    def _make_export_ready_lead(self, name: str, domain: str, run_id: int, **overrides) -> int:
        phone_tail = str(sum(ord(ch) for ch in domain) % 9000 + 1000)
        data = {
            "business_name": name,
            "company_name": f"{name} | Luxury Real Estate Developer Dubai",
            "clean_company_name": name,
            "raw_company_title": f"{name} | Luxury Real Estate Developer Dubai",
            "company_name_confidence_score": 92,
            "category": "luxury real estate developer",
            "business_category": "luxury real estate developer",
            "business_entity_type": "Real estate developer",
            "target_match_status": "Exact fit",
            "target_type": "developer / premium brokerage",
            "website": f"https://{domain}",
            "official_website": f"https://{domain}",
            "official_website_confidence_score": 92,
            "country": "United Arab Emirates",
            "city": "Dubai",
            "contact_form_url": f"https://{domain}/contact",
            "public_email": f"sales@{domain}",
            "email_status": "found",
            "email_source_url": f"https://{domain}/contact",
            "email_confidence_score": 95,
            "email_contact_intent": "sales_contact",
            "public_phone": f"+971 4 555 {phone_tail}",
            "phone_status": "valid",
            "phone_source_url": f"https://{domain}/contact",
            "phone_confidence_score": 95,
            "best_contact_path": f"sales@{domain}",
            "best_contact_path_type": "email",
            "best_contact_path_quality": "strong",
            "best_contact_source_url": f"https://{domain}/contact",
            "contact_path": f"sales@{domain}",
            "contact_path_type": "email",
            "contact_path_quality": "strong",
            "validation_status": "verified",
            "validation_sources": [f"https://{domain}", f"https://{domain}/contact"],
            "validation_sources_count": 2,
            "confidence_score": 92,
            "real_estate_relevance_score": 92,
            "high_ticket_score": 90,
            "icp_fit_score": 88,
            "lead_tier": "Tier 1: Contact immediately",
            "lead_capture_gap": "Public inquiry path is visible, but appointment routing is not clearly shown.",
            "pitch_angle": "Improve speed-to-lead and appointment routing for project inquiries.",
            "suggested_first_message": (
                f"Hey {name} team, I was reviewing your public property inquiry journey and thought "
                "there may be an opportunity to improve speed-to-lead and appointment routing."
            ),
            "account_brief": (
                f"{name} is a Dubai real estate developer with owned projects, our developments, "
                "public project inquiry paths, and appointment-routing review notes."
            ),
            "safe_summary": "Public inquiry journey was reviewed from public business information.",
            "effort_level_reached": 5,
            "processing_completion_status": "complete",
            "location_match": True,
            "not_duplicate": True,
            "not_aggregator_only": True,
            "status": LeadStatus.APPROVED,
            "first_seen_run_id": run_id,
            "last_seen_run_id": run_id,
            "current_run_id": run_id,
        }
        data.update(overrides)
        lead_id, _ = insert_or_update_lead(self.guard.conn, LeadCreate(**data))
        return lead_id


class MockVerifier:
    def __init__(self):
        self.calls: list[str] = []

    def verify(self, candidate: CandidateURL, target: ResearchTarget, confirmed: bool = True, html: str | None = None):
        domain = urlparse(candidate.normalized_url or candidate.url).netloc.replace("www.", "")
        self.calls.append(domain)
        if "timeout" in domain:
            raise TimeoutError("mock website timeout")
        rejected = "weak" in domain
        confidence = 65 if "medium" in domain else (30 if rejected else 90)
        relevance = 65 if "medium" in domain else (30 if rejected else 90)
        return OfficialWebsiteVerification(
            url=candidate.normalized_url or candidate.url,
            official_website=candidate.normalized_url or candidate.url,
            company_name=domain.split(".")[0].replace("-", " ").title(),
            clean_company_name=domain.split(".")[0].replace("-", " ").title(),
            raw_company_title=domain,
            company_name_confidence_score=90,
            title=domain,
            confidence_score=confidence,
            real_estate_relevance_score=relevance,
            location_match=True,
            has_valid_website=not rejected,
            has_contact_signal=not rejected,
            aggregator_only=False,
            rejected=rejected,
            rejection_reason="mock weak website" if rejected else None,
            reasons=["Real estate developer", "premium project", "contact signal"],
            html=GOOD_DEVELOPER_HTML,
        )


class MockContactDiscovery:
    def __init__(self):
        self.calls: list[str] = []

    def discover(
        self,
        official_website: str,
        target: ResearchTarget,
        company_name: str = "",
        homepage_html: str | None = None,
        confirmed: bool = True,
        run_secondary_search: bool = False,
    ):
        domain = urlparse(official_website).netloc.replace("www.", "")
        self.calls.append(domain)
        if "nocontact" in domain:
            return ContactDiscoveryResult(email_status="not_found_publicly", pages_checked=[official_website])
        return ContactDiscoveryResult(
            public_email=f"sales@{domain}",
            email_status="found",
            email_contact_intent="sales_contact",
            email_source_url=f"{official_website.rstrip('/')}/contact",
            email_confidence_score=95,
            contact_form_url=f"{official_website.rstrip('/')}/contact",
            best_contact_path=f"sales@{domain}",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            best_contact_source_url=f"{official_website.rstrip('/')}/contact",
            contact_path=f"sales@{domain}",
            contact_path_type="email",
            contact_path_quality="strong",
            pages_checked=[official_website, f"{official_website.rstrip('/')}/contact"],
            source_urls=[official_website, f"{official_website.rstrip('/')}/contact"],
        )


class MockValidator:
    def validate(self, verification, contact, target, source_url: str = ""):
        good = bool(contact.best_contact_path)
        return ValidationResult(
            validation_status="verified" if good else "weak",
            validation_sources_count=2 if good else 1,
            validation_sources=[verification.official_website, source_url] if source_url else [verification.official_website],
            validation_notes="mock validation",
            confidence_score=85 if good else 40,
            company_appears_active=True,
        )


class MockAuditService:
    def __init__(self, fail_once: bool = False):
        self.calls: list[str] = []
        self.fail_once = fail_once
        self.failed = False

    def audit(self, website: str, confirmed: bool = True):
        self.calls.append(website)
        if self.fail_once and not self.failed:
            self.failed = True
            raise RuntimeError("browser crash: target closed")
        return WebsiteAuditResult(
            website=website,
            load_status="completed",
            has_contact_form=True,
            has_projects=True,
            premium_brand_signal=True,
            lead_capture_gap="No visible appointment booking.",
            summary="Mock audit completed.",
        )


class NoopSocialEnrichment:
    def __init__(self):
        self.calls: list[int] = []

    def enrich_lead(self, lead_id: int, confirmed: bool = True, use_search: bool = True):
        self.calls.append(lead_id)
        return {"social_enrichment_status": "not_found"}


class NoopAccountIntelligence:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.calls: list[int] = []

    def generate_for_lead(self, lead_id: int, html: str = ""):
        self.calls.append(lead_id)
        update_lead_fields(
            self.guard.conn,
            lead_id,
            {
                "account_brief": "Mock account brief.",
                "best_offer_match": "60-second lead response system",
                "first_outreach_message": "Safe public company presence message.",
            },
        )
        return {"lead_tier": "Tier 1: Contact immediately"}


def make_autonomous_runner(
    guard: SecurityGuard,
    results_by_query: dict[str, list[str]],
    failures: set[str] | None = None,
    verifier: MockVerifier | None = None,
    contact_discovery: MockContactDiscovery | None = None,
    audit_service: MockAuditService | None = None,
    social_enrichment: NoopSocialEnrichment | None = None,
    account_intelligence: NoopAccountIntelligence | None = None,
):
    return AutonomousResearchRunner(
        guard,
        search_connector=MockSearchConnector(results_by_query, failures=failures),
        verifier=verifier or MockVerifier(),
        contact_discovery=contact_discovery or MockContactDiscovery(),
        validator=MockValidator(),
        audit_service=audit_service or MockAuditService(),
        social_enrichment=social_enrichment or NoopSocialEnrichment(),
        account_intelligence=account_intelligence or NoopAccountIntelligence(guard),
        limits=RunnerLimits(
            target_verified_leads=10,
            max_search_queries=20,
            max_pages_total=100,
            max_runtime_minutes=10,
            max_consecutive_errors=3,
            max_retries_per_task=2,
            delay_between_searches_seconds=0,
            delay_between_website_visits_seconds=0,
            delay_between_tasks_seconds=0,
            delay_between_items_seconds=0,
            max_searches_per_hour=1000,
            max_domains_per_hour=1000,
            max_pages_per_domain=20,
        ),
    )


def create_runner_run(
    conn: sqlite3.Connection,
    name: str,
    *,
    target_verified_leads: int = 2,
    max_runtime_minutes: float = 10,
    max_search_queries: int = 20,
) -> int:
    return create_research_run(
        conn,
        run_name=name,
        country="United Arab Emirates",
        city="Dubai",
        niche="luxury real estate developer",
        target_type="developer",
        high_ticket_mode=True,
        research_depth="deep",
        target_verified_leads=target_verified_leads,
        max_search_queries=max_search_queries,
        max_pages_total=100,
        max_runtime_minutes=max_runtime_minutes,
        status="created",
    )


class FakeBraveResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {"web": {"results": []}}

    def json(self) -> dict:
        return self._payload


class FakeBraveClient:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload: dict | None = None,
        timeout: bool = False,
    ):
        self.status_code = status_code
        self.payload = payload or {
            "web": {
                "results": [
                    {
                        "title": "Aurum Heights Developments",
                        "url": "https://aurumheights.example",
                        "description": "Luxury real estate developer in Dubai.",
                    },
                    {
                        "title": "Aurum Heights Duplicate",
                        "url": "https://aurumheights.example",
                        "description": "Duplicate result should be normalized away.",
                    },
                ]
            }
        }
        self.timeout = timeout
        self.calls = 0
        self.seen_headers: list[dict] = []

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None):
        self.calls += 1
        self.seen_headers.append(dict(headers or {}))
        if self.timeout:
            raise httpx.TimeoutException("simulated timeout")
        return FakeBraveResponse(self.status_code, self.payload)


def run() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        guard = make_guard(tmp_path / "test.db")
        target = ResearchTarget(
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developers",
            target_type="developer / premium brokerage",
            high_ticket_mode=True,
            max_search_queries=8,
            max_pages_per_website=5,
            rate_limit_seconds=0,
        )

        no_api_health = get_discovery_source_health(
            env={
                "ENABLE_PUBLIC_SEARCH_FALLBACK": "true",
                "BING_SEARCH_API_KEY": "",
                "BRAVE_SEARCH_API_KEY": "",
            }
        )
        assert no_api_health["estimated_discovery_quality"] in {"low", "medium"}
        assert no_api_health["has_search_api_key"] is False
        assert "no search api is configured" in no_api_health["warning_message"].lower()
        api_health = get_discovery_source_health(
            env={
                "ENABLE_PUBLIC_SEARCH_FALLBACK": "true",
                "BING_SEARCH_API_KEY": "test-key",
                "BRAVE_SEARCH_API_KEY": "",
            }
        )
        assert api_health["estimated_discovery_quality"] == "high"
        assert api_health["has_search_api_key"] is True
        assert "Search API configured" in api_health["warning_message"]
        manual_health = get_discovery_source_health(mode="manual", env={})
        assert manual_health["estimated_discovery_quality"] == "depends_on_input"
        assert "uploaded/user-provided" in manual_health["warning_message"]
        brave_health = get_discovery_source_health(
            env={
                "ENABLE_PUBLIC_SEARCH_FALLBACK": "true",
                "BING_SEARCH_API_KEY": "",
                "BRAVE_SEARCH_ENABLED": "true",
                "BRAVE_SEARCH_API_KEY": "test-brave-key",
            }
        )
        assert brave_health["active_source"] == "Brave API"
        assert brave_health["estimated_discovery_quality"] == "high"

        brave_env = {
            "BRAVE_SEARCH_ENABLED": "true",
            "BRAVE_SEARCH_API_KEY": "test-brave-key-1234",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "2",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "3",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_TASK": "1",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD": "1",
            "BRAVE_SEARCH_RESULTS_PER_QUERY": "5",
            "BRAVE_SEARCH_COST_PER_REQUEST": "0.005",
            "BRAVE_SEARCH_DELAY_SECONDS": "0",
        }
        missing_key_service = BraveSearchService(
            guard.conn,
            env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": ""},
            http_client=FakeBraveClient(),
        )
        assert missing_key_service.is_enabled() is False
        missing_key_status = missing_key_service.status()
        assert missing_key_status["provider_configured"] is False
        assert "api_key_configured" not in missing_key_status
        assert "masked_api_key" not in missing_key_status
        assert mask_brave_api_key("test-brave-key-1234") == "brave_********1234"

        usage_run_id = create_research_run(
            guard.conn,
            run_name="brave usage test",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            status="created",
        )
        usage_task_id = create_search_task(
            guard.conn,
            {
                "run_id": usage_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "brave query",
                "final_query": "brave query",
                "status": "pending",
            },
        )
        fake_client = FakeBraveClient()
        brave_service = BraveSearchService(guard.conn, env=brave_env, http_client=fake_client)
        brave_results = brave_service.search(
            "luxury real estate developer Dubai official website",
            run_id=usage_run_id,
            task_id=usage_task_id,
            count=5,
            country="AE",
        )
        assert fake_client.calls == 1
        assert len(brave_results) == 1
        assert brave_results[0]["source_provider"] == "brave"
        usage_summary = get_api_usage_summary(guard.conn, provider="brave", run_id=usage_run_id)
        assert usage_summary["requests_used_in_run"] == 1
        assert round(usage_summary["estimated_cost_in_run"], 3) == 0.005
        assert all("test-brave-key" not in str(row) for row in list_api_usage(guard.conn, provider="brave"))
        assert brave_service.pre_run_cost_estimate(run_id=usage_run_id)["estimated_max_cost"] == 0.005

        try:
            brave_service.search(
                "second task request should hit task limit",
                run_id=usage_run_id,
                task_id=usage_task_id,
                count=5,
            )
            assert False, "Expected per-task limit to block the second request"
        except BraveLimitReached:
            pass
        task_limit_usage = list_api_usage(guard.conn, provider="brave", run_id=usage_run_id, limit=5)[0]
        assert task_limit_usage["status"] == "task_limit_reached"
        assert task_limit_usage["requests_used"] == 0

        run_limit_task_id = create_search_task(
            guard.conn,
            {
                "run_id": usage_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "brave query 2",
                "final_query": "brave query 2",
                "status": "pending",
            },
        )
        assert run_limit_task_id is not None
        BraveSearchService(guard.conn, env=brave_env, http_client=FakeBraveClient()).search(
            "third unique brave query",
            run_id=usage_run_id,
            task_id=run_limit_task_id,
            count=5,
        )
        third_task_id = create_search_task(
            guard.conn,
            {
                "run_id": usage_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "brave query 3",
                "final_query": "brave query 3",
                "status": "pending",
            },
        )
        try:
            BraveSearchService(guard.conn, env=brave_env, http_client=FakeBraveClient()).search(
                "fourth unique brave query",
                run_id=usage_run_id,
                task_id=third_task_id,
                count=5,
            )
            assert False, "Expected per-run limit to block extra call"
        except BraveLimitReached:
            pass

        day_limit_run_id = create_research_run(
            guard.conn,
            run_name="brave daily limit test",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            status="created",
        )
        day_limit_task_id = create_search_task(
            guard.conn,
            {
                "run_id": day_limit_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "daily limit query",
                "final_query": "daily limit query",
                "status": "pending",
            },
        )
        used_today_before_daily_test = get_api_usage_summary(guard.conn, provider="brave")["requests_used_today"]
        try:
            BraveSearchService(
                guard.conn,
                env={**brave_env, "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": str(used_today_before_daily_test)},
                http_client=FakeBraveClient(),
            ).search(
                "daily limit should block",
                run_id=day_limit_run_id,
                task_id=day_limit_task_id,
                count=5,
            )
            assert False, "Expected daily limit to block extra call"
        except BraveLimitReached:
            pass

        memory_run_id = create_research_run(
            guard.conn,
            run_name="brave memory test",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            status="created",
        )
        mark_query_searched(guard.conn, "already searched brave query", run_id=memory_run_id, result_count=1)
        try:
            BraveSearchService(
                guard.conn,
                env={**brave_env, "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "100", "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100"},
                http_client=FakeBraveClient(),
            ).search("already searched brave query", run_id=memory_run_id)
            assert False, "Expected query memory to skip repeated Brave query"
        except BraveLimitReached:
            pass

        rate_limit_run_id = create_research_run(
            guard.conn,
            run_name="brave rate limit test",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            status="created",
        )
        try:
            BraveSearchService(
                guard.conn,
                env={**brave_env, "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "100", "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100"},
                http_client=FakeBraveClient(status_code=429),
            ).search("rate limited brave query", run_id=rate_limit_run_id)
            assert False, "Expected Brave rate limit error"
        except BraveRateLimited:
            pass

        timeout_client = FakeBraveClient(timeout=True)
        try:
            BraveSearchService(
                guard.conn,
                env={**brave_env, "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "100", "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100"},
                http_client=timeout_client,
            ).search("timeout brave query", run_id=rate_limit_run_id, max_retries=1)
            assert False, "Expected Brave timeout to fail safely"
        except BraveSearchError:
            pass
        assert timeout_client.calls == 2

        lead_count_before_brave = len(get_full_lead_records(guard.conn))
        BraveSearchService(
            guard.conn,
            env={**brave_env, "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "100", "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100"},
            http_client=FakeBraveClient(),
        ).search("results are candidates only", run_id=rate_limit_run_id, respect_query_memory=False)
        assert len(get_full_lead_records(guard.conn)) == lead_count_before_brave

        budget_guard = make_guard(tmp_path / "brave_budget.db")
        try:
            budget_env = {
                "BRAVE_SEARCH_ENABLED": "true",
                "BRAVE_SEARCH_API_KEY": "budget-key-1234",
                "BRAVE_SEARCH_MONTHLY_BUDGET_USD": "25",
                "BRAVE_SEARCH_COST_PER_REQUEST": "0.005",
                "BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT": "5000",
                "BRAVE_SEARCH_MONTHLY_SOFT_LIMIT": "4000",
                "BRAVE_SEARCH_MONTHLY_HARD_STOP": "5000",
                "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "50",
                "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100",
                "BRAVE_SEARCH_MAX_REQUESTS_PER_TASK": "1",
                "BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD": "2",
                "BRAVE_SEARCH_RESULTS_PER_QUERY": "10",
                "BRAVE_SEARCH_DELAY_SECONDS": "0",
            }
            budget_service = BraveSearchService(budget_guard.conn, env=budget_env, http_client=FakeBraveClient())
            budget_status = budget_service.status()
            assert budget_status["monthly_budget_usd"] == 25
            assert budget_status["monthly_request_limit"] == 5000
            assert budget_status["monthly_budget_request_limit"] == 5000
            assert int(budget_status["monthly_budget_usd"] / 0.005) == 5000
            assert budget_status["per_run_limit"] == 50
            assert budget_status["per_day_limit"] == 100
            assert budget_status["per_task_limit"] == 1
            assert budget_status["per_lead_limit"] == 2

            month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
            previous_month = (
                datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                - timedelta(days=1)
            ).replace(day=1).isoformat()
            record_api_usage(
                budget_guard.conn,
                provider="brave",
                query="previous month usage",
                requests_used=500,
                estimated_cost_usd=2.5,
                status="success",
                created_at=previous_month,
            )
            assert BraveSearchService(budget_guard.conn, env=budget_env).status()["requests_used_this_month"] == 0
            record_api_usage(
                budget_guard.conn,
                provider="brave",
                query="soft limit usage",
                requests_used=4000,
                estimated_cost_usd=20.0,
                status="success",
                created_at=month_start,
            )
            soft_status = BraveSearchService(budget_guard.conn, env=budget_env).status()
            assert soft_status["requests_used_this_month"] == 4000
            assert soft_status["estimated_cost_this_month"] == 20.0
            assert soft_status["monthly_soft_limit_reached"] is True
            assert soft_status["run_start_blocked"] is False
            assert "soft limit" in soft_status["monthly_warning"].lower()
            assert soft_status["projected_soft_limit_exceeded"] is True

            near_hard_guard = make_guard(tmp_path / "brave_projected_hard.db")
            try:
                record_api_usage(
                    near_hard_guard.conn,
                    provider="brave",
                    query="near hard usage",
                    requests_used=4960,
                    estimated_cost_usd=24.8,
                    status="success",
                    created_at=month_start,
                )
                projected_status = BraveSearchService(near_hard_guard.conn, env=budget_env).status()
                assert projected_status["projected_monthly_requests"] == 5000
                assert projected_status["projected_hard_stop_exceeded"] is True
                assert projected_status["run_start_blocked"] is True
            finally:
                near_hard_guard.conn.close()

            hard_guard = make_guard(tmp_path / "brave_hard_stop.db")
            try:
                record_api_usage(
                    hard_guard.conn,
                    provider="brave",
                    query="hard stop usage",
                    requests_used=5000,
                    estimated_cost_usd=25.0,
                    status="success",
                    created_at=month_start,
                )
                hard_service = BraveSearchService(hard_guard.conn, env=budget_env, http_client=FakeBraveClient())
                try:
                    hard_service.search("should not call brave at hard stop", respect_query_memory=False)
                    assert False, "Expected monthly hard stop to block Brave call"
                except BraveLimitReached as exc:
                    assert "monthly brave search hard stop reached" in str(exc).lower()
            finally:
                hard_guard.conn.close()
        finally:
            budget_guard.conn.close()

        legacy_conn = sqlite3.connect(tmp_path / "legacy.db")
        legacy_conn.row_factory = sqlite3.Row
        legacy_conn.execute(
            """
            CREATE TABLE leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_name TEXT NOT NULL,
                category TEXT,
                website TEXT,
                location TEXT,
                city TEXT,
                area TEXT,
                contact_page_url TEXT,
                public_phone TEXT,
                public_email TEXT,
                whatsapp_link TEXT,
                decision_maker_name TEXT,
                decision_maker_title TEXT,
                decision_maker_source_url TEXT,
                decision_maker_public_email TEXT,
                decision_maker_public_phone TEXT,
                decision_maker_notes TEXT,
                decision_maker_status TEXT NOT NULL DEFAULT 'not_started',
                social_links TEXT DEFAULT '{}',
                source_url TEXT,
                source_name TEXT,
                date_collected TEXT,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                audit_status TEXT NOT NULL DEFAULT 'not_started',
                review_notes TEXT,
                dedupe_key TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        legacy_conn.execute(
            """
            INSERT INTO leads(
                business_name, website, source_name, date_collected, status, audit_status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Legacy Developer LLC",
                "https://legacy-developer.example/contact",
                "old_import",
                "2026-05-01",
                "new",
                "not_started",
                "2026-05-01T00:00:00+00:00",
                "2026-05-01T00:00:00+00:00",
            ),
        )
        legacy_conn.commit()
        init_db(legacy_conn)
        legacy_lead = legacy_conn.execute("SELECT * FROM leads WHERE business_name = ?", ("Legacy Developer LLC",)).fetchone()
        legacy_run = legacy_conn.execute("SELECT * FROM research_runs WHERE run_name = ?", ("Legacy imported data",)).fetchone()
        assert legacy_run is not None
        assert legacy_lead["first_seen_run_id"] == legacy_run["run_id"]
        assert legacy_lead["last_seen_run_id"] == legacy_run["run_id"]
        assert legacy_lead["export_status"] == "never_exported"
        assert legacy_lead["normalized_domain"] == "legacy-developer.example"
        assert legacy_lead["normalized_company_name"] == "legacy developer"
        legacy_conn.close()

        run_id = create_research_run(guard.conn, run_name="Dubai memory test", target=target)
        active_run = get_active_run(guard.conn)
        assert active_run and active_run["run_id"] == run_id
        assert normalize_domain("https://www.AurumHeights.example/projects") == "aurumheights.example"
        assert normalized_company_name("Aurum Heights Developments LLC") == "aurum heights"
        query_id = mark_query_searched(
            guard.conn,
            "Luxury real estate developers in Dubai contact",
            country=target.country,
            city=target.city,
            niche=target.niche,
            target_type=target.target_type,
            run_id=run_id,
            result_count=4,
            useful_leads_found=1,
        )
        query_memory = get_query_memory(guard.conn, "luxury real estate developers in dubai contact", run_id=run_id)
        assert query_memory and query_memory["query_id"] == query_id
        skip_query, query_reason = should_skip_query(
            guard.conn,
            "Luxury real estate developers in Dubai contact",
            run_id=run_id,
        )
        assert skip_query and "already searched" in query_reason.lower()
        domain_id = mark_domain_visited(
            guard.conn,
            "https://memory-developer.example/contact",
            run_id=run_id,
            last_status="researched",
            notes="memory test",
        )
        domain_memory = get_domain_memory(guard.conn, "https://www.memory-developer.example/projects")
        assert domain_memory and domain_memory["domain_id"] == domain_id
        skip_domain, domain_reason = should_skip_domain(
            guard.conn,
            "https://memory-developer.example/projects",
            run_id=run_id,
        )
        assert skip_domain and "already researched" in domain_reason.lower()
        memory_lead = LeadCreate(
            business_name="Memory Developer",
            company_name="Memory Developer",
            clean_company_name="Memory Developer",
            website="https://memory-developer.example",
            official_website="https://memory-developer.example",
            country=target.country,
            city=target.city,
            status=LeadStatus.NEW,
        )
        memory_lead_id, memory_duplicate = insert_or_update_lead(guard.conn, memory_lead)
        assert not memory_duplicate
        assign_lead_to_run(guard.conn, memory_lead_id, run_id)
        saved_memory_lead = get_lead(guard.conn, memory_lead_id)
        assert saved_memory_lead["first_seen_run_id"] == run_id
        assert saved_memory_lead["last_seen_run_id"] == run_id
        assert saved_memory_lead["export_status"] == "never_exported"
        assert saved_memory_lead["normalized_domain"] == "memory-developer.example"
        update_lead_fields(
            guard.conn,
            memory_lead_id,
            {"export_status": "exported", "updated_since_last_export": False},
        )
        skip_exported, exported_reason = should_skip_domain(
            guard.conn,
            "https://memory-developer.example",
            run_id=run_id + 100,
        )
        assert skip_exported and "already exported" in exported_reason.lower()
        complete_research_run(guard.conn, run_id, total_candidates_found=4, total_new_leads=1)
        completed_run = guard.conn.execute("SELECT * FROM research_runs WHERE run_id = ?", (run_id,)).fetchone()
        assert completed_run["status"] == "completed"
        assert completed_run["total_new_leads"] >= 1

        planner = CountryResearchPlanner()
        usa_tasks = planner.plan(
            country="United States",
            target_verified_leads=10,
            niche="luxury real estate brokerage",
            high_ticket_mode=True,
            research_depth="deep",
            run_id=run_id + 1,
        )
        uae_tasks = planner.plan(
            country="United Arab Emirates",
            target_verified_leads=10,
            niche="luxury real estate developer",
            high_ticket_mode=True,
            research_depth="deep",
            run_id=run_id + 2,
        )
        india_tasks = planner.plan(
            country="India",
            target_verified_leads=10,
            niche="real estate developer",
            high_ticket_mode=True,
            research_depth="deep",
            run_id=run_id + 3,
        )
        unknown_tasks = planner.plan(
            country="Portugal",
            city="Lisbon",
            target_verified_leads=6,
            niche="luxury real estate developer",
            high_ticket_mode=True,
            research_depth="fast",
            run_id=run_id + 4,
        )
        assert len(usa_tasks) == 50
        assert len(uae_tasks) == 50
        assert len(india_tasks) == 50
        assert len(unknown_tasks) >= 18
        assert {"New York", "California", "Florida"}.issubset({task.state_region for task in usa_tasks[:12] if task.state_region})
        assert len({task.city for task in usa_tasks[:12]}) >= 6
        assert len({task.target_type for task in usa_tasks[:35]}) >= 2
        assert len({task.query_template for task in usa_tasks[:12]}) >= 4
        assert len({task.final_query.lower() for task in usa_tasks}) == len(usa_tasks)
        usa_query_text = "\n".join(task.final_query.lower() for task in usa_tasks)
        uae_query_text = "\n".join(task.final_query.lower() for task in uae_tasks)
        india_query_text = "\n".join(task.final_query.lower() for task in india_tasks)
        assert "new construction" in usa_query_text
        assert "register interest" in uae_query_text
        assert "off plan" in uae_query_text or "off-plan" in uae_query_text
        assert "new launch" in uae_query_text
        assert any(seed in uae_query_text for seed in ["emaar", "damac", "nakheel"])
        assert "site:propertyfinder.ae" in uae_query_text or "site:bayut.com" in uae_query_text
        assert "rera" in india_query_text
        assert "new launch" in india_query_text
        assert any(seed in india_query_text for seed in ["lodha", "godrej properties", "dlf"])
        assert any(portal in india_query_text for portal in ["site:99acres.com", "site:housing.com", "site:magicbricks.com"])
        dubai_only_tasks = planner.plan(
            country="UAE",
            city="Dubai",
            target_verified_leads=10,
            niche="real estate developer",
            high_ticket_mode=True,
            research_depth="deep",
            run_id=run_id + 5,
        )
        assert len(dubai_only_tasks) == 50
        assert {task.city for task in dubai_only_tasks} == {"Dubai"}
        assert all("abu dhabi" not in task.final_query.lower() for task in dubai_only_tasks)

        queue_result = planner.create_queue(
            guard.conn,
            country="United States",
            target_verified_leads=10,
            niche="luxury real estate brokerage",
            high_ticket_mode=True,
            research_depth="deep",
        )
        queue_run_id = int(queue_result["run_id"])
        queued_tasks = list_search_tasks(guard.conn, run_id=queue_run_id)
        assert queue_result["tasks_created"] == 50
        assert len(queued_tasks) == 50
        assert len({task["final_query"].lower() for task in queued_tasks}) == 50
        duplicate_task_ids = create_search_tasks(
            guard.conn,
            planner.plan(
                country="United States",
                target_verified_leads=10,
                niche="luxury real estate brokerage",
                high_ticket_mode=True,
                research_depth="deep",
                run_id=queue_run_id,
            ),
        )
        assert duplicate_task_ids == []
        assert len(list_search_tasks(guard.conn, run_id=queue_run_id)) == 50

        next_task = get_next_search_task(guard.conn, queue_run_id)
        assert next_task and next_task["status"] == "pending"
        update_search_task(
            guard.conn,
            int(next_task["task_id"]),
            status="completed",
            leads_found=3,
            verified_leads_found=2,
            duplicate_count=1,
            rejected_count=2,
            timeout_count=1,
        )
        next_after_completed = get_next_search_task(guard.conn, queue_run_id)
        assert next_after_completed and next_after_completed["task_id"] != next_task["task_id"]
        cooldown_task_id = create_search_task(
            guard.conn,
            {
                "run_id": queue_run_id,
                "country": "United States",
                "state_region": "New York",
                "city": "New York City",
                "niche": "luxury real estate brokerage",
                "target_type": "luxury real estate brokerage",
                "query_template": "test cooldown template",
                "final_query": "ultra priority cooldown test query",
                "priority": 999,
                "status": "pending",
                "cooldown_until": "2999-01-01T00:00:00+00:00",
            },
        )
        assert cooldown_task_id is not None
        next_after_cooldown = get_next_search_task(guard.conn, queue_run_id)
        assert next_after_cooldown and next_after_cooldown["task_id"] != cooldown_task_id
        assert (
            calculate_search_task_quality_score(
                verified_leads_found=2,
                leads_found=3,
                duplicate_count=1,
                rejected_count=2,
                timeout_count=1,
            )
            == 42
        )
        complete_research_run(guard.conn, queue_run_id, status="completed")

        auto_run_id = create_runner_run(guard.conn, "autonomous target stop", target_verified_leads=1)
        create_search_task(
            guard.conn,
            {
                "run_id": auto_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "target query",
                "final_query": "target query",
                "priority": 100,
            },
        )
        auto_runner = make_autonomous_runner(
            guard,
            {"target query": ["https://autogood.example", "https://secondgood.example"]},
        )
        auto_result = auto_runner.run_autonomous_research(auto_run_id)
        auto_run = get_research_run(guard.conn, auto_run_id)
        assert auto_result["status"] == "completed"
        assert auto_run["strong_leads_found"] >= 1
        assert auto_run["queries_used"] >= 1
        assert auto_run["queries_used"] <= auto_run["max_search_queries"]
        assert auto_result["stop_reason"] != "Target verified strong leads reached."

        runtime_run_id = create_runner_run(
            guard.conn,
            "autonomous runtime stop",
            target_verified_leads=5,
            max_runtime_minutes=0,
        )
        create_search_task(
            guard.conn,
            {
                "run_id": runtime_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "runtime query",
                "final_query": "runtime query",
                "priority": 100,
            },
        )
        runtime_result = make_autonomous_runner(guard, {"runtime query": ["https://runtime.example"]}).run_autonomous_research(runtime_run_id)
        runtime_run = get_research_run(guard.conn, runtime_run_id)
        assert "runtime" in runtime_result["stop_reason"].lower()
        assert runtime_run["tasks_completed"] == 0

        duplicate_domain_run_id = create_runner_run(guard.conn, "autonomous duplicate domain", target_verified_leads=2)
        create_search_task(
            guard.conn,
            {
                "run_id": duplicate_domain_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "duplicate domain query",
                "final_query": "duplicate domain query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"duplicate domain query": ["https://dupdomain.example/projects", "https://dupdomain.example/contact"]},
        ).run_autonomous_research(duplicate_domain_run_id)
        duplicate_tasks = list_search_tasks(guard.conn, run_id=duplicate_domain_run_id)
        assert duplicate_tasks[0]["duplicate_count"] >= 1
        assert get_research_run(guard.conn, duplicate_domain_run_id)["duplicates_skipped"] >= 1

        duplicate_query_run_id = create_runner_run(guard.conn, "autonomous duplicate query", target_verified_leads=2)
        create_search_task(
            guard.conn,
            {
                "run_id": duplicate_query_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "already searched",
                "final_query": "already searched",
                "priority": 100,
            },
        )
        mark_query_searched(guard.conn, "already searched", run_id=duplicate_query_run_id, result_count=1)
        duplicate_query_result = make_autonomous_runner(
            guard,
            {"already searched": ["https://should-not-search.example"]},
        ).run_autonomous_research(duplicate_query_run_id)
        assert "pending" in duplicate_query_result["stop_reason"].lower() or "tasks" in duplicate_query_result["stop_reason"].lower()
        assert get_research_run(guard.conn, duplicate_query_run_id)["queries_used"] == 0

        failed_search_run_id = create_runner_run(guard.conn, "autonomous failed search", target_verified_leads=2)
        create_search_task(
            guard.conn,
            {
                "run_id": failed_search_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "failing query",
                "final_query": "failing query",
                "priority": 100,
            },
        )
        failed_result = make_autonomous_runner(guard, {}, failures={"failing query"}).run_autonomous_research(failed_search_run_id)
        failed_task = list_search_tasks(guard.conn, run_id=failed_search_run_id)[0]
        assert failed_result["status"] == "completed"
        assert failed_task["status"] == "failed"
        assert get_research_run(guard.conn, failed_search_run_id)["tasks_failed"] == 1

        timeout_website_run_id = create_runner_run(guard.conn, "autonomous website timeout", target_verified_leads=2)
        create_search_task(
            guard.conn,
            {
                "run_id": timeout_website_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "timeout website query",
                "final_query": "timeout website query",
                "priority": 100,
            },
        )
        timeout_result = make_autonomous_runner(
            guard,
            {"timeout website query": ["https://timeout-company.example"]},
        ).run_autonomous_research(timeout_website_run_id)
        timeout_task = list_search_tasks(guard.conn, run_id=timeout_website_run_id)[0]
        assert timeout_result["status"] == "completed"
        assert timeout_task["status"] == "completed"
        assert timeout_task["rejected_count"] >= 1

        pause_run_id = create_runner_run(guard.conn, "autonomous pause resume", target_verified_leads=1)
        create_search_task(
            guard.conn,
            {
                "run_id": pause_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "pause query",
                "final_query": "pause query",
                "priority": 100,
            },
        )
        pause_run(guard.conn, pause_run_id, notes="test pause")
        paused_result = make_autonomous_runner(guard, {"pause query": ["https://pausegood.example"]}).run_autonomous_research(pause_run_id)
        assert paused_result["status"] == "paused"
        resume_run(guard.conn, pause_run_id)
        resumed_result = make_autonomous_runner(guard, {"pause query": ["https://pausegood.example"]}).run_autonomous_research(pause_run_id)
        assert resumed_result["status"] == "completed"
        assert get_research_run(guard.conn, pause_run_id)["strong_leads_found"] >= 1

        existing_update_run_id = create_runner_run(guard.conn, "autonomous existing update", target_verified_leads=1)
        existing_lead = LeadCreate(
            business_name="Existing Developer",
            website="https://existingupdate.example",
            official_website="https://existingupdate.example",
            country="United Arab Emirates",
            city="Dubai",
            status=LeadStatus.NEEDS_REVIEW,
        )
        existing_lead_id, _ = insert_or_update_lead(guard.conn, existing_lead)
        before_count = guard.conn.execute("SELECT COUNT(*) AS count FROM leads WHERE normalized_domain = ?", ("existingupdate.example",)).fetchone()["count"]
        create_search_task(
            guard.conn,
            {
                "run_id": existing_update_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "existing update query",
                "final_query": "existing update query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"existing update query": ["https://existingupdate.example/projects"]},
        ).run_autonomous_research(existing_update_run_id)
        after_count = guard.conn.execute("SELECT COUNT(*) AS count FROM leads WHERE normalized_domain = ?", ("existingupdate.example",)).fetchone()["count"]
        updated_existing = get_lead(guard.conn, existing_lead_id)
        updated_task = list_search_tasks(guard.conn, run_id=existing_update_run_id)[0]
        assert before_count == after_count == 1
        assert updated_existing["last_seen_run_id"] == existing_update_run_id
        assert updated_task["quality_score"] >= 0

        depth_probe = make_autonomous_runner(guard, {})
        junk_ok, junk_reason = depth_probe._level1_candidate_check(
            CandidateURL(
                title="Top 10 vacation blogs",
                url="https://blogjunk.example/post",
                snippet="Travel magazine",
                normalized_url="https://blogjunk.example",
            )
        )
        assert not junk_ok
        assert "junk" in junk_reason.lower() or "real-estate" in junk_reason.lower()
        weak_verification = OfficialWebsiteVerification(
            url="https://weak-depth.example",
            official_website="https://weak-depth.example",
            company_name="Weak Depth",
            confidence_score=45,
            real_estate_relevance_score=70,
            location_match=True,
            rejected=False,
        )
        medium_verification = weak_verification.model_copy(
            update={"confidence_score": 65, "real_estate_relevance_score": 70}
        )
        strong_verification = weak_verification.model_copy(
            update={"confidence_score": 85, "real_estate_relevance_score": 85}
        )
        assert depth_probe._depth_after_verification(weak_verification).max_pages == 3
        assert depth_probe._depth_after_verification(weak_verification).should_continue is False
        assert depth_probe._depth_after_verification(medium_verification).max_pages == 6
        assert depth_probe._depth_after_verification(strong_verification).max_pages == 12
        tier1_depth = depth_probe._depth_after_validation(
            strong_verification.model_copy(update={"confidence_score": 92}),
            ContactDiscoveryResult(
                best_contact_path="sales@strong.example",
                best_contact_path_type="email",
                best_contact_path_quality="strong",
            ),
            ValidationResult(validation_status="verified", confidence_score=85),
            type("Decision", (), {"passed": True})(),
        )
        assert tier1_depth.level == 6
        assert tier1_depth.max_pages == 20

        weak_depth_run_id = create_runner_run(guard.conn, "weak depth stops", target_verified_leads=2)
        weak_verifier = MockVerifier()
        weak_contact = MockContactDiscovery()
        create_search_task(
            guard.conn,
            {
                "run_id": weak_depth_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "weak depth query",
                "final_query": "weak depth query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"weak depth query": ["https://weakdepth.example"]},
            verifier=weak_verifier,
            contact_discovery=weak_contact,
        ).run_autonomous_research(weak_depth_run_id)
        assert weak_verifier.calls == ["weakdepth.example"]
        assert weak_contact.calls == []

        strong_depth_run_id = create_runner_run(guard.conn, "strong depth reaches audit social", target_verified_leads=1)
        strong_audit = MockAuditService()
        strong_social = NoopSocialEnrichment()
        strong_account = NoopAccountIntelligence(guard)
        create_search_task(
            guard.conn,
            {
                "run_id": strong_depth_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "strong depth query",
                "final_query": "strong depth query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"strong depth query": ["https://strongdepth.example"]},
            audit_service=strong_audit,
            social_enrichment=strong_social,
            account_intelligence=strong_account,
        ).run_autonomous_research(strong_depth_run_id)
        assert strong_audit.calls
        assert strong_social.calls
        assert strong_account.calls
        strong_depth_records = get_full_lead_records(guard.conn, lead_ids=strong_account.calls)
        assert strong_depth_records and strong_depth_records[0]["audit"].get("summary") == "Mock audit completed."

        duplicate_early_run_id = create_runner_run(guard.conn, "duplicate early skip", target_verified_leads=2)
        duplicate_early_verifier = MockVerifier()
        mark_domain_visited(
            guard.conn,
            "https://earlyduplicate.example",
            run_id=duplicate_early_run_id,
            last_status="researched",
        )
        create_search_task(
            guard.conn,
            {
                "run_id": duplicate_early_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "duplicate early query",
                "final_query": "duplicate early query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"duplicate early query": ["https://earlyduplicate.example"]},
            verifier=duplicate_early_verifier,
        ).run_autonomous_research(duplicate_early_run_id)
        assert duplicate_early_verifier.calls == []

        crash_run_id = create_runner_run(guard.conn, "browser crash retry", target_verified_leads=1)
        crash_audit = MockAuditService(fail_once=True)
        create_search_task(
            guard.conn,
            {
                "run_id": crash_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "browser crash query",
                "final_query": "browser crash query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"browser crash query": ["https://browsercrash.example"]},
            audit_service=crash_audit,
        ).run_autonomous_research(crash_run_id)
        assert len(crash_audit.calls) == 2

        media_plus_phone = select_best_contact_path(
            public_email="communications@media-pr.example",
            email_source_url="https://media-pr.example/contact",
            email_confidence_score=90,
            email_contact_intent="media_pr_contact",
            public_phone="+971 4 555 1000",
            phone_source_url="https://media-pr.example/contact",
            phone_confidence_score=95,
        )
        assert media_plus_phone.best_contact_path_type == "phone"

        weak_depth_item = get_run_item_state(guard.conn, weak_depth_run_id, "weakdepth.example")
        assert weak_depth_item["status"] == "skipped_low_quality"
        duplicate_early_item = get_run_item_state(guard.conn, duplicate_early_run_id, "earlyduplicate.example")
        assert duplicate_early_item["status"] == "skipped_duplicate"

        incomplete_run_id = create_runner_run(guard.conn, "incomplete candidate needs manual review", target_verified_leads=1)
        create_search_task(
            guard.conn,
            {
                "run_id": incomplete_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "incomplete contact query",
                "final_query": "incomplete contact query",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"incomplete contact query": ["https://nocontact-phase4b.example"]},
        ).run_autonomous_research(incomplete_run_id)
        incomplete_lead = guard.conn.execute(
            "SELECT * FROM leads WHERE normalized_domain = ?",
            ("nocontact-phase4b.example",),
        ).fetchone()
        assert incomplete_lead is not None
        incomplete_lead = dict(incomplete_lead)
        assert incomplete_lead["processing_completion_status"] == "no_public_contact_path"
        assert incomplete_lead["manual_review_reason"] == "No useful public business contact path was confirmed."
        assert incomplete_lead["lead_tier"] != "Tier 1: Contact immediately"

        strong_processed = get_lead(guard.conn, strong_account.calls[0])
        assert strong_processed["effort_level_reached"] == 5
        assert strong_processed["processing_completion_status"] == "complete"
        assert strong_processed["last_processing_stage"] == "level_5_account_summary"
        assert strong_processed["safe_summary"]
        assert "scrap" not in strong_processed["safe_summary"].lower()

        phase4b_service = AccountIntelligenceService()
        tier_base = {
            "business_name": "Tier Gate Developer",
            "clean_company_name": "Tier Gate Developer",
            "official_website": "https://tier-gate.example",
            "official_website_confidence_score": 90,
            "real_estate_relevance_score": 90,
            "company_name_confidence_score": 90,
            "validation_status": "verified",
            "status": "needs_review",
            "location_match": True,
            "not_duplicate": True,
            "not_aggregator_only": True,
            "best_contact_path": "sales@tier-gate.example",
            "public_email": "sales@tier-gate.example",
            "email_source_url": "https://tier-gate.example/contact",
            "email_confidence_score": 95,
            "email_verification_status": "deliverable",
            "best_contact_path_quality": "strong",
            "contact_form_url": "https://tier-gate.example/contact",
            "lead_capture_gap": "No appointment booking is visible.",
            "pitch_angle": "Improve inquiry response.",
            "country": "United Arab Emirates",
            "city": "Dubai",
            "category": "luxury real estate developer",
            "business_category": "luxury real estate developer",
            "target_type": "luxury real estate developer",
            "notes": "luxury developer new project launch",
        }
        phase4b_audit = {
            "has_projects": True,
            "premium_brand_signal": True,
            "lead_capture_gap": "No appointment booking is visible.",
            "summary": "Luxury developer project inquiry journey reviewed.",
        }
        level1_intelligence = phase4b_service.generate(
            {**tier_base, "effort_level_reached": 1, "processing_completion_status": "complete"},
            audit=phase4b_audit,
        )
        level2_intelligence = phase4b_service.generate(
            {**tier_base, "effort_level_reached": 2, "processing_completion_status": "complete"},
            audit=phase4b_audit,
        )
        partial_intelligence = phase4b_service.generate(
            {**tier_base, "effort_level_reached": 5, "processing_completion_status": "partial"},
            audit=phase4b_audit,
        )
        complete_intelligence = phase4b_service.generate(
            {**tier_base, "effort_level_reached": 5, "processing_completion_status": "complete"},
            audit=phase4b_audit,
        )
        assert level1_intelligence.lead_tier != "Tier 1: Contact immediately"
        assert level2_intelligence.lead_tier != "Tier 1: Contact immediately"
        assert partial_intelligence.lead_tier != "Tier 1: Contact immediately"
        assert complete_intelligence.lead_tier == "Tier 1: Contact immediately"

        level1_score = ScoringService().score(
            {**tier_base, "effort_level_reached": 1, "processing_completion_status": "complete"},
            {"load_status": "completed", **phase4b_audit},
            {},
        )
        partial_score = ScoringService().score(
            {**tier_base, "effort_level_reached": 5, "processing_completion_status": "partial"},
            {"load_status": "completed", **phase4b_audit},
            {},
        )
        assert level1_score.category != "Hot lead"
        assert partial_score.category != "Hot lead"

        checkpoint = get_run_checkpoint(guard.conn, strong_depth_run_id)
        assert checkpoint is not None
        assert checkpoint["tasks_completed"] >= 1
        assert checkpoint["items_processed"] >= 1
        strong_item = get_run_item_state(guard.conn, strong_depth_run_id, "strongdepth.example")
        assert strong_item is not None
        assert strong_item["status"] == "completed"

        item_memory_run_id = create_runner_run(guard.conn, "item memory skip", target_verified_leads=1)
        mark_run_item_state(
            guard.conn,
            item_memory_run_id,
            "completed-item.example",
            status="completed",
            normalized_domain="completed-item.example",
            source_url="https://completed-item.example",
        )
        skip_item, skip_item_reason = should_skip_run_item(guard.conn, item_memory_run_id, "completed-item.example")
        assert skip_item
        assert "terminal" in skip_item_reason

        retry_run_id = create_runner_run(guard.conn, "retry limit", target_verified_leads=1)
        retry_connector = MockSearchConnector({}, failures={"retry failing query"})
        create_search_task(
            guard.conn,
            {
                "run_id": retry_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "retry failing query",
                "final_query": "retry failing query",
                "priority": 100,
            },
        )
        AutonomousResearchRunner(
            guard,
            search_connector=retry_connector,
            verifier=MockVerifier(),
            contact_discovery=MockContactDiscovery(),
            validator=MockValidator(),
            audit_service=MockAuditService(),
            social_enrichment=NoopSocialEnrichment(),
            account_intelligence=NoopAccountIntelligence(guard),
            limits=RunnerLimits(max_retries_per_task=2, delay_between_searches_seconds=0, delay_between_tasks_seconds=0),
        ).run_autonomous_research(retry_run_id)
        assert len(retry_connector.calls) == 3
        assert list_search_tasks(guard.conn, run_id=retry_run_id)[0]["status"] == "failed"

        timeout_continue_run_id = create_runner_run(guard.conn, "timeout continues", target_verified_leads=1)
        create_search_task(
            guard.conn,
            {
                "run_id": timeout_continue_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "timeout then good",
                "final_query": "timeout then good",
                "priority": 100,
            },
        )
        make_autonomous_runner(
            guard,
            {"timeout then good": ["https://timeout-phase4a.example", "https://phase4agood.example"]},
        ).run_autonomous_research(timeout_continue_run_id)
        assert get_run_item_state(guard.conn, timeout_continue_run_id, "timeout-phase4a.example")["status"] in {"partial", "failed"}
        assert get_run_item_state(guard.conn, timeout_continue_run_id, "phase4agood.example")["status"] == "completed"

        resume_pending_run_id = create_runner_run(guard.conn, "resume pending task", target_verified_leads=1)
        completed_task_id = create_search_task(
            guard.conn,
            {
                "run_id": resume_pending_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "already completed task",
                "final_query": "already completed task",
                "priority": 100,
            },
        )
        pending_task_id = create_search_task(
            guard.conn,
            {
                "run_id": resume_pending_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "resume pending query",
                "final_query": "resume pending query",
                "priority": 90,
            },
        )
        update_search_task(guard.conn, completed_task_id, status="completed")
        mark_run_item_state(
            guard.conn,
            resume_pending_run_id,
            "completed-resume.example",
            task_id=completed_task_id,
            status="completed",
            normalized_domain="completed-resume.example",
            source_url="https://completed-resume.example",
        )
        pause_run(guard.conn, resume_pending_run_id, notes="simulate interrupted run")
        resume_run(guard.conn, resume_pending_run_id)
        resume_verifier = MockVerifier()
        make_autonomous_runner(
            guard,
            {"resume pending query": ["https://resume-pending-good.example"]},
            verifier=resume_verifier,
        ).run_autonomous_research(resume_pending_run_id)
        assert "completed-resume.example" not in resume_verifier.calls
        assert get_run_item_state(guard.conn, resume_pending_run_id, "resume-pending-good.example")["status"] == "completed"
        assert list_search_tasks(guard.conn, run_id=resume_pending_run_id)[0]["task_id"] == completed_task_id
        assert list_search_tasks(guard.conn, run_id=resume_pending_run_id)[0]["status"] == "completed"
        progress_summary = get_run_progress(guard.conn, resume_pending_run_id)
        assert progress_summary["tasks_completed"] >= 1
        assert progress_summary["items_processed"] >= 1
        assert progress_summary["last_checkpoint_time"]

        unsafe_export_path = ExportService(export_dir=tmp_path / "safe_exports").export(
            [
                {
                    "lead": {
                        "id": 9999,
                        "business_name": "Safe Export Test",
                        "clean_company_name": "Safe Export Test",
                        "status": "needs_review",
                        "website_audit_summary": "captcha blocked scraping stack trace",
                        "lead_capture_gap": "blocked by security and access control details",
                        "safe_outreach_summary": "bot block during scraping",
                        "manual_review_reason": "bypass failed",
                        "notes": "raw captcha blocked scraping detail",
                    },
                    "audit": {},
                    "score": {},
                    "pitch": {"suggested_first_message": "Review public company presence only."},
                }
            ],
            export_format="csv",
            filename="safe_export_test",
        )
        unsafe_export_text = unsafe_export_path.read_text(encoding="utf-8-sig").lower()
        assert "captcha" not in unsafe_export_text
        assert "scrap" not in unsafe_export_text
        assert "bypass" not in unsafe_export_text
        assert "access control" not in unsafe_export_text

        queries = QueryPlanningAgent().plan(target)
        assert any("Dubai" in item.query for item in queries)
        assert any("developer" in item.query.lower() or "brokerage" in item.query.lower() for item in queries)

        weak_name = extract_company_name(
            "https://generic-title.example",
            GENERIC_CITY_TITLE_HTML,
            fallback_title="Dubai",
            target_terms=["Dubai", "United Arab Emirates"],
        )
        assert weak_name.name.lower() != "dubai"
        assert weak_name.confidence < 60
        assert weak_name.needs_manual_review

        bad_dm = extract_decision_maker(BLOG_DECISION_MAKER_HTML, "https://generic-title.example/blog/founder-insights")
        assert bad_dm.name is None
        assert bad_dm.confidence == 0

        bad_phone = extract_best_phone(
            "Published 12/05/2026. Price AED 5,000,000. Size 2,500 sq ft. Ref 2026.",
            "United Arab Emirates",
            "https://generic-title.example/blog",
        )
        assert bad_phone.phone is None

        assert clean_company_name("Meraas | A Dubai Based Master Developer", "https://www.meraas.com") == "Meraas"
        assert (
            clean_company_name(
                "Douglas Elliman | Luxury Real Estate and Homes for Sale",
                "https://www.elliman.com",
            )
            == "Douglas Elliman"
        )
        assert (
            clean_company_name(
                "Luxury Real Estate Company in Dubai | Property Developers in Dubai | OMNIYAT",
                "https://www.omniyat.com",
            )
            == "OMNIYAT"
        )
        assert (
            clean_company_name(
                "Select Group - Dubai's Leading Premium Real Estate Developer",
                "https://www.select-group.ae",
            )
            == "Select Group"
        )
        assert is_generic_company_name("Lead")
        assert is_generic_company_name("Development")
        assert is_generic_company_name("Example Corporation")
        assert is_generic_company_name("Off-Plan Properties for Sale in Dubai")
        assert domain_brand_fallback("https://leaddevelopment.ae") == "Lead Development"
        assert domain_brand_fallback("https://off-planproperties.ae") == "Off Plan Properties"
        assert clean_company_name("Lead", "https://leaddevelopment.ae") == "Lead Development"
        assert clean_company_name("@Off_Plan_", "https://off-planproperties.ae") == "Off Plan Properties"
        assert is_generic_company_name("@Off_Plan_")
        assert clean_company_name("Example Corporation", "https://opr.ae") == "OPR"
        assert clean_company_name("sunrisedevelopers", "https://sunrisedevelopers.com") == "Sunrise Developers"
        leaddevelopment_name = extract_company_name(
            "https://leaddevelopment.ae",
            "<html><head><title>Lead</title></head><body><h1>Lead</h1></body></html>",
            fallback_title="Lead",
            target_terms=["Dubai", "real estate developer"],
        )
        assert leaddevelopment_name.name == "Lead Development"
        assert leaddevelopment_name.name != "Lead"
        placeholder_name = extract_company_name(
            "https://opr.ae",
            """
            <html><head>
            <script type="application/ld+json">
            {"@context":"https://schema.org","@type":"Organization","name":"Example Corporation"}
            </script>
            <title>Off-Plan Properties for Sale in Dubai | New Projects from Top Developers</title>
            </head><body><img src="/logo.svg" alt="OPR Logo"></body></html>
            """,
            fallback_title="Off-Plan Properties for Sale in Dubai | New Projects from Top Developers",
            target_terms=["Dubai", "real estate developer"],
        )
        assert placeholder_name.name == "OPR"
        assert placeholder_name.reason != "schema.org organization name"
        assert (
            classify_business_entity_type(
                url="https://joelgoodrich.com",
                title="Joel Goodrich | Luxury Real Estate Agent San Francisco",
                html="<h1>Joel Goodrich</h1><p>Luxury real estate agent and realtor in San Francisco.</p>",
                business_category="luxury real estate",
                target_type="developer",
                company_name="Joel Goodrich",
            )
            == "Individual luxury agent"
        )
        assert (
            classify_business_entity_type(
                url="https://www.compass.com/luxury",
                title="Compass Luxury Real Estate",
                html="<h1>Compass Luxury</h1><p>Premium real estate brokerage for luxury homes.</p>",
                business_category="premium brokerage",
                target_type="premium brokerage",
                company_name="Compass Luxury",
            )
            == "Premium brokerage"
        )
        assert (
            classify_business_entity_type(
                url="https://www.sothebysrealty.com/eng/office/san-francisco-brokerage",
                title="Sotheby's San Francisco Brokerage",
                html="<h1>San Francisco Brokerage</h1><p>Official brokerage office for luxury real estate agents.</p>",
                business_category="premium brokerage",
                target_type="premium brokerage",
                company_name="Sotheby's International Realty",
            )
            == "Brokerage office"
        )
        assert classify_target_match_status("Individual luxury agent", "developer") == "Needs review"
        assert classify_target_match_status("Premium brokerage", "developer") == "Good adjacent fit"
        assert classify_target_match_status("Real estate developer", "developer") == "Exact fit"

        search_agent = SearchAgent(guard)
        search_agent.connector.search = lambda query, limit, country, **kwargs: [
            type("SearchResultStub", (), {
                "title": "Aurum Heights Developments",
                "url": "https://aurumheights.example/projects",
                "snippet": "Luxury real estate developer Dubai contact",
                "provider": "test",
                "query": query,
            })()
        ]
        candidates = search_agent.search(target, queries[:1])
        assert candidates and candidates[0].normalized_url == "https://aurumheights.example"

        verifier = OfficialWebsiteVerificationAgent(guard)
        good = verifier.verify(
            CandidateURL(title="Aurum Heights", url="https://aurumheights.example", normalized_url="https://aurumheights.example"),
            target,
            html=GOOD_DEVELOPER_HTML,
        )
        assert good.confidence_score >= 60
        assert good.real_estate_relevance_score >= 70
        assert not good.rejected

        blog = verifier.verify(
            CandidateURL(title="Top 10 real estate websites", url="https://blog.example/top-real-estate-websites", normalized_url="https://blog.example"),
            target,
            html=RANDOM_BLOG_HTML,
        )
        assert blog.rejected
        office_target = target.model_copy(update={"target_type": "premium brokerage", "niche": "premium real estate brokerage"})
        brokerage_office = verifier.verify(
            CandidateURL(
                title="Sotheby's San Francisco Brokerage",
                url="https://www.sothebysrealty.com/eng/office/san-francisco-brokerage",
                normalized_url="https://www.sothebysrealty.com/eng/office/san-francisco-brokerage",
            ),
            office_target,
            html="""
            <html><head><title>Sotheby's San Francisco Brokerage</title></head>
            <body><h1>San Francisco Brokerage Office</h1>
            <p>Official luxury real estate brokerage office in San Francisco.</p>
            <a href="/eng/contact">Contact</a><a href="/eng/office">Office</a></body></html>
            """,
        )
        assert brokerage_office.business_entity_type == "Brokerage office"
        assert brokerage_office.target_match_status == "Exact fit"
        assert not brokerage_office.rejected

        contact_agent = ContactDiscoveryAgent(guard)
        contact = contact_agent.extract_from_html("https://aurumheights.example", GOOD_DEVELOPER_HTML)
        assert contact.public_email == "sales@aurumheights.example"
        assert contact.email_confidence_score >= 70
        assert contact.whatsapp_url
        assert contact.company_linkedin_url

        form_only = contact_agent.extract_from_html("https://formonly.example", CONTACT_FORM_ONLY_HTML)
        assert form_only.public_email is None
        assert form_only.email_status == "not_found_publicly"
        assert form_only.contact_form_url == "https://formonly.example/contact"
        assert form_only.contact_path_type == "contact_form"
        assert form_only.contact_path_quality == "strong"

        search_contact = contact_agent.extract_from_html("https://weak.example/search", SEARCH_PAGE_HTML)
        assert search_contact.contact_path_type == "weak_generic_url"
        assert search_contact.contact_path_quality == "weak"
        assert search_contact.best_contact_path_type == "weak_generic_url"
        assert search_contact.best_contact_path_quality == "weak"
        newsletter_contact = contact_agent.extract_from_html("https://weak.example", NEWSLETTER_HTML)
        assert newsletter_contact.contact_path_type == "weak_generic_url"
        assert newsletter_contact.contact_path_quality == "weak"
        assert assess_contact_path(contact_path="https://weak.example/search").contact_path_quality == "weak"
        assert (
            assess_contact_path(
                contact_path="https://weak.example/search",
                public_phone="+971 4 555 1000",
                phone_confidence_score=95,
            ).contact_path_type
            == "weak_generic_url"
        )
        assert (
            assess_contact_path(
                contact_path="https://weak.example",
                public_phone="+971 4 555 1000",
                phone_confidence_score=95,
            ).contact_path_type
            == "weak_generic_url"
        )

        crm_contact = contact_agent.extract_from_html("https://crm.example", CRM_FORM_HTML)
        assert crm_contact.contact_path_type == "crm_form"
        assert crm_contact.contact_path_quality == "medium"
        assert crm_contact.contact_path == "https://crm.example/forms/project-lead"
        assert assess_contact_path(contact_path="https://crm.example/forms/project-lead").contact_path_type == "crm_form"

        email_selection = select_best_contact_path(
            public_email="sales@aurumheights.example",
            email_source_url="https://aurumheights.example/contact",
            email_confidence_score=95,
            email_contact_intent="sales_contact",
            contact_path="https://aurumheights.example/search",
        )
        assert email_selection.best_contact_path == "sales@aurumheights.example"
        assert email_selection.best_contact_path_type == "email"
        assert email_selection.best_contact_path_quality == "strong"
        assert classify_email_contact_intent("communications@aurumheights.example") == "media_pr_contact"
        assert classify_email_contact_intent("sales@aurumheights.example") == "sales_contact"
        assert classify_email_contact_intent("enquiries@aurumheights.example") == "sales_contact"
        pr_selection = select_best_contact_path(
            public_email="communications@aurumheights.example",
            email_source_url="https://aurumheights.example/contact",
            email_confidence_score=76,
            email_contact_intent="media_pr_contact",
            contact_form_url="https://aurumheights.example/contact",
        )
        assert pr_selection.best_contact_path == "https://aurumheights.example/contact"
        assert pr_selection.best_contact_path_type == "contact_form"

        phone_contact = contact_agent.extract_from_html("https://phone.example/contact", PHONE_HTML, "United Arab Emirates")
        assert phone_contact.contact_path_type == "phone"
        assert phone_contact.contact_path_quality == "strong"
        assert phone_contact.public_phone
        assert phone_contact.phone_source_url == "https://phone.example/contact"

        whatsapp_contact = contact_agent.extract_from_html("https://wa.example/contact", WHATSAPP_HTML)
        assert whatsapp_contact.contact_path_type == "whatsapp"
        assert whatsapp_contact.contact_path_quality == "strong"
        assert whatsapp_contact.whatsapp_url
        assert whatsapp_contact.whatsapp_source_url == "https://wa.example/contact"

        retry_agent = ContactDiscoveryAgent(guard)
        retry_agent._fetch_html = lambda url: RETRY_REGISTER_HTML if "register-interest" in url else RETRY_HOME_HTML
        retry_target = target.model_copy(update={"max_pages_per_website": 1, "rate_limit_seconds": 0})
        initial_contact = retry_agent.discover(
            "https://retry.example",
            retry_target,
            homepage_html=RETRY_HOME_HTML,
            confirmed=True,
            run_secondary_search=False,
        )
        assert initial_contact.contact_path is None
        retry_contact = retry_agent.retry_missing_contact(
            "https://retry.example",
            retry_target,
            homepage_html=RETRY_HOME_HTML,
            confirmed=True,
        )
        assert retry_contact.contact_path_type == "inquiry_form"
        assert retry_contact.contact_path_quality == "strong"

        main_run_id = create_research_run(guard.conn, run_name="Dubai export quality test", target=target)
        assert get_active_run(guard.conn)["run_id"] == main_run_id

        lead = LeadCreate(
            business_name="Aurum Heights Developments",
            company_name="Aurum Heights Developments",
            clean_company_name="Aurum Heights Developments",
            category="luxury real estate developer",
            website="https://aurumheights.example",
            official_website="https://aurumheights.example",
            official_website_confidence_score=85,
            company_name_confidence_score=90,
            country="United Arab Emirates",
            city="Dubai",
            public_email="sales@aurumheights.example",
            email_source_url="https://aurumheights.example/contact",
            email_confidence_score=95,
            email_verification_status="deliverable",
            contact_path="sales@aurumheights.example",
            contact_path_type="email",
            contact_path_quality="strong",
            validation_status="verified",
            validation_sources=["https://aurumheights.example", "https://aurumheights.example/contact"],
            validation_sources_count=2,
            real_estate_relevance_score=90,
            location_match=True,
            lead_capture_gap="No visible instant response or booking flow.",
            pitch_angle="Respond to buyer inquiries faster and book site visits.",
            suggested_first_message="Short professional message.",
            not_duplicate=True,
            status=LeadStatus.APPROVED,
            audit_status="completed",
        )
        lead_id, duplicate = insert_or_update_lead(guard.conn, lead)
        assert not duplicate
        duplicate_id, duplicate = insert_or_update_lead(
            guard.conn,
            lead.model_copy(update={"business_name": "Aurum Heights Development", "website": "https://aurumheights.example/contact"}),
        )
        assert duplicate and duplicate_id == lead_id
        saved = get_lead(guard.conn, lead_id)
        assert saved and saved["business_name"] == "Aurum Heights Developments"

        score = ScoringService().score(dict(lead.model_dump()), {"has_projects": True, "lead_capture_gap": lead.lead_capture_gap}, {})
        assert score.score >= 70
        assert score.score_breakdown.get("final_score") == score.score

        blocked_audit_score = ScoringService().score(
            dict(lead.model_dump()),
            {"load_status": "blocked", "has_projects": True, "lead_capture_gap": lead.lead_capture_gap},
            {},
        )
        assert blocked_audit_score.score <= 70

        no_contact_lead = dict(lead.model_dump())
        no_contact_lead.update(
            {
                "public_email": None,
                "email_confidence_score": 0,
                "public_phone": None,
                "phone_confidence_score": 0,
                "whatsapp_url": None,
                "whatsapp_link": None,
                "contact_form_url": None,
                "contact_page_url": None,
                "contact_path": None,
                "contact_path_type": None,
                "contact_path_quality": None,
            }
        )
        no_contact_score = ScoringService().score(no_contact_lead, {"load_status": "completed", "has_projects": True}, {})
        assert no_contact_score.score <= 60
        assert no_contact_score.category != "Hot lead"

        intelligence_service = AccountIntelligenceService()
        intelligence = intelligence_service.generate(
            dict(lead.model_dump()),
            audit={
                "has_projects": True,
                "has_contact_form": True,
                "has_booking": False,
                "has_automation_indicators": False,
                "lead_capture_gap": lead.lead_capture_gap,
                "summary": "Premium project pages with no visible booking automation.",
            },
            pitch={"suggested_pitch_angle": lead.pitch_angle},
            html=GOOD_DEVELOPER_HTML,
        )
        assert intelligence.icp.icp_fit_score >= 85
        assert intelligence.icp.icp_fit_grade in {"A+", "A"}
        assert any(trigger.trigger_type == "active_project_pages" for trigger in intelligence.triggers)
        assert any(evidence.field_name == "company_name" for evidence in intelligence.evidence)
        assert intelligence.brief.account_brief
        assert intelligence.offer.best_offer_match
        assert intelligence.strategy.first_outreach_message
        assert len(intelligence.strategy.discovery_questions) == 3
        assert intelligence.lead_tier == "Tier 1: Contact immediately"

        weak_intelligence = intelligence_service.generate(no_contact_lead, audit={}, pitch={}, html="")
        assert weak_intelligence.contact_confidence_score < intelligence.contact_confidence_score
        assert weak_intelligence.lead_tier != "Tier 1: Contact immediately"
        assert "no valid contact path" in weak_intelligence.do_not_contact_flags
        rejected_intelligence = intelligence_service.generate(
            {**dict(lead.model_dump()), "status": "rejected", "validation_status": "rejected"},
            audit={"has_projects": True},
            pitch={"suggested_pitch_angle": lead.pitch_angle},
            html=GOOD_DEVELOPER_HTML,
        )
        assert rejected_intelligence.lead_tier == "Reject: do not contact"

        agent_result = AccountIntelligenceAgent(guard).generate_for_lead(lead_id, html=GOOD_DEVELOPER_HTML)
        assert agent_result["lead_tier"] == "Tier 1: Contact immediately"
        saved_intelligence = get_lead(guard.conn, lead_id)
        assert saved_intelligence["icp_fit_score"] >= 85
        assert saved_intelligence["account_brief"]
        assert saved_intelligence["best_offer_match"]
        assert list_evidence_records(guard.conn, lead_id)
        assert list_trigger_records(guard.conn, lead_id)
        assert "scrap" not in (saved_intelligence.get("first_outreach_message") or "").lower()
        assert "personal linkedin" not in (saved_intelligence.get("first_outreach_message") or "").lower()

        update_lead_fields(
            guard.conn,
            lead_id,
            {
                "decision_maker_name": "Riya Sharma",
                "decision_maker_title": "CEO",
            },
        )
        social_service = SocialEnrichmentService(guard)
        fetched_social_urls = []

        def fake_social_fetch(url: str) -> str:
            fetched_social_urls.append(url)
            return SOCIAL_TEAM_HTML if "team" in url else SOCIAL_HTML

        social_service._fetch_html = fake_social_fetch
        social_service.search_connector.search = lambda query, limit=5, country="Global", **kwargs: [
            SearchResult(
                title="Riya Sharma - Aurum Heights",
                url="https://www.linkedin.com/in/riya-sharma-aurum",
                snippet="Aurum Heights Developments leadership",
                query=query,
            ),
            SearchResult(
                title="Random Similar Name",
                url="https://www.instagram.com/random_lifestyle_profile",
                snippet="Travel and lifestyle",
                query=query,
            ),
        ]
        social_agent = SocialEnrichmentAgent(guard)
        social_agent.service = social_service
        social_result = social_agent.enrich_lead(lead_id, confirmed=True, use_search=True)
        assert social_result["company_linkedin_confidence"] >= 90
        assert social_result["company_linkedin_url"] == "https://www.linkedin.com/company/aurum-heights"
        assert social_result["company_instagram_confidence"] >= 90
        assert social_result["company_instagram_url"] == "https://www.instagram.com/aurumheights"
        assert social_result["decision_maker_linkedin_url"] == "https://www.linkedin.com/in/riya-sharma-aurum"
        assert 50 <= social_result["decision_maker_linkedin_confidence"] < 85
        assert social_result["decision_maker_profile_status"] == "needs_manual_review"
        assert social_result["decision_maker_instagram_url"] is None
        assert not any("linkedin.com/in/" in url or "instagram.com/" in url for url in fetched_social_urls)

        rejected = LeadCreate(
            business_name="Random Blog",
            category="blog",
            website="https://blog.example",
            official_website_confidence_score=20,
            company_name_confidence_score=90,
            real_estate_relevance_score=10,
            validation_status="rejected",
            status=LeadStatus.REJECTED,
            not_duplicate=True,
        )
        insert_or_update_lead(guard.conn, rejected)

        needs_review = LeadCreate(
            business_name="Form Only Estates",
            company_name="Form Only Estates",
            company_name_confidence_score=55,
            category="luxury real estate developer",
            website="https://formonly.example",
            official_website="https://formonly.example",
            official_website_confidence_score=75,
            country="United Arab Emirates",
            city="Dubai",
            contact_form_url="https://formonly.example/contact",
            contact_path="https://formonly.example/contact",
            contact_path_type="contact_form",
            contact_path_quality="strong",
            validation_status="partially_verified",
            validation_sources=["https://formonly.example", "https://formonly.example/contact"],
            validation_sources_count=2,
            real_estate_relevance_score=80,
            location_match=True,
            lead_capture_gap="Contact form exists but follow-up automation is unclear.",
            pitch_angle="Improve inquiry routing and site-visit booking.",
            not_duplicate=True,
            status=LeadStatus.NEEDS_REVIEW,
        )
        insert_or_update_lead(guard.conn, needs_review)

        records = get_full_lead_records(guard.conn)
        assert len(records) >= 2

        exporter = ExportAgent(guard)
        exporter.service = ExportService(tmp_path)
        exporter.ceo_report_service = CeoReportService(tmp_path)
        csv_path = exporter.export_by_scope(
            "csv",
            lead_ids=[lead_id],
            filename="approved_test",
            mark_exported=False,
            enforce_quality=False,
        )
        docx_path = exporter.export_by_scope(
            "docx",
            lead_ids=[lead_id],
            filename="approved_test",
            mark_exported=False,
            enforce_quality=False,
        )
        needs_review_path = exporter.export_needs_manual_review("csv", filename="needs_manual_review")
        rejected_path = exporter.export_rejected("csv", filename="rejected_leads")
        tier_1_path = exporter.export_tier_1("csv", filename="tier_1_leads")
        ceo_report_path = exporter.export_ceo_report(filename="ceo_research_report_test.docx")
        assert csv_path.exists() and csv_path.stat().st_size > 0
        assert docx_path.exists() and docx_path.stat().st_size > 0
        assert needs_review_path.exists() and needs_review_path.stat().st_size > 0
        assert rejected_path.exists() and rejected_path.stat().st_size > 0
        assert tier_1_path.exists() and tier_1_path.stat().st_size > 0
        assert ceo_report_path.exists() and ceo_report_path.stat().st_size > 0
        assert "Random Blog" not in csv_path.read_text(encoding="utf-8-sig")
        assert "Aurum Heights" in tier_1_path.read_text(encoding="utf-8-sig")
        csv_text = csv_path.read_text(encoding="utf-8-sig")
        assert "https://www.linkedin.com/company/aurum-heights" in csv_text
        assert "https://www.linkedin.com/in/riya-sharma-aurum" not in csv_text
        update_lead_fields(guard.conn, lead_id, {"decision_maker_profile_status": "approved"})
        approved_social_csv = exporter.export_by_scope(
            "csv",
            lead_ids=[lead_id],
            filename="approved_social_profile_test",
            mark_exported=False,
            enforce_quality=False,
        )
        assert "https://www.linkedin.com/in/riya-sharma-aurum" in approved_social_csv.read_text(encoding="utf-8-sig")
        from docx import Document

        report_text = "\n".join(paragraph.text for paragraph in Document(ceo_report_path).paragraphs)
        assert "Aurum Heights" in report_text
        assert "Random Blog" not in report_text

        phase5_old_run_id = create_research_run(
            guard.conn,
            run_name="phase5 old run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=1,
            status="completed",
        )
        phase5_current_run_id = create_research_run(
            guard.conn,
            run_name="phase5 current run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=1,
            status="running",
        )

        def make_phase5_lead(name: str, domain: str, *, run_id: int, **overrides) -> int:
            phone_tail = str(sum(ord(ch) for ch in domain) % 9000 + 1000)
            data = {
                "business_name": name,
                "company_name": f"{name} | Luxury Real Estate Developer Dubai",
                "clean_company_name": name,
                "company_name_confidence_score": 90,
                "category": "luxury real estate developer",
                "business_category": "luxury real estate developer",
                "target_type": "developer",
                "business_entity_type": "Real estate developer",
                "target_match_status": "Exact fit",
                "contact_review_note": "",
                "website": f"https://{domain}",
                "official_website": f"https://{domain}",
                "official_website_confidence_score": 90,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "contact_form_url": f"https://{domain}/contact",
                "public_email": f"sales@{domain}",
                "email_source_url": f"https://{domain}/contact",
                "email_confidence_score": 95,
                "email_contact_intent": "sales_contact",
                "public_phone": f"+971 4 555 {phone_tail}",
                "phone_status": "valid",
                "phone_source_url": f"https://{domain}/contact",
                "phone_confidence_score": 95,
                "best_contact_path": f"sales@{domain}",
                "best_contact_path_type": "email",
                "best_contact_path_quality": "strong",
                "best_contact_source_url": f"https://{domain}/contact",
                "contact_path": f"sales@{domain}",
                "contact_path_type": "email",
                "contact_path_quality": "strong",
                "company_linkedin_url": f"https://www.linkedin.com/company/{domain.split('.')[0]}",
                "instagram_url": f"https://instagram.com/{domain.split('.')[0]}",
                "validation_status": "verified",
                "validation_sources": [f"https://{domain}", f"https://{domain}/contact"],
                "validation_sources_count": 2,
                "confidence_score": 90,
                "real_estate_relevance_score": 90,
                "high_ticket_score": 88,
                "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
                "pitch_angle": "Improve speed-to-lead and appointment routing for project inquiries.",
                "suggested_first_message": "captcha blocked scraping stack trace",
                "first_outreach_message": "captcha blocked scraping stack trace",
                "follow_up_message_1": "Happy to share a short workflow idea for your inquiry process.",
                "discovery_questions": ["How fast do new buyer inquiries get routed?", "Where do site visits get booked?"],
                "lead_tier": "Tier 1: Contact immediately",
                "account_brief": f"{name} is a luxury developer in Dubai with active project inquiry paths.",
                "safe_summary": "Public inquiry journey was reviewed from public business information.",
                "effort_level_reached": 5,
                "processing_completion_status": "complete",
                "location_match": True,
                "not_duplicate": True,
                "not_aggregator_only": True,
                "status": LeadStatus.APPROVED,
                "first_seen_run_id": run_id,
                "last_seen_run_id": run_id,
                "current_run_id": run_id,
            }
            data.update(overrides)
            lead = LeadCreate(**data)
            created_id, _ = insert_or_update_lead(guard.conn, lead)
            return created_id

        old_lead_id = make_phase5_lead("Old Export Estates", "oldexport.example", run_id=phase5_old_run_id)
        current_lead_id = make_phase5_lead("Fresh Export Estates", "freshexport.example", run_id=phase5_current_run_id)
        already_exported_id = make_phase5_lead(
            "Already Exported Estates",
            "alreadyexported.example",
            run_id=phase5_current_run_id,
            export_status="exported",
            updated_since_last_export=False,
            last_exported_at="2026-05-01T00:00:00+00:00",
            export_count=1,
        )
        updated_exported_id = make_phase5_lead(
            "Updated Export Estates",
            "updatedexport.example",
            run_id=phase5_current_run_id,
            export_status="updated_after_export",
            updated_since_last_export=True,
            last_exported_at="2026-05-01T00:00:00+00:00",
            export_count=1,
        )
        invalid_dm_id = make_phase5_lead(
            "Invalid DM Estates",
            "invaliddm.example",
            run_id=phase5_current_run_id,
            decision_maker_name="Market Update 2026",
            decision_maker_title="Founder",
            decision_maker_confidence_score=30,
        )
        invalid_phone_id = make_phase5_lead(
            "Invalid Phone Estates",
            "invalidphone.example",
            run_id=phase5_current_run_id,
            phone_status="invalid",
            phone_confidence_score=20,
        )

        current_scope_records = get_leads_for_export(
            guard.conn,
            export_scope="current_run_only",
            selected_run_id=phase5_current_run_id,
        )
        current_scope_names = {record["lead"]["clean_company_name"] for record in current_scope_records}
        assert "Fresh Export Estates" in current_scope_names
        assert "Old Export Estates" not in current_scope_names
        assert "Already Exported Estates" not in current_scope_names
        updated_scope_records = get_leads_for_export(guard.conn, export_scope="updated_since_last_export")
        assert updated_exported_id in {int(record["lead"]["id"]) for record in updated_scope_records}
        try:
            get_leads_for_export(guard.conn, export_scope="all_approved_reexport")
            assert False, "all_approved_reexport should require explicit confirmation"
        except PermissionError:
            pass

        simple_csv_path = exporter.export_simple_sales(
            "csv",
            export_scope="current_run_only",
            selected_run_id=phase5_current_run_id,
            filename="phase5_simple_sales",
        )
        simple_text = simple_csv_path.read_text(encoding="utf-8-sig")
        assert "Fresh Export Estates" in simple_text
        assert "Old Export Estates" not in simple_text
        assert "Already Exported Estates" not in simple_text
        assert "Invalid DM Estates" not in simple_text
        assert "Invalid Phone Estates" not in simple_text
        assert "Official Website Confidence" not in simple_text
        assert "Score Breakdown" not in simple_text
        lowered_simple = simple_text.lower()
        assert "captcha" not in lowered_simple
        assert "scrap" not in lowered_simple
        assert "bypass" not in lowered_simple
        assert "Hey Fresh Export Estates team" in simple_text

        exported_fresh = get_lead(guard.conn, current_lead_id)
        assert exported_fresh["export_status"] == "exported"
        assert int(exported_fresh["export_count"] or 0) == 1
        assert not bool(exported_fresh["updated_since_last_export"])
        assert exported_fresh["last_export_id"]

        simple_docx_path = exporter.export_simple_sales(
            "docx",
            export_scope="selected_leads_only",
            selected_lead_ids=[updated_exported_id],
            allow_reexport=True,
            selected_run_id=phase5_current_run_id,
            filename="phase5_simple_sales_docx",
        )
        docx_text = "\n".join(paragraph.text for paragraph in Document(simple_docx_path).paragraphs)
        assert "Simple Sales Export" in docx_text
        assert "Run ID:" in docx_text
        assert "Export Scope:" in docx_text
        assert "Updated Export Estates" in docx_text
        assert "Fresh Export Estates" not in docx_text

        internal_csv_path = exporter.export_internal_research(
            export_scope="selected_leads_only",
            selected_lead_ids=[updated_exported_id],
            allow_reexport=True,
            selected_run_id=phase5_current_run_id,
            filename="phase5_internal_research",
        )
        internal_text = internal_csv_path.read_text(encoding="utf-8-sig")
        assert "Official Website Confidence" in internal_text
        assert "Score Breakdown" in internal_text

        sales_action_run_id = create_research_run(
            guard.conn,
            run_name="sales action export run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=2,
            status="running",
        )
        sales_action_email_id = make_phase5_lead(
            "Sales Action Email Estates",
            "salesactionemail.example",
            run_id=sales_action_run_id,
        )
        sales_action_phone_id = make_phase5_lead(
            "Sales Action Phone Estates",
            "salesactionphone.example",
            run_id=sales_action_run_id,
            public_email=None,
            email_status="not_found_publicly",
            email_source_url=None,
            email_confidence_score=0,
            email_contact_intent="weak_contact",
            public_phone="+971 4 555 7777",
            phone_status="valid",
            phone_confidence_score=95,
            best_contact_path="+971 4 555 7777",
            best_contact_path_type="phone",
            best_contact_path_quality="strong",
            best_contact_source_url="https://salesactionphone.example/contact",
            contact_path="+971 4 555 7777",
            contact_path_type="phone",
            contact_path_quality="strong",
        )
        make_phase5_lead(
            "Sales Action Media Estates",
            "salesactionmedia.example",
            run_id=sales_action_run_id,
            public_email="communications@salesactionmedia.example",
            email_status="media_pr_contact",
            email_contact_intent="media_pr_contact",
            email_confidence_score=90,
            public_phone="+971 4 555 7788",
            phone_status="valid",
            phone_confidence_score=95,
            best_contact_path="communications@salesactionmedia.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            contact_path="communications@salesactionmedia.example",
            contact_path_type="email",
            contact_path_quality="strong",
        )
        make_phase5_lead(
            "Sales Action Form Estates",
            "salesactionform.example",
            run_id=sales_action_run_id,
            public_email="",
            email_status="not_found_publicly",
            email_source_url=None,
            email_confidence_score=0,
            email_contact_intent="weak_contact",
            public_phone="",
            phone_status="invalid_or_not_found",
            phone_confidence_score=0,
            best_contact_path="https://salesactionform.example/contact",
            best_contact_path_type="contact_form",
            best_contact_path_quality="strong",
            best_contact_source_url="https://salesactionform.example/contact",
            contact_path="https://salesactionform.example/contact",
            contact_path_type="contact_form",
            contact_path_quality="strong",
        )
        make_phase5_lead(
            "Sales Action Review Estates",
            "salesactionreview.example",
            run_id=sales_action_run_id,
            validation_status="partially_verified",
            best_contact_path_quality="medium",
            contact_path_quality="medium",
        )
        make_phase5_lead(
            "Sales Action Rejected Estates",
            "salesactionrejected.example",
            run_id=sales_action_run_id,
            status=LeadStatus.REJECTED,
            rejection_type="system_rejected",
            rejection_reason="Quality gate rejected.",
        )
        make_phase5_lead(
            "Sales Action Duplicate Estates",
            "salesactionduplicate.example",
            run_id=sales_action_run_id,
            is_duplicate_of=sales_action_email_id,
            not_duplicate=False,
        )
        make_phase5_lead(
            "Sales Action Already Exported Estates",
            "salesactionalreadyexported.example",
            run_id=sales_action_run_id,
            export_status="exported",
            updated_since_last_export=False,
            last_exported_at="2026-05-01T00:00:00+00:00",
            export_count=1,
        )
        make_phase5_lead(
            "Sales Action Invalid Phone Estates",
            "salesactioninvalidphone.example",
            run_id=sales_action_run_id,
            phone_status="invalid",
            phone_confidence_score=20,
        )
        make_phase5_lead(
            "Sales Action Invalid DM Estates",
            "salesactioninvaliddm.example",
            run_id=sales_action_run_id,
            decision_maker_name="Market Update 2026",
            decision_maker_title="Founder",
            decision_maker_confidence_score=30,
        )
        make_phase5_lead(
            "Sales Action Adjacent Brokerage",
            "salesactionadjacent.example",
            run_id=sales_action_run_id,
            business_entity_type="Premium brokerage",
            target_match_status="Good adjacent fit",
            target_type="developer",
            business_category="premium real estate brokerage",
        )
        make_phase5_lead(
            "Sales Action Individual Agent",
            "salesactionindividual.example",
            run_id=sales_action_run_id,
            business_entity_type="Individual luxury agent",
            target_match_status="Needs review",
            target_type="developer",
            business_category="luxury real estate agent",
        )
        corporate_note = build_contact_review_note(
            {
                "business_entity_type": "Brokerage office",
                "official_website": "https://branchphone.example",
                "public_phone": "+1 800 555 1212",
                "phone_source_url": "https://branchphone.example/contact",
                "best_contact_path_type": "phone",
            }
        )
        assert "corporate/general" in corporate_note
        make_phase5_lead(
            "Sales Action Branch Phone",
            "branchphone.example",
            run_id=sales_action_run_id,
            country="United Arab Emirates",
            city="Dubai",
            business_entity_type="Brokerage office",
            target_match_status="Exact fit",
            target_type="premium brokerage",
            business_category="premium real estate brokerage",
            public_email=None,
            email_status="not_found_publicly",
            email_source_url=None,
            email_confidence_score=0,
            email_contact_intent="weak_contact",
            public_phone="+1 800 555 1212",
            phone_status="valid",
            phone_confidence_score=95,
            phone_source_url="https://branchphone.example/contact",
            best_contact_path="+1 800 555 1212",
            best_contact_path_type="phone",
            best_contact_path_quality="strong",
            best_contact_source_url="https://branchphone.example/contact",
            contact_path="+1 800 555 1212",
            contact_path_type="phone",
            contact_path_quality="strong",
            contact_review_note=corporate_note,
        )
        leaddevelopment_id = make_phase5_lead(
            "Lead",
            "leaddevelopment.ae",
            run_id=sales_action_run_id,
            company_name="Lead",
            clean_company_name="Lead",
            raw_company_title="Lead",
        )
        make_phase5_lead(
            "Example Corporation",
            "opr.ae",
            run_id=sales_action_run_id,
            company_name="Example Corporation",
            clean_company_name="Example Corporation",
            raw_company_title="Off-Plan Properties for Sale in Dubai | New Projects from Top Developers",
        )
        make_phase5_lead(
            "Dubai Real Estate Listicle",
            "dubailisticle.example",
            run_id=sales_action_run_id,
            status=LeadStatus.REJECTED,
            validation_status="rejected",
            business_entity_type="Unknown / needs review",
            target_match_status="Not a fit",
            rejection_type="system_rejected",
            rejection_reason="Aggregator/listicle result rejected.",
        )
        make_phase5_lead(
            "Adelaide Wrong Market Homes",
            "adelaidewrongmarket.example",
            run_id=sales_action_run_id,
            country="Australia",
            city="Adelaide",
        )
        gov_email_id = make_phase5_lead(
            "Rossdale Homes",
            "belleproperty.com",
            run_id=sales_action_run_id,
            public_email="enquiries@oaic.gov.au",
            email_source_url="https://belleproperty.com/contact",
            public_phone="",
            phone_status="invalid_or_not_found",
            phone_confidence_score=0,
            contact_form_url="",
            best_contact_path="enquiries@oaic.gov.au",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            best_contact_source_url="https://belleproperty.com/contact",
            contact_path="enquiries@oaic.gov.au",
            contact_path_type="email",
            contact_path_quality="strong",
        )
        cross_domain_id = make_phase5_lead(
            "GRD Off Plan Dubai",
            "grdoffplan.com",
            run_id=sales_action_run_id,
            public_email="info@ghaderiestate.com",
            email_source_url="https://grdoffplan.com/contact",
            public_phone="",
            phone_status="invalid_or_not_found",
            phone_confidence_score=0,
            contact_form_url="",
            best_contact_path="info@ghaderiestate.com",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            best_contact_source_url="https://grdoffplan.com/contact",
            contact_path="info@ghaderiestate.com",
            contact_path_type="email",
            contact_path_quality="strong",
        )
        assert contact_trust_level(get_lead(guard.conn, gov_email_id)) == "untrusted"
        assert "Email domain does not match" in contact_trust_reason(get_lead(guard.conn, gov_email_id))
        assert contact_trust_level(get_lead(guard.conn, cross_domain_id)) == "untrusted"
        sales_action_csv_path = exporter.export_sales_action(
            "csv",
            export_scope="current_run_only",
            selected_run_id=sales_action_run_id,
            filename="phase_sales_action_export",
        )
        with sales_action_csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            sales_action_rows = list(csv.DictReader(handle))
        assert sales_action_rows
        assert list(sales_action_rows[0].keys()) == SALES_ACTION_COLUMNS
        sales_action_text = sales_action_csv_path.read_text(encoding="utf-8-sig")
        assert "Sales Action Email Estates" in sales_action_text
        assert "Sales Action Phone Estates" in sales_action_text
        assert "Sales Action Rejected Estates" not in sales_action_text
        assert "Dubai Real Estate Listicle" not in sales_action_text
        assert "Adelaide Wrong Market Homes" not in sales_action_text
        assert "oaic.gov.au" not in sales_action_text
        assert "ghaderiestate.com" not in sales_action_text
        assert "GRD Off Plan Dubai" not in sales_action_text
        assert "Rossdale Homes" not in sales_action_text
        assert "Sales Action Duplicate Estates" not in sales_action_text
        assert "Sales Action Already Exported Estates" not in sales_action_text
        assert "Sales Action Invalid Phone Estates" not in sales_action_text
        assert "Sales Action Invalid DM Estates" not in sales_action_text
        assert "Sales Action Individual Agent" not in sales_action_text
        assert "Market Update 2026" not in sales_action_text
        assert "Example Corporation" not in sales_action_text
        assert "Raw Company Title" not in sales_action_text
        assert "Score Breakdown" not in sales_action_text
        assert "Official Website Confidence" not in sales_action_text
        assert "validation_status" not in sales_action_text
        assert "contact_path_quality" not in sales_action_text
        assert "email_confidence" not in sales_action_text
        assert "phone_confidence" not in sales_action_text
        assert "export_quality_status" not in sales_action_text
        assert "processing_completion_status" not in sales_action_text
        assert "cooldown" not in sales_action_text.lower()
        assert "existing_record_reused" not in sales_action_text
        assert "Reprocessing skipped" not in sales_action_text
        assert "Business Entity Type" in sales_action_text
        assert "Target Match" in sales_action_text
        assert "captcha" not in sales_action_text.lower()
        assert "stack trace" not in sales_action_text.lower()
        assert "Hey Sales Action Email Estates team" in sales_action_text
        assert exporter.last_export_summary["skipped_wrong_market"] >= 1
        assert exporter.last_export_summary["skipped_bad_contact"] >= 1
        row_by_name = {row["Company"]: row for row in sales_action_rows}
        assert row_by_name["Sales Action Email Estates"]["Company"] == "Sales Action Email Estates"
        assert "Lead" not in row_by_name
        assert row_by_name["Lead Development"]["Website"] == "https://leaddevelopment.ae"
        assert row_by_name["OPR"]["Website"] == "https://opr.ae"
        assert row_by_name["Sales Action Email Estates"]["Business Entity Type"] == "Real estate developer"
        assert row_by_name["Sales Action Email Estates"]["Target Match"] == "Exact fit"
        assert row_by_name["Sales Action Email Estates"]["Contact Method"] == "Email"
        assert row_by_name["Sales Action Email Estates"]["Contact Details"] == "sales@salesactionemail.example"
        assert row_by_name["Sales Action Email Estates"]["Lead Usefulness"] == "Ready to contact"
        assert row_by_name["Sales Action Phone Estates"]["Contact Method"] == "Phone"
        assert row_by_name["Sales Action Phone Estates"]["Contact Details"] == "+971 4 555 7777"
        assert row_by_name["Sales Action Media Estates"]["Contact Method"] == "Phone"
        assert "Media/PR inbox" not in row_by_name["Sales Action Media Estates"]["What To Check Before Contacting"], row_by_name[
            "Sales Action Media Estates"
        ]
        assert "email" not in row_by_name["Sales Action Media Estates"]["What To Check Before Contacting"].lower()
        assert row_by_name["Sales Action Form Estates"]["Contact Method"] == "Website contact form"
        assert row_by_name["Sales Action Form Estates"]["Lead Usefulness"] == "Ready to contact"
        assert row_by_name["Sales Action Form Estates"]["Best Next Action"] == "Submit a short inquiry through the website form."
        assert row_by_name["Sales Action Adjacent Brokerage"]["Target Match"] == "Good adjacent fit"
        assert row_by_name["Sales Action Branch Phone"]["Business Entity Type"] == "Brokerage office"
        assert "corporate/general number" in row_by_name["Sales Action Branch Phone"]["What To Check Before Contacting"]
        assert row_by_name["Sales Action Branch Phone"]["Lead Usefulness"] == "Review before contact"
        assert row_by_name["Sales Action Review Estates"]["Lead Usefulness"] == "Review before contact"
        assert "Looks like a real company" in row_by_name["Sales Action Review Estates"]["What To Check Before Contacting"]
        reused_plain_rows = build_plain_sales_rows(
            [{"lead": get_lead(guard.conn, leaddevelopment_id), "result_status": "existing_record_reused"}],
            include_do_not_contact=True,
        )
        assert reused_plain_rows[0]["Company"] == "Lead Development"
        assert reused_plain_rows[0]["What To Check Before Contacting"] == "Existing saved record reused. Check details once before outreach."
        medium_contact_rows = build_plain_sales_rows(
            [
                {
                    "lead": {
                        "clean_company_name": "Medium Contact Estates",
                        "official_website": "https://mediumcontact.example",
                        "business_category": "luxury real estate developer",
                        "city": "Dubai",
                        "country": "United Arab Emirates",
                        "public_email": "info@mediumcontact.example",
                        "best_contact_path": "info@mediumcontact.example",
                        "best_contact_path_type": "email",
                        "best_contact_path_quality": "medium",
                        "validation_status": "partially_verified",
                        "status": LeadStatus.NEEDS_REVIEW.value,
                    }
                }
            ],
            include_do_not_contact=True,
        )
        assert "Contact method may be usable" in medium_contact_rows[0]["What To Check Before Contacting"]
        old_strict = export_service_module.STRICT_TARGET_MATCH
        export_service_module.STRICT_TARGET_MATCH = True
        try:
            strict_rows = build_plain_sales_rows(
                [
                    {
                        "lead": {
                            "clean_company_name": "Strict Adjacent Brokerage",
                            "official_website": "https://strictadjacent.example",
                            "business_category": "premium real estate brokerage",
                            "target_type": "developer",
                            "business_entity_type": "Premium brokerage",
                            "target_match_status": "Good adjacent fit",
                            "public_email": "sales@strictadjacent.example",
                            "email_confidence_score": 95,
                            "email_contact_intent": "sales_contact",
                            "best_contact_path": "sales@strictadjacent.example",
                            "best_contact_path_type": "email",
                            "best_contact_path_quality": "strong",
                            "validation_status": "verified",
                            "status": LeadStatus.NEEDS_REVIEW.value,
                        }
                    }
                ],
                include_do_not_contact=False,
            )
            assert strict_rows == []
        finally:
            export_service_module.STRICT_TARGET_MATCH = old_strict
        sales_action_docx_path = exporter.export_sales_action(
            "docx",
            export_scope="selected_leads_only",
            selected_run_id=sales_action_run_id,
            selected_lead_ids=[sales_action_phone_id],
            allow_reexport=True,
            filename="phase_sales_action_export_docx",
        )
        sales_action_docx_text = "\n".join(paragraph.text for paragraph in Document(sales_action_docx_path).paragraphs)
        assert "Action Records Export" in sales_action_docx_text
        assert "Sales Action Phone Estates" in sales_action_docx_text
        assert "Raw Company Title" not in sales_action_docx_text
        plain_ready_rows = build_plain_sales_rows(
            get_full_lead_records(guard.conn, lead_ids=[sales_action_email_id]),
            include_do_not_contact=True,
        )
        assert plain_ready_rows[0]["Lead Usefulness"] == "Ready to contact"
        debug_word_rows = build_plain_sales_rows(
            [
                {
                    "lead": {
                        "clean_company_name": "Debug Word Estates",
                        "official_website": "https://debugword.example",
                        "business_category": "luxury real estate developer",
                        "city": "Dubai",
                        "country": "United Arab Emirates",
                        "public_email": "sales@debugword.example",
                        "email_contact_intent": "sales_contact",
                        "best_contact_path": "sales@debugword.example",
                        "best_contact_path_type": "email",
                        "best_contact_path_quality": "strong",
                        "validation_status": "verified",
                        "status": LeadStatus.NEEDS_REVIEW.value,
                        "contact_review_note": "cooldown strict quality filter validation_status",
                        "suggested_first_message": "Passed strict quality filter; rejected because cooldown.",
                    }
                }
            ],
            include_do_not_contact=True,
        )
        debug_word_text = " ".join(debug_word_rows[0].values()).lower()
        assert "strict quality filter" not in debug_word_text
        assert "validation_status" not in debug_word_text
        assert "cooldown" not in debug_word_text
        save_for_later_sales_rows = build_plain_sales_rows(
            [
                {
                    "lead": {
                        "clean_company_name": "No Contact Save Later",
                        "official_website": "https://nocontactsavelater.example",
                        "business_category": "luxury real estate developer",
                        "city": "Dubai",
                        "country": "United Arab Emirates",
                        "validation_status": "verified",
                        "status": LeadStatus.NEEDS_REVIEW.value,
                    }
                }
            ],
            include_do_not_contact=False,
        )
        assert save_for_later_sales_rows == []
        assert plain_validation_status("verified") == "Company and website look verified."
        assert plain_contact_quality("strong") == "Contact method looks usable."

        canonical_run_id = create_research_run(
            guard.conn,
            run_name="canonical merge run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=5,
            status="running",
        )
        system_rejected_id = make_phase5_lead(
            "Emaar Style Canonical",
            "emaarcanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            validation_status="weak",
            public_email="",
            public_phone="",
            contact_form_url="",
            best_contact_path="",
            best_contact_path_type="none",
            best_contact_path_quality="none",
            contact_path="",
            contact_path_type="none",
            contact_path_quality="none",
            has_contact_path=False,
            rejection_type="system_rejected",
            rejection_reason="no contact path",
            export_quality_status="rejected",
            export_quality_notes="No contact path.",
            lead_tier="Reject: do not contact",
        )
        duplicate_upgrade_id = make_phase5_lead(
            "Emaar Style Canonical",
            "emaarcanonical.example",
            run_id=canonical_run_id,
            public_email="sales@emaarcanonical.example",
            email_source_url="https://emaarcanonical.example/contact",
            best_contact_path="sales@emaarcanonical.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            contact_path="sales@emaarcanonical.example",
            contact_path_type="email",
            contact_path_quality="strong",
            validation_status="verified",
        )
        assert duplicate_upgrade_id == system_rejected_id
        upgraded = get_lead(guard.conn, system_rejected_id)
        assert upgraded["status"] == LeadStatus.NEEDS_REVIEW.value
        assert upgraded["rejection_type"] in {None, ""}
        assert upgraded["rejection_reason"] in {None, ""}
        assert upgraded["best_contact_path"] == "sales@emaarcanonical.example"
        assert upgraded["best_contact_path_quality"] == "strong"
        assert "Status upgraded to needs_review" in upgraded["merge_notes"]
        combined_notes = " ".join(
            str(upgraded.get(key) or "")
            for key in ["merge_notes", "export_quality_notes", "review_notes", "notes"]
        ).lower()
        assert "passed strict lead quality filter; rejected" not in combined_notes

        weak_validation_id = make_phase5_lead(
            "Weak Validation Canonical",
            "weakvalidationcanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            validation_status="weak",
            rejection_type="system_rejected",
            rejection_reason="validation is weak",
            export_quality_status="rejected",
            lead_tier="Reject: do not contact",
        )
        weak_validation_duplicate_id = make_phase5_lead(
            "Weak Validation Canonical",
            "weakvalidationcanonical.example",
            run_id=canonical_run_id,
            public_email="sales@weakvalidationcanonical.example",
            best_contact_path="sales@weakvalidationcanonical.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            validation_status="verified",
        )
        assert weak_validation_duplicate_id == weak_validation_id
        weak_validation_upgraded = get_lead(guard.conn, weak_validation_id)
        assert weak_validation_upgraded["status"] == LeadStatus.NEEDS_REVIEW.value
        assert weak_validation_upgraded["rejection_type"] in {None, ""}
        assert "Status upgraded to needs_review" in weak_validation_upgraded["merge_notes"]

        sobha_style_id = make_phase5_lead(
            "Sobha Style Canonical",
            "sobhastylecanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            validation_status="verified",
            public_email="",
            public_phone="",
            contact_form_url="",
            best_contact_path="",
            best_contact_path_type="none",
            best_contact_path_quality="none",
            contact_path="",
            contact_path_type="none",
            contact_path_quality="none",
            has_contact_path=False,
            rejection_type="system_rejected",
            rejection_reason="no contact path",
            export_quality_status="rejected",
            lead_tier="Reject: do not contact",
        )
        sobha_duplicate_id = make_phase5_lead(
            "Sobha Style Canonical",
            "sobhastylecanonical.example",
            run_id=canonical_run_id,
            public_email="",
            email_status="not_found_publicly",
            whatsapp_url="https://wa.me/971555555555",
            whatsapp_source_url="https://sobhastylecanonical.example/contact",
            best_contact_path="https://wa.me/971555555555",
            best_contact_path_type="whatsapp",
            best_contact_path_quality="strong",
            best_contact_source_url="https://sobhastylecanonical.example/contact",
            contact_path="https://wa.me/971555555555",
            contact_path_type="whatsapp",
            contact_path_quality="strong",
            validation_status="verified",
        )
        assert sobha_duplicate_id == sobha_style_id
        sobha_upgraded = get_lead(guard.conn, sobha_style_id)
        assert sobha_upgraded["status"] == LeadStatus.NEEDS_REVIEW.value
        assert sobha_upgraded["best_contact_path_type"] == "whatsapp"
        assert sobha_upgraded["best_contact_path_quality"] == "strong"

        manual_rejected_id = make_phase5_lead(
            "Manual Reject Canonical",
            "manualrejectcanonical.example",
            run_id=canonical_run_id,
        )
        save_review(guard.conn, manual_rejected_id, status="rejected", notes="User rejected after review.")
        manual_duplicate_id = make_phase5_lead(
            "Manual Reject Canonical",
            "manualrejectcanonical.example",
            run_id=canonical_run_id,
            public_email="sales@manualrejectcanonical.example",
            best_contact_path="sales@manualrejectcanonical.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            validation_status="verified",
        )
        assert manual_duplicate_id == manual_rejected_id
        manual_rejected = get_lead(guard.conn, manual_rejected_id)
        assert manual_rejected["status"] == LeadStatus.REJECTED.value
        assert manual_rejected["rejection_type"] == "manual_rejected"
        assert manual_rejected["manual_review_status"] == "needs_manual_review"
        assert "manual rejection preserved" in manual_rejected["merge_notes"].lower()

        do_not_export_id = make_phase5_lead(
            "Do Not Export Canonical",
            "donotexportcanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            export_status="do_not_export",
            rejection_type="do_not_export",
        )
        do_not_export_duplicate_id = make_phase5_lead(
            "Do Not Export Canonical",
            "donotexportcanonical.example",
            run_id=canonical_run_id,
            public_email="sales@donotexportcanonical.example",
            best_contact_path="sales@donotexportcanonical.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            validation_status="verified",
        )
        assert do_not_export_duplicate_id == do_not_export_id
        assert get_lead(guard.conn, do_not_export_id)["export_status"] == "do_not_export"
        assert get_lead(guard.conn, do_not_export_id)["status"] == LeadStatus.REJECTED.value

        archived_id = make_phase5_lead(
            "Archived Canonical",
            "archivedcanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            rejection_type="system_rejected",
            rejection_reason="archived",
        )
        update_lead_fields(guard.conn, archived_id, {"is_archived": True})
        archived_duplicate_id = make_phase5_lead(
            "Archived Canonical",
            "archivedcanonical.example",
            run_id=canonical_run_id,
            public_email="sales@archivedcanonical.example",
            best_contact_path="sales@archivedcanonical.example",
            best_contact_path_type="email",
            best_contact_path_quality="strong",
            validation_status="verified",
        )
        assert archived_duplicate_id == archived_id
        archived_lead = get_lead(guard.conn, archived_id)
        assert archived_lead["status"] == LeadStatus.REJECTED.value
        assert bool(archived_lead["is_archived"])
        assert "archived" in archived_lead["merge_notes"].lower()

        future_cooldown = "2999-01-01T00:00:00+00:00"
        complete_cooldown_id = make_phase5_lead(
            "Cooldown Reuse Towers",
            "completecooldowncanonical.example",
            run_id=canonical_run_id,
            public_phone="+971 4 555 9901",
            phone_source_url="https://completecooldowncanonical.example/contact",
        )
        update_lead_fields(
            guard.conn,
            complete_cooldown_id,
            {
                "validation_status": "verified",
                "validation_sources_count": 2,
                "official_website_confidence_score": 90,
                "real_estate_relevance_score": 90,
                "location_match": True,
                "not_duplicate": True,
                "lead_tier": "Tier 1: Contact immediately",
                "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
                "pitch_angle": "Improve speed-to-lead and appointment routing for project inquiries.",
                "effort_level_reached": 5,
                "processing_completion_status": "complete",
            },
        )
        mark_domain_visited(
            guard.conn,
            "https://completecooldowncanonical.example",
            run_id=canonical_run_id,
            lead_id=complete_cooldown_id,
            last_status=LeadStatus.NEEDS_REVIEW.value,
            cooldown_until=future_cooldown,
            cooldown_type="complete_lead_cooldown",
            cooldown_reason="Complete lead unchanged cooldown.",
        )
        skip_complete, complete_reason = should_skip_domain(
            guard.conn,
            "https://completecooldowncanonical.example",
            run_id=canonical_run_id,
        )
        assert skip_complete
        assert "complete" in complete_reason.lower()
        reused_complete = get_reusable_existing_lead_for_domain(
            guard.conn,
            "https://completecooldowncanonical.example",
        )
        assert reused_complete
        assert reused_complete["result_status"] == "existing_record_reused"
        assert reused_complete["status_label"] == "Existing record reused"
        assert reused_complete["canonical_lead_id"] == complete_cooldown_id
        assert reused_complete["best_contact_path"] == "sales@completecooldowncanonical.example"
        assert reused_complete["best_contact_path_quality"] == "strong"
        assert reused_complete["best_available_method"] == "email"
        assert reused_complete["best_available_value"] == "sales@completecooldowncanonical.example"
        assert reused_complete["reuse_reason"] == "Existing saved record reused. Reprocessing skipped to save budget."
        update_lead_fields(
            guard.conn,
            complete_cooldown_id,
            {
                "export_status": "exported",
                "updated_since_last_export": False,
                "last_exported_at": "2026-05-01T00:00:00+00:00",
                "export_count": 1,
            },
        )
        assert not get_leads_for_export(
            guard.conn,
            export_scope="selected_leads_only",
            selected_lead_ids=[complete_cooldown_id],
        )

        incomplete_cooldown_id = make_phase5_lead(
            "Incomplete Cooldown Canonical",
            "incompletecooldowncanonical.example",
            run_id=canonical_run_id,
            status=LeadStatus.REJECTED,
            validation_status="weak",
            public_email="",
            public_phone="",
            contact_form_url="",
            best_contact_path="",
            best_contact_path_type="none",
            best_contact_path_quality="none",
            contact_path="",
            contact_path_type="none",
            contact_path_quality="none",
            has_contact_path=False,
            rejection_type="system_rejected",
            rejection_reason="no contact path",
            export_quality_status="rejected",
        )
        mark_domain_visited(
            guard.conn,
            "https://incompletecooldowncanonical.example",
            run_id=canonical_run_id,
            lead_id=incomplete_cooldown_id,
            last_status=LeadStatus.REJECTED.value,
            is_rejected_source=True,
            rejection_reason="no contact path",
            cooldown_until=future_cooldown,
            cooldown_type="incomplete_data_retry_cooldown",
        )
        skip_incomplete, incomplete_reason = should_skip_domain(
            guard.conn,
            "https://incompletecooldowncanonical.example",
            run_id=canonical_run_id,
        )
        assert not skip_incomplete
        assert "recheck" in incomplete_reason.lower()

        mark_domain_visited(
            guard.conn,
            "https://skiponlycooldown.example",
            run_id=canonical_run_id,
            last_status=LeadStatus.REJECTED.value,
            is_rejected_source=True,
            rejection_reason="cooldown/no usable canonical lead found",
            cooldown_until=future_cooldown,
            cooldown_type="weak_rejected_source_cooldown",
        )
        skip_only, skip_only_reason = should_skip_domain(
            guard.conn,
            "https://skiponlycooldown.example",
            run_id=canonical_run_id,
        )
        assert skip_only
        assert get_reusable_existing_lead_for_domain(guard.conn, "https://skiponlycooldown.example") is None
        assert "cooldown" in skip_only_reason.lower()

        mark_domain_visited(
            guard.conn,
            "https://manualrejectcanonical.example",
            run_id=canonical_run_id,
            lead_id=manual_rejected_id,
            last_status=LeadStatus.REJECTED.value,
            is_rejected_source=True,
            rejection_reason="manual rejected",
            cooldown_until=future_cooldown,
            cooldown_type="manual_block_cooldown",
        )
        skip_manual_block, manual_block_reason = should_skip_domain(
            guard.conn,
            "https://manualrejectcanonical.example",
            run_id=canonical_run_id,
        )
        assert skip_manual_block
        assert "manual" in manual_block_reason.lower()

        duplicate_child_id = make_phase5_lead(
            "Duplicate Child Canonical",
            "duplicatechildcanonical.example",
            run_id=canonical_run_id,
            is_duplicate_of=system_rejected_id,
        )
        canonical_scope_records = get_leads_for_export(
            guard.conn,
            export_scope="current_run_only",
            selected_run_id=canonical_run_id,
        )
        canonical_scope_ids = {int(record["lead"]["id"]) for record in canonical_scope_records}
        assert system_rejected_id in canonical_scope_ids
        assert duplicate_child_id not in canonical_scope_ids
        assert manual_rejected_id not in canonical_scope_ids
        assert do_not_export_id not in canonical_scope_ids

        canonical_exporter = ExportAgent(guard)
        canonical_exporter.service = ExportService(tmp_path)
        selected_reused_records = get_leads_for_export(
            guard.conn,
            export_scope="selected_leads_only",
            selected_lead_ids=[complete_cooldown_id],
            allow_reexport=True,
        )
        assert [int(record["lead"]["id"]) for record in selected_reused_records] == [complete_cooldown_id]
        ok_reused_export, reused_export_reason = canonical_exporter._passes_final_export_quality_check(selected_reused_records[0])
        assert ok_reused_export, reused_export_reason
        reused_simple_csv = canonical_exporter.export_simple_sales(
            "csv",
            export_scope="selected_leads_only",
            selected_run_id=canonical_run_id,
            selected_lead_ids=[complete_cooldown_id],
            allow_reexport=True,
            filename="cooldown_reused_selected_simple",
        )
        reused_simple_text = reused_simple_csv.read_text(encoding="utf-8-sig")
        assert "Cooldown Reuse Towers" in reused_simple_text
        assert "skiponlycooldown.example" not in reused_simple_text
        reused_internal_csv = canonical_exporter.export_internal_research(
            export_scope="selected_leads_only",
            selected_run_id=canonical_run_id,
            selected_lead_ids=[complete_cooldown_id],
            allow_reexport=True,
            filename="cooldown_reused_internal",
        )
        reused_internal_text = reused_internal_csv.read_text(encoding="utf-8-sig")
        assert "Canonical Lead ID" in reused_internal_text
        assert str(complete_cooldown_id) in reused_internal_text
        assert "existing_record_reused" in reused_internal_text
        assert "Existing saved record reused. Reprocessing skipped to save budget." in reused_internal_text
        assert "Domain Cooldown Reason" in reused_internal_text
        assert "Complete lead unchanged cooldown." in reused_internal_text
        canonical_csv = canonical_exporter.export_simple_sales(
            "csv",
            export_scope="current_run_only",
            selected_run_id=canonical_run_id,
            filename="canonical_merge_sample",
        )
        canonical_text = canonical_csv.read_text(encoding="utf-8-sig")
        assert "Emaar Style Canonical" in canonical_text
        assert "skiponlycooldown.example" not in canonical_text
        assert "Manual Reject Canonical" not in canonical_text
        assert "Do Not Export Canonical" not in canonical_text
        with canonical_csv.open("r", encoding="utf-8-sig", newline="") as handle:
            canonical_export_rows = list(csv.DictReader(handle))
        assert sum(1 for row in canonical_export_rows if row["Company Name"] == "Emaar Style Canonical") == 1

        visibility_old_run_id = create_research_run(
            guard.conn,
            run_name="visibility old run",
            country="United Arab Emirates",
            city="Abu Dhabi",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=3,
            status="completed",
        )
        visibility_current_run_id = create_research_run(
            guard.conn,
            run_name="visibility current run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=3,
            status="completed",
        )
        visibility_old_id = make_phase5_lead(
            "Legacy Harbor Properties",
            "legacyharbor.example",
            run_id=visibility_old_run_id,
        )
        visibility_new_id = make_phase5_lead(
            "RunScope Falcon Developments",
            "runscopefalcon.example",
            run_id=visibility_current_run_id,
        )
        update_lead_fields(
            guard.conn,
            visibility_new_id,
            {
                "first_seen_run_id": visibility_current_run_id,
                "last_seen_run_id": visibility_current_run_id,
                "current_run_id": visibility_current_run_id,
                "export_status": "never_exported",
                "is_archived": False,
            },
        )
        visibility_reused_id = make_phase5_lead(
            "Reuse Anchor Realty",
            "reuseanchor.example",
            run_id=visibility_old_run_id,
        )
        update_lead_fields(
            guard.conn,
            visibility_reused_id,
            {
                "last_seen_run_id": visibility_current_run_id,
                "current_run_id": visibility_current_run_id,
                "last_researched_at": "2026-05-15T00:00:00+00:00",
            },
        )
        visibility_checkpoint_reused_id = make_phase5_lead(
            "Checkpoint Reused Realty",
            "checkpointreused.example",
            run_id=visibility_old_run_id,
        )
        mark_run_item_state(
            guard.conn,
            visibility_current_run_id,
            "checkpointreused.example",
            normalized_domain="checkpointreused.example",
            status="existing_record_reused",
            lead_id=visibility_checkpoint_reused_id,
            notes="Existing saved record reused. Reprocessing skipped to save budget.",
        )
        visibility_rejected_id = make_phase5_lead(
            "Rejected Zenith Holdings",
            "rejectedzenith.example",
            run_id=visibility_current_run_id,
            status=LeadStatus.REJECTED,
            rejection_type="manual_rejected",
            rejection_reason="User rejected this record.",
        )
        visibility_duplicate_id = make_phase5_lead(
            "Duplicate Meridian Assets",
            "duplicatemeridian.example",
            run_id=visibility_current_run_id,
            is_duplicate_of=visibility_new_id,
            not_duplicate=False,
        )
        visibility_archived_id = make_phase5_lead(
            "Archived Crescent Assets",
            "archivedcrescent.example",
            run_id=visibility_current_run_id,
        )
        update_lead_fields(guard.conn, visibility_archived_id, {"is_archived": True, "export_status": "archived"})
        visibility_dne_id = make_phase5_lead(
            "NoExport Palm Ventures",
            "noexportpalm.example",
            run_id=visibility_current_run_id,
        )
        update_lead_fields(guard.conn, visibility_dne_id, {"export_status": "do_not_export"})
        latest_visibility_run = resolve_run_selection(guard.conn, "Latest Run")
        assert latest_visibility_run == visibility_current_run_id
        all_visibility_records = get_full_lead_records(guard.conn)
        current_visibility_records = filter_records_by_run(all_visibility_records, visibility_current_run_id)
        current_visibility_ids = {int(record["lead"]["id"]) for record in current_visibility_records}
        visible_run_records = records_for_run(guard.conn, visibility_current_run_id)
        visible_run_ids = {int(record["lead"]["id"]) for record in visible_run_records}
        assert visibility_new_id in current_visibility_ids
        assert visibility_reused_id in current_visibility_ids
        assert visibility_checkpoint_reused_id not in current_visibility_ids
        assert visibility_checkpoint_reused_id in visible_run_ids
        assert visibility_old_id not in current_visibility_ids
        visibility_new_lead = get_lead(guard.conn, visibility_new_id)
        assert freshness_label(visibility_new_lead, visibility_current_run_id) == "New in this run", visibility_new_lead
        assert freshness_label(get_lead(guard.conn, visibility_reused_id), visibility_current_run_id) == "Existing record reused"
        assert freshness_label(get_lead(guard.conn, visibility_duplicate_id), visibility_current_run_id) == "Duplicate merged"
        assert freshness_label(get_lead(guard.conn, visibility_rejected_id), visibility_current_run_id) == "Not exportable"
        visibility_summary = build_current_run_summary(guard.conn, visibility_current_run_id)
        assert visibility_summary["run_id"] == visibility_current_run_id
        assert visibility_summary["new_records_saved"] >= 1
        assert visibility_summary["existing_records_reused"] >= 1
        assert "linked to this Run ID" in visibility_summary["note"]
        visibility_confirmation = build_run_saved_confirmation(visibility_summary)
        assert visibility_confirmation["title"] == "Run Saved Successfully"
        assert visibility_confirmation["suggested_next_action"] == RUN_SAVED_NEXT_ACTION
        visibility_candidates = candidate_records_for_export_scope(
            guard.conn,
            "current_run_only",
            selected_run_id=visibility_current_run_id,
        )
        visibility_selected = get_leads_for_export(
            guard.conn,
            export_scope="current_run_only",
            selected_run_id=visibility_current_run_id,
        )
        visibility_preview = build_export_preview_summary(
            visibility_candidates,
            visibility_selected,
            selected_run_id=visibility_current_run_id,
        )
        assert visibility_preview["total_records_selected"] >= 2
        assert visibility_preview["new_records"] >= 1
        assert visibility_preview["existing_reused_records"] >= 1
        assert visibility_preview["rejected_records_skipped"] >= 1
        assert visibility_preview["duplicate_child_rows_skipped"] >= 1
        assert visibility_preview["archived_do_not_export_skipped"] >= 2
        assert EXPORT_SCOPE_LABELS["current_run_only"] == "Export this run only"
        assert EXPORT_SCOPE_LABELS["all_approved_reexport"] == "Re-export all approved records"
        assert "selected run" in EXPORT_SCOPE_EXPLANATIONS["current_run_only"]
        visibility_filename = build_run_export_filename(
            "sales_action_export",
            get_research_run(guard.conn, visibility_current_run_id),
            visibility_current_run_id,
            "2026-05-15",
        )
        assert visibility_filename == f"sales_action_export_run_{visibility_current_run_id}_UnitedArabEmirates_Dubai_2026-05-15"
        visibility_action_path = canonical_exporter.export_sales_action(
            "csv",
            export_scope="current_run_only",
            selected_run_id=visibility_current_run_id,
        )
        assert visibility_action_path.name.startswith(f"sales_action_export_run_{visibility_current_run_id}_UnitedArabEmirates_Dubai_")
        visibility_action_text = visibility_action_path.read_text(encoding="utf-8-sig")
        assert "RunScope Falcon Developments" in visibility_action_text
        assert "Reuse Anchor Realty" in visibility_action_text
        assert "Legacy Harbor Properties" not in visibility_action_text
        assert "Rejected Zenith Holdings" not in visibility_action_text
        assert "Duplicate Meridian Assets" not in visibility_action_text
        assert "Archived Crescent Assets" not in visibility_action_text
        assert "NoExport Palm Ventures" not in visibility_action_text

        memory_task_id = create_search_task(
            guard.conn,
            {
                "run_id": canonical_run_id,
                "country": "United Arab Emirates",
                "state_region": "Dubai",
                "city": "Dubai",
                "niche": "luxury real estate developer",
                "target_type": "developer",
                "query_template": "memory test query",
                "final_query": "memory test query Dubai developer",
                "status": "failed",
                "quality_score": -2,
                "verified_leads_found": 0,
                "duplicate_count": 1,
                "rejected_count": 1,
                "timeout_count": 1,
                "cooldown_until": "2999-01-01T00:00:00+00:00",
            },
        )
        mark_query_searched(
            guard.conn,
            "memory searched query Dubai developer",
            country="United Arab Emirates",
            state_region="Dubai",
            city="Dubai",
            target_type="developer",
            run_id=canonical_run_id,
            result_count=3,
            useful_leads_found=1,
            duplicate_count=1,
            rejected_count=1,
            timeout_count=0,
            cooldown_until="2999-01-01T00:00:00+00:00",
        )
        mark_domain_visited(
            guard.conn,
            "https://memorydomain.example",
            run_id=canonical_run_id,
            lead_id=system_rejected_id,
            last_status="system_rejected",
            is_rejected_source=True,
            rejection_reason="Memory test cooldown.",
            cooldown_until="2999-01-01T00:00:00+00:00",
            notes="Memory domain test.",
        )
        mark_run_item_state(
            guard.conn,
            canonical_run_id,
            "memorydomain.example",
            task_id=memory_task_id,
            normalized_domain="memorydomain.example",
            source_url="https://memorydomain.example",
            status="skipped_duplicate",
            lead_id=system_rejected_id,
            notes="Duplicate memory item skipped.",
        )
        memory_snapshot = get_memory_snapshot(guard.conn)
        assert any(row["domain"] == "memorydomain.example" for row in memory_snapshot["researched_domains"])
        assert any(row["export_id"] for row in memory_snapshot["export_history"])
        assert any(int(row["canonical_lead_id"]) == system_rejected_id for row in memory_snapshot["duplicate_merge_history"])
        assert any(row["item key/domain/company"] for row in memory_snapshot["skipped_records"])
        filtered_memory = get_memory_snapshot(
            guard.conn,
            {"run_id": canonical_run_id, "country": "United Arab Emirates", "city": "Dubai", "cooldown": "on_cooldown"},
        )
        assert filtered_memory["researched_domains"]
        assert all(str(canonical_run_id) in {str(row["first_seen_run_id"]), str(row["last_seen_run_id"])} for row in filtered_memory["researched_domains"])
        assert filtered_memory["search_task_history"]
        clear_memory_cooldown(guard.conn, "domain", "memorydomain.example")
        assert get_domain_memory(guard.conn, "memorydomain.example")["cooldown_until"] is None
        clear_memory_cooldown(guard.conn, "task", memory_task_id)
        cooled_task = [task for task in list_search_tasks(guard.conn, run_id=canonical_run_id) if int(task["task_id"]) == int(memory_task_id)][0]
        assert cooled_task["cooldown_until"] is None
        set_lead_archive_status(guard.conn, system_rejected_id, True)
        assert bool(get_lead(guard.conn, system_rejected_id)["is_archived"])
        set_lead_archive_status(guard.conn, system_rejected_id, False)
        assert not bool(get_lead(guard.conn, system_rejected_id)["is_archived"])
        set_lead_do_not_export_status(guard.conn, system_rejected_id, True)
        assert get_lead(guard.conn, system_rejected_id)["export_status"] == "do_not_export"
        set_lead_do_not_export_status(guard.conn, system_rejected_id, False)
        assert get_lead(guard.conn, system_rejected_id)["export_status"] == "never_exported"
        ui_text = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")
        assert "Memory" in ui_text
        assert "Existing record reused" in ui_text
        assert "Force Recheck Domain" in ui_text
        assert _status_for_usable_count(0) == "FAIL"
        assert _status_for_usable_count(1) == "PASS"
        assert _status_for_usable_count(5) == "STRONG PASS"

        phase6_run_id = create_research_run(
            guard.conn,
            run_name="phase6 dashboard run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=100,
            max_search_queries=300,
            max_pages_total=2000,
            max_runtime_minutes=180,
            max_tasks_per_run=300,
            max_items_per_run=2000,
            status="created",
        )
        phase6_plan = CountryResearchPlanner().create_queue(
            guard.conn,
            country="United Arab Emirates",
            city="Dubai",
            target_verified_leads=100,
            niche="luxury real estate developer",
            high_ticket_mode=True,
            research_depth="deep",
            run_id=phase6_run_id,
        )
        assert phase6_plan["tasks_created"] > 0
        phase6_tasks = list_search_tasks(guard.conn, run_id=phase6_run_id, limit=500)
        assert phase6_tasks
        phase6_progress = get_run_progress(guard.conn, phase6_run_id)
        assert phase6_progress["run_status"] == "created"
        assert "tasks_completed" in phase6_progress
        pause_run(guard.conn, phase6_run_id, notes="Dashboard test pause")
        assert get_research_run(guard.conn, phase6_run_id)["status"] == "paused"
        resume_run(guard.conn, phase6_run_id)
        assert get_research_run(guard.conn, phase6_run_id)["status"] == "running"
        stop_run(guard.conn, phase6_run_id, notes="Dashboard test stop")
        assert get_research_run(guard.conn, phase6_run_id)["status"] == "stopped_by_user"

        review_action_id = make_phase5_lead(
            "Dashboard Review Estates",
            "dashboardreview.example",
            run_id=phase5_current_run_id,
        )
        update_lead_fields(guard.conn, review_action_id, {"export_status": "do_not_export"})
        assert get_lead(guard.conn, review_action_id)["export_status"] == "do_not_export"
        update_lead_fields(guard.conn, review_action_id, {"is_archived": True, "export_status": "archived"})
        archived_review_lead = get_lead(guard.conn, review_action_id)
        assert archived_review_lead["export_status"] == "archived"
        assert bool(archived_review_lead["is_archived"])

        scheduler = ResearchScheduler(
            guard,
            runner_factory=lambda scheduler_guard, limits: MockSchedulerRunner(scheduler_guard, limits),
        )
        scheduler_state = scheduler.save_settings(
            scheduler_enabled=True,
            target_record_count=500,
            max_runtime_minutes_per_session=180,
            max_tasks_per_session=300,
            max_records_processed_per_session=2000,
            max_consecutive_failures=10,
            auto_pause_when_target_reached=True,
            auto_resume_next_session=False,
            skip_unchanged_records=True,
            skip_previously_exported_records=True,
        )
        assert scheduler_state["status"] == "ready"
        assert int(scheduler_state["target_record_count"]) == 500
        assert bool(scheduler_state["skip_unchanged_records"])
        assert bool(scheduler_state["skip_previously_exported_records"])

        scheduler_run_id = create_research_run(
            guard.conn,
            run_name="phase7 scheduler run",
            country="United Arab Emirates",
            city="Dubai",
            niche="luxury real estate developer",
            target_type="developer",
            high_ticket_mode=True,
            research_depth="deep",
            target_verified_leads=500,
            max_search_queries=300,
            max_pages_total=2000,
            max_runtime_minutes=180,
            status="created",
        )
        CountryResearchPlanner().create_queue(
            guard.conn,
            country="United Arab Emirates",
            city="Dubai",
            target_verified_leads=3,
            niche="luxury real estate developer",
            high_ticket_mode=True,
            research_depth="fast",
            run_id=scheduler_run_id,
        )
        first_pending_task = get_next_search_task(guard.conn, scheduler_run_id)
        assert first_pending_task is not None
        first_task_id = int(first_pending_task["task_id"])
        scheduler_result = scheduler.start_session(selected_run_id=scheduler_run_id, confirmed=True)
        assert scheduler_result["status"] == "ready"
        assert scheduler_result["run_id"] == scheduler_run_id
        assert list_search_tasks(guard.conn, run_id=scheduler_run_id)[0]["status"] == "completed"
        checkpoint = get_run_checkpoint(guard.conn, scheduler_run_id)
        assert checkpoint and checkpoint["items_processed"] >= 1
        next_task = get_next_search_task(guard.conn, scheduler_run_id)
        assert next_task is None or int(next_task["task_id"]) != first_task_id

        exported_scheduler_lead_id = make_phase5_lead(
            "Scheduler Exported Estates",
            "schedulerexport.example",
            run_id=scheduler_run_id,
            export_status="exported",
            updated_since_last_export=False,
            last_exported_at="2026-05-01T00:00:00+00:00",
            export_count=1,
        )
        mark_run_item_state(
            guard.conn,
            scheduler_run_id,
            "schedulerexport.example",
            task_id=first_task_id,
            normalized_domain="schedulerexport.example",
            source_url="https://schedulerexport.example",
            status="skipped_duplicate",
            lead_id=exported_scheduler_lead_id,
            notes="Unchanged previously exported record skipped.",
        )
        scheduler_progress = scheduler.progress()
        assert scheduler_progress["last_run_id"] == scheduler_run_id
        assert scheduler_progress["processed_records_count"] >= 1
        assert scheduler_progress["skipped_duplicates_count"] >= 1
        assert scheduler_progress["skipped_unchanged_count"] >= 1
        assert scheduler_progress["target_remaining"] > 0

        paused_scheduler_state = scheduler.pause_session()
        assert paused_scheduler_state["status"] == "paused"
        assert get_research_run(guard.conn, scheduler_run_id)["status"] == "paused"
        resumed_scheduler_result = scheduler.resume_session(confirmed=True)
        assert resumed_scheduler_result["status"] in {"ready", "target_reached"}
        assert get_scheduler_progress(guard.conn)["status"] in {"ready", "target_reached"}
        stopped_scheduler_state = scheduler.stop_session()
        assert stopped_scheduler_state["status"] == "stopped_by_user"

        scheduler.save_settings(
            scheduler_enabled=True,
            target_record_count=1,
            auto_pause_when_target_reached=True,
        )
        target_result = scheduler.start_session(selected_run_id=scheduler_run_id, confirmed=True)
        assert target_result["status"] == "target_reached"
        assert get_scheduler_state(guard.conn)["status"] == "target_reached"

        live_acceptance_report = run_live_acceptance_test(
            AcceptanceConfig(
                target_verified_records=2,
                max_research_tasks=3,
                max_items_to_review=10,
                max_runtime_minutes=1,
                delay_between_searches_seconds=0,
                delay_between_website_visits_seconds=0,
                delay_between_tasks_seconds=0,
                delay_between_items_seconds=0,
            ),
            guard=guard,
            runner_factory=lambda acceptance_guard, limits: MockLiveAcceptanceRunner(acceptance_guard, limits),
            export_dir=tmp_path / "live_acceptance_exports",
        )
        assert live_acceptance_report["status"] == "PASS", live_acceptance_report["failing_reasons"]
        assert live_acceptance_report["records_exported"] == 1
        assert live_acceptance_report["discovery_active_source"]
        assert live_acceptance_report["discovery_estimated_quality"] in {"low", "medium", "high", "depends_on_input"}
        assert live_acceptance_report["discovery_warning"]
        assert live_acceptance_report["duplicate_child_rows_exported"] == "no"
        assert live_acceptance_report["rejected_records_exported"] == "no"
        assert live_acceptance_report["already_exported_records_skipped"] >= 1
        assert live_acceptance_report["old_run_records_skipped"] >= 1
        assert Path(live_acceptance_report["simple_sales_csv_path"]).exists()
        assert Path(live_acceptance_report["simple_sales_docx_path"]).exists()
        assert Path(live_acceptance_report["internal_research_csv_path"]).exists()
        assert Path(live_acceptance_report["yield_report_csv_path"]).exists()
        assert Path(live_acceptance_report["yield_report_md_path"]).exists()

        live_yield = generate_lead_yield_report(guard.conn, int(live_acceptance_report["run_id"]))
        assert live_yield["total_tasks_created"] == 3
        assert live_yield["tasks_completed"] == 1
        assert live_yield["total_items_reviewed"] == 4
        assert live_yield["export_ready_records"] == 1
        assert live_yield["records_exported"] == 1
        assert live_yield["average_export_ready_records_per_task"] == 1
        assert "This market has already been heavily researched" in " ".join(live_yield["quality_interpretation"])
        yield_paths = export_lead_yield_report(live_yield, export_dir=tmp_path / "yield_exports")
        assert Path(yield_paths["csv"]).exists()
        assert Path(yield_paths["md"]).exists()

        low_candidate_run_id = create_research_run(
            guard.conn,
            run_name="yield low candidates",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            target_verified_leads=10,
            status="completed",
        )
        create_search_task(
            guard.conn,
            {
                "run_id": low_candidate_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "low candidate query",
                "final_query": "low candidate query",
                "status": "completed",
            },
        )
        low_candidate_report = generate_lead_yield_report(guard.conn, low_candidate_run_id)
        assert "Discovery source may be weak for this market." in low_candidate_report["quality_interpretation"]

        failed_task_run_id = create_research_run(
            guard.conn,
            run_name="yield failed tasks",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            target_verified_leads=10,
            status="completed",
        )
        for idx in range(4):
            failed_task_id = create_search_task(
                guard.conn,
                {
                    "run_id": failed_task_run_id,
                    "country": "United Arab Emirates",
                    "city": "Dubai",
                    "niche": "real estate",
                    "target_type": "developer",
                    "query_template": f"failed query {idx}",
                    "final_query": f"failed query {idx}",
                    "status": "pending",
                },
            )
            assert failed_task_id is not None
            update_search_task(
                guard.conn,
                failed_task_id,
                status="failed",
                timeout_count=1,
                last_error="Task failed and was skipped.",
            )
        failed_task_report = generate_lead_yield_report(guard.conn, failed_task_run_id)
        assert "Run reliability needs review before scaling." in failed_task_report["quality_interpretation"]

        target_reached_run_id = create_research_run(
            guard.conn,
            run_name="yield target reached",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            target_verified_leads=1,
            status="completed",
        )
        target_task_id = create_search_task(
            guard.conn,
            {
                "run_id": target_reached_run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer",
                "query_template": "target reached query",
                "final_query": "target reached query",
                "status": "pending",
            },
        )
        assert target_task_id is not None
        update_search_task(
            guard.conn,
            target_task_id,
            status="completed",
            leads_found=1,
            verified_leads_found=1,
        )
        MockLiveAcceptanceRunner(guard, RunnerLimits())._make_export_ready_lead(
            "Yield Target Estates",
            "yieldtarget.example",
            target_reached_run_id,
            status=LeadStatus.NEEDS_REVIEW,
        )
        target_reached_report = generate_lead_yield_report(guard.conn, target_reached_run_id)
        assert "Target reached." in target_reached_report["quality_interpretation"]

        lead_count_before_system_check = len(get_full_lead_records(guard.conn))
        system_check = run_system_check(guard.conn)
        assert system_check["status"] in {"Ready", "Needs attention", "Failed"}
        assert any(item["label"] == "Database" for item in system_check["checks"])
        assert any(item["label"] == "Brave Search" for item in system_check["checks"])
        assert len(get_full_lead_records(guard.conn)) == lead_count_before_system_check

        review_flow_run_id = create_research_run(
            guard.conn,
            run_name="review flow refresh",
            country="United Arab Emirates",
            city="Dubai",
            niche="real estate",
            target_type="developer",
            status="completed",
        )
        review_flow_lead_id = MockLiveAcceptanceRunner(guard, RunnerLimits())._make_export_ready_lead(
            "Review Flow Estates",
            "reviewflow.example",
            review_flow_run_id,
            status=LeadStatus.NEEDS_REVIEW,
            manual_review_status="needs_review",
        )
        review_flow_records = filter_records_by_run(get_full_lead_records(guard.conn), review_flow_run_id)
        needs_review_ids = {
            int(record["lead"]["id"])
            for record in review_flow_records
            if record["lead"].get("status") == LeadStatus.NEEDS_REVIEW.value
            and record["lead"].get("manual_review_status") not in {"approved", "rejected", "save_for_later"}
            and not record["lead"].get("is_duplicate_of")
            and not record["lead"].get("is_archived")
            and record["lead"].get("export_status") != "do_not_export"
        }
        assert review_flow_lead_id in needs_review_ids
        HumanReviewAgent(guard).approve(review_flow_lead_id, "Approved during review flow test.")
        refreshed_review_flow_records = filter_records_by_run(get_full_lead_records(guard.conn), review_flow_run_id)
        refreshed_needs_review_ids = {
            int(record["lead"]["id"])
            for record in refreshed_review_flow_records
            if record["lead"].get("status") == LeadStatus.NEEDS_REVIEW.value
            and record["lead"].get("manual_review_status") not in {"approved", "rejected", "save_for_later"}
            and not record["lead"].get("is_duplicate_of")
            and not record["lead"].get("is_archived")
            and record["lead"].get("export_status") != "do_not_export"
        }
        approved_ids = {
            int(record["lead"]["id"])
            for record in refreshed_review_flow_records
            if record["lead"].get("status") == LeadStatus.APPROVED.value
        }
        assert review_flow_lead_id not in refreshed_needs_review_ids
        assert review_flow_lead_id in approved_ids

        py_compile.compile("app/ui/streamlit_app.py", doraise=True)
        assert_playwright_chromium_works()
        guard.conn.close()

    print("test_system.py passed: live acceptance mock, scheduler, run lifecycle, dashboard controls, memory, global lead hunter, contact discovery, dedupe, scoring, exports, DB, and UI compile checks are OK.")


def assert_playwright_chromium_works() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto("https://example.com", wait_until="domcontentloaded", timeout=15000)
            assert page.title()
        except Exception:
            page.close()
            page = browser.new_page()
            page.set_content("<title>playwright-ok</title><h1>Chromium OK</h1>")
            assert page.title() == "playwright-ok"
        finally:
            browser.close()


if __name__ == "__main__":
    run()
