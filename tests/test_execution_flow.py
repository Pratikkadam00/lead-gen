from __future__ import annotations

import time

from app.core.database import (
    create_search_tasks,
    get_lead,
    get_query_memory,
    get_run_item_state,
    get_run_progress,
    get_reusable_existing_lead_for_domain,
    list_evidence_records,
    list_search_tasks,
    mark_domain_visited,
    mark_run_item_state,
    save_run_checkpoint,
    should_skip_domain,
    should_skip_run_item,
    update_research_run_progress,
    update_lead_fields,
)
from app.models.audit import WebsiteAuditResult
from app.models.global_research import CandidateURL, ContactDiscoveryResult, OfficialWebsiteVerification, QualityDecision, ResearchTarget, ValidationResult
from app.models.lead import LeadStatus
from app.core.security_guard import SecurityGuard
from app.services.autonomous_research_runner import AutonomousResearchRunner, RunnerLimits
from tests.backend_test_utils import insert_lead, make_run


def test_execution_saves_partial_progress_after_task_and_item(temp_db):
    run_id = make_run(temp_db)
    mark_run_item_state(temp_db, run_id, "domain:partial.example", normalized_domain="partial.example", status="partial", notes="Item was saved as partial.")
    save_run_checkpoint(temp_db, run_id, last_completed_item_key="domain:partial.example", items_processed=1, items_failed=0)

    progress = get_run_progress(temp_db, run_id)
    assert progress["items_processed"] == 1
    assert progress["last_checkpoint_time"]


def test_completed_items_are_not_processed_again_in_same_run(temp_db):
    run_id = make_run(temp_db)
    mark_run_item_state(temp_db, run_id, "domain:done.example", normalized_domain="done.example", status="completed")

    skip, reason = should_skip_run_item(temp_db, run_id, "domain:done.example")
    assert skip is True
    assert "terminal" in reason.lower()


def test_existing_saved_record_can_be_reused_instead_of_reprocessed(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="reuseflow.example")
    mark_domain_visited(
        temp_db,
        "https://reuseflow.example",
        run_id=run_id,
        lead_id=lead_id,
        last_status=LeadStatus.NEEDS_REVIEW.value,
        cooldown_type="complete_lead_cooldown",
        cooldown_reason="Complete lead unchanged cooldown.",
    )

    skip, reason = should_skip_domain(temp_db, "https://reuseflow.example", run_id=run_id)
    reusable = get_reusable_existing_lead_for_domain(temp_db, "https://reuseflow.example")

    assert skip is True
    assert "complete" in reason.lower()
    assert reusable["result_status"] == "existing_record_reused"
    assert reusable["best_available_value"]


def test_repeated_errors_are_checkpointed_for_safe_pause_or_stop(temp_db):
    run_id = make_run(temp_db)
    update_research_run_progress(temp_db, run_id, consecutive_errors=10, last_error_summary="Task failed and was skipped.")
    checkpoint = save_run_checkpoint(temp_db, run_id, consecutive_errors=10, last_error_summary="Task failed and was skipped.")

    assert checkpoint["consecutive_errors"] == 10
    assert "skipped" in checkpoint["last_error_summary"].lower()


def test_runner_caps_brave_to_one_request_per_task(temp_db):
    run_id = make_run(temp_db)

    class FakeSearchConnector:
        def __init__(self):
            self.calls = []

        def search(self, query, **kwargs):
            self.calls.append({"query": query, **kwargs})
            return []

    fake_connector = FakeSearchConnector()
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))
    runner.search_connector = fake_connector

    runner._search_with_retries(
        {"final_query": "Dubai developer contact", "run_id": run_id, "task_id": 101, "country": "United Arab Emirates", "research_depth": "deep"},
        {"use_brave_search": True},
        RunnerLimits(delay_between_searches_seconds=0, max_retries_per_task=0),
    )

    assert fake_connector.calls[0]["task_limit_override"] == 1


def test_runner_records_final_query_outcome_after_processing(temp_db):
    run_id = make_run(temp_db)
    create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai developer contact",
                "final_query": "Dubai developer contact",
            }
        ],
    )
    task = list_search_tasks(temp_db, run_id=run_id)[0]
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))
    runner._search_with_retries = lambda *_args, **_kwargs: [
        {"title": "Yield Developer", "url": "https://yieldflow.example", "snippet": "real estate developer contact"}
    ]
    runner._portal_seed_results_once = lambda *_args, **_kwargs: []
    runner._candidate_from_result = lambda _result, _task: CandidateURL(
        title="Yield Developer",
        url="https://yieldflow.example",
        provider="test",
        normalized_url="https://yieldflow.example",
    )
    runner._level1_candidate_check = lambda _candidate: (True, "ok")
    runner._process_candidate = lambda *_args, **_kwargs: {
        "pages_visited": 1,
        "items_processed": 1,
        "items_skipped": 0,
        "items_failed": 0,
        "new_records_created": 1,
        "existing_records_updated": 0,
        "duplicate_records_skipped": 0,
        "leads_found": 1,
        "verified_leads_found": 1,
        "strong_leads_found": 1,
        "duplicate_count": 2,
        "rejected_count": 0,
        "timeout_count": 0,
        "item_status": "completed",
        "lead_id": None,
    }

    runner._process_task(
        task,
        {"run_id": run_id, "use_brave_search": True, "use_portal_directories": False},
        RunnerLimits(delay_between_searches_seconds=0, delay_between_items_seconds=0, max_retries_per_task=0),
        confirmed=True,
    )
    memory = get_query_memory(temp_db, "Dubai developer contact", run_id=run_id)

    assert memory["result_count"] == 1
    assert memory["useful_leads_found"] == 1
    assert memory["duplicate_count"] == 2
    assert memory["quality_score"] > 0


def test_runner_expands_after_useful_but_insufficient_task(temp_db):
    run_id = make_run(temp_db)
    create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai developer contact",
                "final_query": "Dubai developer contact",
                "priority": 80,
            }
        ],
    )
    task = list_search_tasks(temp_db, run_id=run_id)[0]
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))

    created_count = runner._maybe_expand_after_task(
        task,
        {"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai", "use_brave_search": True},
        RunnerLimits(target_verified_leads=10, max_search_queries=5, max_tasks_per_run=5),
        {"verified_leads_found": 1, "leads_found": 1, "strong_leads_found": 1, "new_records_created": 1, "duplicate_count": 2},
        {"strong_leads_found": 1, "queries_used": 1, "tasks_completed": 1, "tasks_failed": 0},
    )
    tasks = list_search_tasks(temp_db, run_id=run_id)
    expansion_queries = [task["final_query"].lower() for task in tasks if task["query_template"] == "smart_expansion"]

    assert created_count > 0
    assert any("register interest" in query or "request callback" in query for query in expansion_queries)
    assert any("our projects" in query or "sales gallery" in query or "register your interest" in query for query in expansion_queries)
    assert all("emaar" not in query and "damac" not in query and "nakheel" not in query for query in expansion_queries)


def test_runner_target_stop_uses_sales_action_rows_not_internal_strong_count(temp_db):
    run_id = make_run(temp_db)
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))
    progress = {
        "strong_leads_found": 1,
        "tasks_completed": 0,
        "tasks_failed": 0,
        "items_processed": 0,
        "items_skipped": 0,
        "queries_used": 0,
        "pages_visited": 0,
    }

    stop_reason = runner._stop_reason(
        {"run_id": run_id},
        progress,
        time.monotonic(),
        RunnerLimits(target_verified_leads=1, max_tasks_per_run=10, max_items_per_run=10, max_search_queries=10, max_pages_total=100),
    )

    assert stop_reason == ""

    insert_lead(temp_db, run_id=run_id, domain="phase6actiontarget.example")
    stop_reason = runner._stop_reason(
        {"run_id": run_id},
        progress,
        time.monotonic(),
        RunnerLimits(target_verified_leads=1, max_tasks_per_run=10, max_items_per_run=10, max_search_queries=10, max_pages_total=100),
    )

    assert stop_reason == "Target Sales Action rows reached."


def test_runner_expands_when_internal_strong_lead_is_not_sales_action_ready(temp_db):
    run_id = make_run(temp_db)
    create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai developer contact",
                "final_query": "Dubai developer contact",
                "priority": 80,
            }
        ],
    )
    task = list_search_tasks(temp_db, run_id=run_id)[0]
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))

    created_count = runner._maybe_expand_after_task(
        task,
        {"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai", "use_brave_search": True},
        RunnerLimits(target_verified_leads=1, max_search_queries=5, max_tasks_per_run=5),
        {
            "verified_leads_found": 1,
            "leads_found": 1,
            "strong_leads_found": 1,
            "new_records_created": 0,
            "duplicate_count": 0,
            "rejected_count": 0,
        },
        {"strong_leads_found": 1, "queries_used": 1, "tasks_completed": 1, "tasks_failed": 0},
    )

    assert created_count > 0
    expansion_queries = [
        task["final_query"].lower()
        for task in list_search_tasks(temp_db, run_id=run_id)
        if task["query_template"] == "smart_expansion"
    ]
    assert any(
        "our projects" in query or "sales gallery" in query or "register your interest" in query
        for query in expansion_queries
    )


def test_runner_pivots_after_raw_results_are_low_yield(temp_db):
    run_id = make_run(temp_db)
    create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai off plan listings",
                "final_query": "Dubai off plan listings",
                "priority": 80,
            }
        ],
    )
    task = list_search_tasks(temp_db, run_id=run_id)[0]
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))

    created_count = runner._maybe_expand_after_task(
        task,
        {"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai", "use_brave_search": True},
        RunnerLimits(target_verified_leads=10, max_search_queries=8, max_tasks_per_run=8),
        {"raw_results_found": 10, "verified_leads_found": 0, "leads_found": 0, "strong_leads_found": 0, "new_records_created": 0, "duplicate_count": 0, "rejected_count": 7},
        {"strong_leads_found": 0, "queries_used": 1, "tasks_completed": 1, "tasks_failed": 0},
    )
    tasks = list_search_tasks(temp_db, run_id=run_id)
    expansion_queries = [task["final_query"].lower() for task in tasks if task["query_template"] == "smart_expansion"]

    assert created_count > 0
    assert any("-site:bayut.com" in query or "-site:propertyfinder.ae" in query for query in expansion_queries)
    assert any("register interest" in query or "request callback" in query for query in expansion_queries)


def test_runner_does_not_expand_after_weak_duplicate_only_task(temp_db):
    run_id = make_run(temp_db)
    create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai developer contact",
                "final_query": "Dubai developer contact",
            }
        ],
    )
    task = list_search_tasks(temp_db, run_id=run_id)[0]
    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))

    created_count = runner._maybe_expand_after_task(
        task,
        {"run_id": run_id, "country": "United Arab Emirates", "city": "Dubai", "use_brave_search": True},
        RunnerLimits(target_verified_leads=10, max_search_queries=5, max_tasks_per_run=5),
        {"verified_leads_found": 0, "leads_found": 0, "strong_leads_found": 0, "new_records_created": 0, "duplicate_count": 4},
        {"strong_leads_found": 0, "queries_used": 1, "tasks_completed": 1, "tasks_failed": 0},
    )

    assert created_count == 0
    assert len([task for task in list_search_tasks(temp_db, run_id=run_id) if task["query_template"] == "smart_expansion"]) == 0


def test_runner_does_not_start_new_search_after_runtime_limit(temp_db):
    run_id = make_run(temp_db)
    task_id = create_search_tasks(
        temp_db,
        [
            {
                "run_id": run_id,
                "country": "United Arab Emirates",
                "city": "Dubai",
                "niche": "real estate",
                "target_type": "developer / premium brokerage",
                "query_template": "Dubai developer contact",
                "final_query": "Dubai developer contact",
            }
        ],
    )[0]

    class FakeSearchConnector:
        def search(self, *_args, **_kwargs):
            raise AssertionError("Search should not start after the runtime limit is reached.")

    runner = AutonomousResearchRunner(SecurityGuard(conn=temp_db))
    runner.search_connector = FakeSearchConnector()

    stats = runner._process_task(
        list_search_tasks(temp_db, run_id=run_id)[0],
        {"run_id": run_id, "use_brave_search": True, "country": "United Arab Emirates", "city": "Dubai"},
        RunnerLimits(max_runtime_minutes=0.001, delay_between_searches_seconds=0),
        confirmed=True,
        run_started=time.monotonic() - 60,
    )
    task = [item for item in list_search_tasks(temp_db, run_id=run_id) if item["task_id"] == task_id][0]

    assert stats["timeout_count"] == 1
    assert stats["queries_used"] == 0
    assert task["status"] == "pending"
    assert "runtime" in task["last_error"].lower()


def test_runner_persists_email_verification_and_runs_decision_maker(temp_db):
    run_id = make_run(temp_db)

    class FakeVerifier:
        def verify(self, candidate, target, confirmed=True):
            return OfficialWebsiteVerification(
                url=candidate.url,
                official_website="https://runnerwire.example",
                company_name="Runner Wire Estates",
                clean_company_name="Runner Wire Estates",
                raw_company_title="Runner Wire Estates",
                business_entity_type="Premium brokerage",
                target_match_status="Exact fit",
                title="Runner Wire Estates",
                confidence_score=85,
                real_estate_relevance_score=75,
                location_match=True,
                has_valid_website=True,
                has_contact_signal=True,
                rejected=False,
                html="<html><body>premium brokerage public buyer inquiry</body></html>",
            )

    class FakeContactDiscovery:
        def discover(self, *_args, **_kwargs):
            return ContactDiscoveryResult(
                public_email="sales@runnerwire.example",
                email_status="sales_contact",
                email_contact_intent="sales_contact",
                email_source_url="https://runnerwire.example/contact",
                email_confidence_score=95,
                email_verification_status="deliverable",
                email_verification_checked_at="2026-05-16T00:00:00+00:00",
                email_verification_notes="Mailbox accepted the address during SMTP verification.",
                email_verification_mx_host="mx.runnerwire.example",
                best_contact_path="sales@runnerwire.example",
                best_contact_path_type="email",
                best_contact_path_quality="strong",
                best_contact_source_url="https://runnerwire.example/contact",
                contact_path="sales@runnerwire.example",
                contact_path_type="email",
                contact_path_quality="strong",
                pages_checked=["https://runnerwire.example/contact"],
                source_urls=["https://runnerwire.example/contact"],
            )

    class FakeValidator:
        def validate(self, *_args, **_kwargs):
            return ValidationResult(
                validation_status="verified",
                validation_sources_count=2,
                validation_sources=["https://runnerwire.example", "https://runnerwire.example/contact"],
                confidence_score=88,
                company_appears_active=True,
            )

    class FakeQuality:
        def decide(self, *_args, **_kwargs):
            return QualityDecision(passed=True, lead_status="needs_review", reasons=["Passed quality gate."])

    class FakeAudit:
        def audit(self, website, confirmed=True):
            return WebsiteAuditResult(
                website=website,
                load_status="loaded",
                has_contact_form=True,
                lead_capture_gap="No visible appointment booking after public buyer inquiry.",
                summary="Public inquiry journey has no visible appointment booking.",
            )

    class FakeDecisionMaker:
        def __init__(self):
            self.called_with = []

        def research_lead(self, lead_id, confirmed):
            self.called_with.append((lead_id, confirmed))
            update_lead_fields(
                temp_db,
                lead_id,
                {
                    "decision_maker_name": "Jane Founder",
                    "decision_maker_title": "Founder",
                    "decision_maker_source_url": "https://runnerwire.example/press",
                    "decision_maker_confidence": 90,
                    "decision_maker_confidence_score": 90,
                    "decision_maker_status": "found",
                    "primary_decision_maker_name": "Jane Founder",
                    "primary_decision_maker_title": "Founder",
                    "primary_decision_maker_source_url": "https://runnerwire.example/press",
                    "primary_decision_maker_confidence": "high",
                },
            )
            return {"status": "found", "name": "Jane Founder"}

    fake_decision_maker = FakeDecisionMaker()
    runner = AutonomousResearchRunner(
        SecurityGuard(conn=temp_db),
        verifier=FakeVerifier(),
        contact_discovery=FakeContactDiscovery(),
        validator=FakeValidator(),
        quality_filter=FakeQuality(),
        audit_service=FakeAudit(),
        decision_maker=fake_decision_maker,
        social_enrichment=object(),
        account_intelligence=object(),
    )
    stats = runner._process_candidate(
        CandidateURL(title="Runner Wire Estates", url="https://runnerwire.example", provider="test"),
        ResearchTarget(country="United Arab Emirates", city="Dubai", niche="real estate", target_type="developer / premium brokerage"),
        {"run_id": run_id, "task_id": 501},
        RunnerLimits(delay_between_website_visits_seconds=0, item_timeout_seconds=60),
        confirmed=True,
    )
    lead = get_lead(temp_db, int(stats["lead_id"]))
    evidence = list_evidence_records(temp_db, int(stats["lead_id"]))

    assert lead["email_verification_status"] == "deliverable"
    assert lead["email_verification_mx_host"] == "mx.runnerwire.example"
    assert any(row["field_name"] == "email_verification" for row in evidence)
    assert fake_decision_maker.called_with == [(int(stats["lead_id"]), True)]
    assert lead["primary_decision_maker_name"] == "Jane Founder"
