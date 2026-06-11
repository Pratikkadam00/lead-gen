from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.agents.contact_discovery_agent import ContactDiscoveryAgent
from app.agents.country_research_planner import CountryResearchPlanner
from app.agents.decision_maker_agent import DecisionMakerAgent
from app.agents.export_agent import ExportAgent
from app.agents.lead_quality_filter import LeadQualityFilter
from app.agents.official_website_verification_agent import OfficialWebsiteVerificationAgent
from app.agents.pitch_angle_agent import PitchAngleAgent
from app.agents.portal_seed_agent import PortalSeedAgent
from app.agents.qualification_agent import QualificationAgent
from app.agents.social_enrichment_agent import SocialEnrichmentAgent
from app.agents.validation_agent import MultiSourceValidationAgent
from app.connectors.smart_web_search_connector import SmartWebSearchConnector
from app.core.database import (
    assign_lead_to_run,
    calculate_search_task_quality_score,
    complete_research_run,
    create_search_tasks,
    get_connection,
    get_run_checkpoint,
    get_run_item_state,
    get_run_progress,
    get_next_search_task,
    get_research_run,
    get_leads_for_export,
    get_reusable_existing_lead_for_domain,
    init_db,
    insert_or_update_lead,
    list_search_tasks,
    mark_run_item_state,
    mark_domain_visited,
    mark_query_searched,
    save_run_checkpoint,
    save_audit,
    should_skip_domain,
    should_skip_run_item,
    should_skip_query,
    should_run_low_effort_freshness_check,
    update_lead_fields,
    update_lead_status,
    update_research_run_progress,
    update_search_task,
)
from app.core.dedupe import normalize_domain
from app.core.logger import log_activity, utc_now
from app.core.security_guard import SecurityGuard
from app.models.audit import WebsiteAuditResult
from app.models.global_research import (
    CandidateURL,
    ContactDiscoveryResult,
    OfficialWebsiteVerification,
    QualityDecision,
    ResearchTarget,
    ValidationResult,
)
from app.models.lead import LeadCreate, LeadStatus
from app.services.brave_search_service import BraveLimitReached, BraveRateLimited, brave_cooldown_timestamp
from app.services.email_verification_service import record_contact_email_verification
from app.services.export_service import build_sales_action_rows, sales_action_block_reason
from app.services.lead_validation_service import build_contact_review_note
from app.services.website_audit_service import WebsiteAuditService


@dataclass
class RunnerLimits:
    target_verified_leads: int = 100
    max_search_queries: int = 300
    max_pages_total: int = 2000
    max_runtime_minutes: float = 180
    max_tasks_per_run: int = 300
    max_items_per_run: int = 2000
    max_consecutive_errors: int = 10
    max_retries_per_task: int = 2
    delay_between_searches_seconds: float = 5
    delay_between_website_visits_seconds: float = 2
    delay_between_tasks_seconds: float = 5
    delay_between_items_seconds: float = 2
    max_searches_per_hour: int = 120
    max_domains_per_hour: int = 600
    max_pages_per_domain: int = 20
    search_budget: Optional[int] = None
    search_timeout_seconds: float = 30
    page_load_timeout_seconds: float = 30
    selector_timeout_seconds: float = 8
    total_domain_timeout_seconds: float = 120
    total_task_timeout_seconds: float = 600
    task_timeout_seconds: float = 600
    item_timeout_seconds: float = 120
    browser_restart_after_domains: int = 25
    checkpoint_after_each_task: bool = True
    checkpoint_after_each_item: bool = True


@dataclass
class DepthDecision:
    level: int
    max_pages: int
    label: str
    should_continue: bool
    run_contact: bool = False
    run_audit: bool = False
    run_social: bool = False
    run_account_strategy: bool = False
    reason: str = ""


class AutonomousResearchRunner:
    """Controlled batch runner for queued public lead research tasks."""

    def __init__(
        self,
        guard: SecurityGuard,
        *,
        search_connector: Any | None = None,
        verifier: Any | None = None,
        contact_discovery: Any | None = None,
        validator: Any | None = None,
        quality_filter: Any | None = None,
        audit_service: Any | None = None,
        social_enrichment: Any | None = None,
        account_intelligence: Any | None = None,
        decision_maker: Any | None = None,
        portal_seed_agent: Any | None = None,
        limits: RunnerLimits | None = None,
    ):
        self.guard = guard
        self.search_connector = search_connector or SmartWebSearchConnector(guard.conn)
        self.verifier = verifier or OfficialWebsiteVerificationAgent(guard)
        self.contact_discovery = contact_discovery or ContactDiscoveryAgent(guard)
        self.validator = validator or MultiSourceValidationAgent(guard)
        self.quality_filter = quality_filter or LeadQualityFilter()
        self.audit_service = audit_service
        self.social_enrichment = social_enrichment or SocialEnrichmentAgent(guard)
        self.account_intelligence = account_intelligence or AccountIntelligenceAgent(guard)
        self.decision_maker = decision_maker or DecisionMakerAgent(guard)
        self.portal_seed_agent = portal_seed_agent or PortalSeedAgent(guard)
        self.limits_override = limits
        self.domains_since_browser_restart = 0

    def run_autonomous_research(self, run_id: int, confirmed: bool = True) -> Dict[str, Any]:
        init_db(self.guard.conn)
        run = get_research_run(self.guard.conn, run_id)
        if not run:
            raise ValueError(f"Research run {run_id} not found.")
        if run.get("status") in {"paused", "stopped_by_user", "completed", "failed"}:
            return {"run_id": run_id, "status": run.get("status"), "reason": "Run is not active."}

        self.guard.assert_source_allowed("smart_web_research", confirmed=confirmed)
        self.guard.assert_source_allowed("public_website", confirmed=confirmed)
        self._ensure_queue(run)

        self.guard.conn.execute(
            "UPDATE research_runs SET status = 'running', started_at = COALESCE(started_at, ?) WHERE run_id = ?",
            (utc_now(), run_id),
        )
        self.guard.conn.commit()

        limits = self._limits_from_run(run)
        progress = self._initial_progress(run)
        started = time.monotonic()
        checkpoint = get_run_checkpoint(self.guard.conn, run_id) or {}
        for key in [
            "tasks_completed",
            "tasks_failed",
            "items_processed",
            "items_skipped",
            "items_failed",
            "new_records_created",
            "existing_records_updated",
            "duplicate_records_skipped",
            "consecutive_errors",
            "last_error_summary",
        ]:
            if checkpoint.get(key) not in (None, ""):
                progress[key] = checkpoint.get(key)
        consecutive_errors = int(progress.get("consecutive_errors") or 0)
        self._checkpoint(run_id, progress, current_task_id=run.get("current_task_id"))
        stop_reason = ""

        while True:
            run = get_research_run(self.guard.conn, run_id) or {}
            if run.get("status") in {"paused", "stopped_by_user"}:
                stop_reason = f"Run status is {run.get('status')}."
                break
            stop_reason = self._stop_reason(run, progress, started, limits)
            if stop_reason:
                break

            task = get_next_search_task(self.guard.conn, run_id)
            if not task:
                stop_reason = "No pending search tasks remain."
                break

            update_research_run_progress(self.guard.conn, run_id, current_task_id=task["task_id"])
            self._checkpoint(run_id, progress, current_task_id=task["task_id"])
            task_stats = self._process_task(task, run, limits, confirmed=confirmed, run_started=started)
            consecutive_errors = consecutive_errors + 1 if task_stats["failed"] else 0

            progress["tasks_completed"] += 1 if task_stats["completed"] else 0
            progress["tasks_failed"] += 1 if task_stats["failed"] else 0
            progress["items_processed"] += int(task_stats.get("items_processed") or 0)
            progress["items_skipped"] += int(task_stats.get("items_skipped") or 0)
            progress["items_failed"] += int(task_stats.get("items_failed") or 0)
            progress["new_records_created"] += int(task_stats.get("new_records_created") or 0)
            progress["existing_records_updated"] += int(task_stats.get("existing_records_updated") or 0)
            progress["duplicate_records_skipped"] += int(task_stats.get("duplicate_records_skipped") or 0)
            progress["queries_used"] += task_stats["queries_used"]
            progress["pages_visited"] += task_stats["pages_visited"]
            progress["verified_leads_found"] += task_stats["verified_leads_found"]
            progress["strong_leads_found"] += task_stats["strong_leads_found"]
            progress["duplicates_skipped"] += task_stats["duplicate_count"]
            progress["rejected_count"] += task_stats["rejected_count"]
            progress["consecutive_errors"] = consecutive_errors
            progress["last_error_summary"] = task_stats.get("user_summary") or progress.get("last_error_summary") or ""
            progress["elapsed_minutes"] = round((time.monotonic() - started) / 60, 2)
            sales_action_rows_found = self._sales_action_row_count(int(run_id))
            progress["estimated_remaining_to_goal"] = max(
                0, limits.target_verified_leads - sales_action_rows_found
            )
            update_research_run_progress(self.guard.conn, run_id, **progress)
            if limits.checkpoint_after_each_task:
                self._checkpoint(
                    run_id,
                    progress,
                    current_task_id=None,
                    last_completed_task_id=task["task_id"],
                    last_error_summary=progress["last_error_summary"],
                )
            self._maybe_expand_after_task(task, run, limits, task_stats, progress)

            if consecutive_errors >= limits.max_consecutive_errors:
                stop_reason = "Run paused after repeated errors."
                self._checkpoint(run_id, progress, last_error_summary=stop_reason)
                complete_research_run(self.guard.conn, run_id, status="paused", notes=stop_reason)
                break
            if limits.delay_between_tasks_seconds > 0:
                time.sleep(limits.delay_between_tasks_seconds)

        final_status = (get_research_run(self.guard.conn, run_id) or {}).get("status")
        if final_status == "running":
            complete_research_run(self.guard.conn, run_id, status="completed", notes=stop_reason)
        elif final_status == "created":
            complete_research_run(self.guard.conn, run_id, status="completed", notes=stop_reason)
        self._checkpoint(run_id, progress, current_task_id=None, last_error_summary=stop_reason)
        final_run = get_research_run(self.guard.conn, run_id) or {}
        return {
            "run_id": run_id,
            "status": final_run.get("status"),
            "stop_reason": stop_reason,
            "progress": {key: final_run.get(key) for key in progress},
        }

    def _ensure_queue(self, run: Dict[str, Any]) -> None:
        run_id = int(run["run_id"])
        if list_search_tasks(self.guard.conn, run_id=run_id, limit=1):
            return
        tasks = CountryResearchPlanner().plan(
            country=run.get("country") or "Global",
            state_region=run.get("state_region"),
            city=run.get("city") or None,
            target_verified_leads=int(run.get("target_verified_leads") or 100),
            niche=run.get("niche") or "luxury real estate developers",
            high_ticket_mode=bool(run.get("high_ticket_mode")),
            research_depth=run.get("research_depth") or "deep",
            run_id=run_id,
        )
        create_search_tasks(self.guard.conn, tasks)

    def _limits_from_run(self, run: Dict[str, Any]) -> RunnerLimits:
        defaults = self.limits_override or RunnerLimits()
        return RunnerLimits(
            target_verified_leads=int(run.get("target_verified_leads") or defaults.target_verified_leads),
            max_search_queries=int(run.get("max_search_queries") or defaults.max_search_queries),
            max_pages_total=int(run.get("max_pages_total") or defaults.max_pages_total),
            max_runtime_minutes=float(
                run.get("max_runtime_minutes")
                if run.get("max_runtime_minutes") is not None
                else defaults.max_runtime_minutes
            ),
            max_tasks_per_run=int(run.get("max_tasks_per_run") or run.get("max_search_queries") or defaults.max_tasks_per_run),
            max_items_per_run=int(run.get("max_items_per_run") or run.get("max_pages_total") or defaults.max_items_per_run),
            max_consecutive_errors=int(run.get("max_consecutive_errors") or defaults.max_consecutive_errors),
            max_retries_per_task=int(run.get("max_retries_per_task") or defaults.max_retries_per_task),
            delay_between_searches_seconds=float(
                run.get("delay_between_searches_seconds")
                if run.get("delay_between_searches_seconds") is not None
                else defaults.delay_between_searches_seconds
            ),
            delay_between_website_visits_seconds=float(
                run.get("delay_between_website_visits_seconds")
                if run.get("delay_between_website_visits_seconds") is not None
                else defaults.delay_between_website_visits_seconds
            ),
            delay_between_tasks_seconds=float(
                run.get("delay_between_tasks_seconds")
                if run.get("delay_between_tasks_seconds") is not None
                else defaults.delay_between_tasks_seconds
            ),
            delay_between_items_seconds=float(
                run.get("delay_between_items_seconds")
                if run.get("delay_between_items_seconds") is not None
                else defaults.delay_between_items_seconds
            ),
            max_searches_per_hour=int(run.get("max_searches_per_hour") or defaults.max_searches_per_hour),
            max_domains_per_hour=int(run.get("max_domains_per_hour") or defaults.max_domains_per_hour),
            max_pages_per_domain=int(run.get("max_pages_per_domain") or defaults.max_pages_per_domain),
            search_budget=run.get("search_budget") or defaults.search_budget,
            search_timeout_seconds=float(run.get("search_timeout_seconds") or defaults.search_timeout_seconds),
            page_load_timeout_seconds=float(run.get("page_load_timeout_seconds") or defaults.page_load_timeout_seconds),
            selector_timeout_seconds=float(run.get("selector_timeout_seconds") or defaults.selector_timeout_seconds),
            total_domain_timeout_seconds=float(
                run.get("total_domain_timeout_seconds")
                or run.get("item_timeout_seconds")
                or defaults.total_domain_timeout_seconds
            ),
            total_task_timeout_seconds=float(
                run.get("total_task_timeout_seconds")
                or run.get("task_timeout_seconds")
                or defaults.total_task_timeout_seconds
            ),
            task_timeout_seconds=float(
                run.get("task_timeout_seconds")
                or run.get("total_task_timeout_seconds")
                or defaults.task_timeout_seconds
            ),
            item_timeout_seconds=float(
                run.get("item_timeout_seconds")
                or run.get("total_domain_timeout_seconds")
                or defaults.item_timeout_seconds
            ),
            browser_restart_after_domains=int(
                run.get("browser_restart_after_domains") or defaults.browser_restart_after_domains
            ),
            checkpoint_after_each_task=bool(
                defaults.checkpoint_after_each_task
                if run.get("checkpoint_after_each_task") is None
                else run.get("checkpoint_after_each_task")
            ),
            checkpoint_after_each_item=bool(
                defaults.checkpoint_after_each_item
                if run.get("checkpoint_after_each_item") is None
                else run.get("checkpoint_after_each_item")
            ),
        )

    def _initial_progress(self, run: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "tasks_completed": int(run.get("tasks_completed") or 0),
            "tasks_failed": int(run.get("tasks_failed") or 0),
            "items_processed": int(run.get("items_processed") or 0),
            "items_skipped": int(run.get("items_skipped") or 0),
            "items_failed": int(run.get("items_failed") or 0),
            "new_records_created": int(run.get("new_records_created") or 0),
            "existing_records_updated": int(run.get("existing_records_updated") or 0),
            "duplicate_records_skipped": int(run.get("duplicate_records_skipped") or 0),
            "consecutive_errors": int(run.get("consecutive_errors") or 0),
            "last_error_summary": run.get("last_error_summary") or "",
            "queries_used": int(run.get("queries_used") or 0),
            "pages_visited": int(run.get("pages_visited") or 0),
            "verified_leads_found": int(run.get("verified_leads_found") or 0),
            "strong_leads_found": int(run.get("strong_leads_found") or 0),
            "duplicates_skipped": int(run.get("duplicates_skipped") or 0),
            "rejected_count": int(run.get("rejected_count") or 0),
            "elapsed_minutes": float(run.get("elapsed_minutes") or 0),
            "estimated_remaining_to_goal": int(run.get("estimated_remaining_to_goal") or 0),
        }

    def _stop_reason(
        self,
        run: Dict[str, Any],
        progress: Dict[str, Any],
        started: float,
        limits: RunnerLimits,
    ) -> str:
        run_id = int(run.get("run_id") or 0)
        if run_id and self._sales_action_row_count(run_id) >= limits.target_verified_leads:
            return "Target Sales Action rows reached."
        if int(progress.get("tasks_completed") or 0) + int(progress.get("tasks_failed") or 0) >= limits.max_tasks_per_run:
            return "Max tasks per run reached."
        if int(progress.get("items_processed") or 0) + int(progress.get("items_skipped") or 0) >= limits.max_items_per_run:
            return "Max items per run reached."
        if int(progress["queries_used"]) >= limits.max_search_queries:
            return "Max search queries reached."
        if int(progress["pages_visited"]) >= limits.max_pages_total:
            return "Max pages total reached."
        if limits.search_budget is not None and int(progress["queries_used"]) >= int(limits.search_budget):
            return "Search budget reached."
        elapsed_hours = (time.monotonic() - started) / 3600
        if elapsed_hours < 1 and int(progress["queries_used"]) >= limits.max_searches_per_hour:
            return "Max searches per hour reached."
        if elapsed_hours < 1 and int(progress["pages_visited"]) >= limits.max_domains_per_hour:
            return "Max domains per hour reached."
        if (time.monotonic() - started) / 60 >= limits.max_runtime_minutes:
            return "Max runtime reached."
        return ""

    def _sales_action_row_count(self, run_id: int) -> int:
        if not run_id:
            return 0
        try:
            records = get_leads_for_export(
                self.guard.conn,
                export_scope="current_run_only",
                selected_run_id=run_id,
                allow_reexport=False,
                only_not_contacted=True,
            )
            if not build_sales_action_rows(records):
                return 0
            export_agent = ExportAgent(self.guard)
            run_context = get_research_run(self.guard.conn, run_id) or {"run_id": run_id}
            count = 0
            for record in records:
                ok, _reason = export_agent._passes_final_export_quality_check(record, run_context=run_context)
                if ok and not sales_action_block_reason(record):
                    count += 1
            return count
        except Exception:
            return 0

    def _process_task(
        self,
        task: Dict[str, Any],
        run: Dict[str, Any],
        limits: RunnerLimits,
        *,
        confirmed: bool,
        run_started: float | None = None,
    ) -> Dict[str, Any]:
        task_id = int(task["task_id"])
        max_task_attempts = max(1, int(limits.max_retries_per_task) + 1)
        self.guard.conn.execute("UPDATE search_tasks SET max_attempts = ? WHERE task_id = ?", (max_task_attempts, task_id))
        self.guard.conn.commit()
        update_search_task(self.guard.conn, task_id, status="running", increment_attempt_count=True)
        stats = {
            "completed": False,
            "failed": False,
            "queries_used": 0,
            "pages_visited": 0,
            "items_processed": 0,
            "items_skipped": 0,
            "items_failed": 0,
            "new_records_created": 0,
            "existing_records_updated": 0,
            "duplicate_records_skipped": 0,
            "leads_found": 0,
            "verified_leads_found": 0,
            "strong_leads_found": 0,
            "duplicate_count": 0,
            "rejected_count": 0,
            "timeout_count": 0,
            "raw_results_found": 0,
            "user_summary": "",
        }
        search_result_count = 0
        skip_query, skip_reason = should_skip_query(self.guard.conn, task["final_query"], run_id=int(task["run_id"]))
        if skip_query:
            update_search_task(self.guard.conn, task_id, status="skipped", last_error=skip_reason)
            stats["completed"] = True
            stats["user_summary"] = "Task was skipped because it was already processed."
            return stats

        if run_started is not None and (time.monotonic() - run_started) / 60 >= limits.max_runtime_minutes:
            stats["timeout_count"] = 1
            stats["user_summary"] = "Run saved partial progress after reaching the max runtime."
            update_search_task(self.guard.conn, task_id, status="pending", timeout_count=1, last_error=stats["user_summary"])
            return stats

        try:
            results = self._search_with_retries(task, run, limits)
            search_result_count = len(results)
            stats["raw_results_found"] = search_result_count
            stats["queries_used"] = 1 if self._run_flag(run, "use_brave_search", True) else 0
            mark_query_searched(
                self.guard.conn,
                task["final_query"],
                country=task.get("country"),
                state_region=task.get("state_region"),
                city=task.get("city"),
                niche=task.get("niche"),
                target_type=task.get("target_type"),
                run_id=int(task["run_id"]),
                result_count=len(results),
            )
            portal_results = self._portal_seed_results_once(task, run, confirmed=confirmed)
            if portal_results:
                results = list(results) + portal_results
                search_result_count = len(results)
                stats["raw_results_found"] = search_result_count
        except (BraveLimitReached, BraveRateLimited) as exc:
            reason_text = str(exc)
            pause_for_budget = any(token in reason_text.lower() for token in ["daily", "monthly", "hard stop"])
            stats["completed"] = not pause_for_budget
            stats["timeout_count"] = 1
            stats["user_summary"] = (
                "Run paused because the configured Brave Search budget limit was reached."
                if pause_for_budget
                else "Task was skipped because the configured search API limit was reached."
            )
            mark_query_searched(
                self.guard.conn,
                task["final_query"],
                country=task.get("country"),
                state_region=task.get("state_region"),
                city=task.get("city"),
                niche=task.get("niche"),
                target_type=task.get("target_type"),
                run_id=int(task["run_id"]),
                timeout_count=1,
                quality_score=0,
                cooldown_until=brave_cooldown_timestamp(hours=1),
            )
            update_search_task(
                self.guard.conn,
                task_id,
                status="paused" if pause_for_budget else ("cooldown" if isinstance(exc, BraveRateLimited) else "skipped"),
                timeout_count=1,
                last_error=stats["user_summary"],
                cooldown_until=brave_cooldown_timestamp(hours=1),
            )
            if pause_for_budget:
                complete_research_run(self.guard.conn, int(task["run_id"]), status="paused", notes=stats["user_summary"])
            log_activity(
                self.guard.conn,
                "autonomous_task_brave_limited",
                "Search task skipped because Brave Search usage was limited.",
                source="autonomous_runner",
                metadata={"task_id": task_id, "query": task.get("final_query"), "reason": str(exc)},
            )
            return stats
        except Exception as exc:
            stats["failed"] = True
            stats["timeout_count"] = 1
            stats["user_summary"] = "Task failed and was skipped."
            mark_query_searched(
                self.guard.conn,
                task["final_query"],
                country=task.get("country"),
                state_region=task.get("state_region"),
                city=task.get("city"),
                niche=task.get("niche"),
                target_type=task.get("target_type"),
                run_id=int(task["run_id"]),
                timeout_count=1,
                quality_score=0,
            )
            refreshed_task = self.guard.conn.execute("SELECT * FROM search_tasks WHERE task_id = ?", (task_id,)).fetchone()
            attempts_used = int(refreshed_task["attempt_count"] or 0) if refreshed_task else int(task.get("attempt_count") or 0) + 1
            max_attempts = int(refreshed_task["max_attempts"] or max_task_attempts) if refreshed_task else max_task_attempts
            retry_status = "failed"
            update_search_task(
                self.guard.conn,
                task_id,
                status=retry_status,
                timeout_count=1,
                last_error=self._safe_user_summary("task_failed"),
                cooldown_until=self._cooldown(days=1),
            )
            log_activity(
                self.guard.conn,
                "autonomous_task_search_failed",
                f"Search task failed after retries: {exc}",
                source="autonomous_runner",
                metadata={"task_id": task_id, "query": task.get("final_query")},
            )
            return stats

        target = self._target_from_task(task, run, limits)
        task_started = time.monotonic()
        for result in results:
            if run_started is not None and (time.monotonic() - run_started) / 60 >= limits.max_runtime_minutes:
                stats["timeout_count"] += 1
                stats["user_summary"] = "Run saved partial progress after reaching the max runtime."
                log_activity(
                    self.guard.conn,
                    "autonomous_run_runtime_limit",
                    "Run hit the max runtime while processing a task; partial progress was saved.",
                    source="autonomous_runner",
                    metadata={"task_id": task_id, "max_runtime_minutes": limits.max_runtime_minutes},
                )
                break
            if time.monotonic() - task_started >= limits.task_timeout_seconds:
                stats["timeout_count"] += 1
                stats["user_summary"] = "Task saved partial progress after timeout."
                log_activity(
                    self.guard.conn,
                    "autonomous_task_timeout",
                    "Task hit the total task timeout; partial progress was saved.",
                    source="autonomous_runner",
                    metadata={"task_id": task_id, "timeout_seconds": limits.task_timeout_seconds},
                )
                break
            if stats["pages_visited"] >= limits.max_pages_total:
                break
            try:
                candidate = self._candidate_from_result(result, task)
                item_key = self._item_key(candidate)
                skip_item, item_reason = should_skip_run_item(self.guard.conn, int(task["run_id"]), item_key)
                if skip_item:
                    stats["items_skipped"] += 1
                    stats["duplicate_count"] += 1
                    stats["duplicate_records_skipped"] += 1
                    self._checkpoint_item(
                        int(task["run_id"]),
                        item_key,
                        stats,
                        status="skipped_duplicate",
                        task_id=task_id,
                        normalized_domain=normalize_domain(candidate.normalized_url or candidate.url),
                        source_url=candidate.url,
                        notes="Item was already processed in this run.",
                    )
                    log_activity(
                        self.guard.conn,
                        "autonomous_item_skipped",
                        item_reason,
                        source="autonomous_runner",
                        metadata={"task_id": task_id, "item_key": item_key},
                    )
                    continue
                mark_run_item_state(
                    self.guard.conn,
                    int(task["run_id"]),
                    item_key,
                    task_id=task_id,
                    normalized_domain=normalize_domain(candidate.normalized_url or candidate.url),
                    source_url=candidate.url,
                    status="processing",
                    increment_attempt_count=True,
                )
                self._checkpoint_item(
                    int(task["run_id"]),
                    item_key,
                    stats,
                    status="processing",
                    task_id=task_id,
                    normalized_domain=normalize_domain(candidate.normalized_url or candidate.url),
                    source_url=candidate.url,
                )
                level1_ok, level1_reason = self._level1_candidate_check(candidate)
                if not level1_ok:
                    stats["rejected_count"] += 1
                    stats["items_skipped"] += 1
                    self._checkpoint_item(
                        int(task["run_id"]),
                        item_key,
                        stats,
                        status="skipped_low_quality",
                        task_id=task_id,
                        normalized_domain=normalize_domain(candidate.normalized_url or candidate.url),
                        source_url=candidate.url,
                        notes="Item was skipped after the candidate quality check.",
                    )
                    log_activity(
                        self.guard.conn,
                        "autonomous_candidate_level1_rejected",
                        level1_reason,
                        source="autonomous_runner",
                        metadata={"task_id": task_id, "url": candidate.url, "title": candidate.title},
                    )
                    continue
                if not candidate.normalized_url:
                    stats["rejected_count"] += 1
                    stats["items_skipped"] += 1
                    self._checkpoint_item(
                        int(task["run_id"]),
                        item_key,
                        stats,
                        status="skipped_low_quality",
                        task_id=task_id,
                        source_url=candidate.url,
                        notes="Candidate URL could not be normalized.",
                    )
                    continue
                skip_domain, reason = should_skip_domain(
                    self.guard.conn,
                    candidate.normalized_url,
                    run_id=int(task["run_id"]),
                )
                if skip_domain:
                    reusable = get_reusable_existing_lead_for_domain(self.guard.conn, candidate.normalized_url)
                    stats["duplicate_count"] += 1
                    stats["duplicate_records_skipped"] += 1
                    stats["items_skipped"] += 1
                    self._checkpoint_item(
                        int(task["run_id"]),
                        item_key,
                        stats,
                        status="existing_record_reused" if reusable else "skipped_duplicate",
                        task_id=task_id,
                        normalized_domain=normalize_domain(candidate.normalized_url),
                        source_url=candidate.url,
                        lead_id=reusable.get("canonical_lead_id") if reusable else None,
                        notes=(
                            reusable.get("reuse_reason")
                            if reusable
                            else "Duplicate or unchanged domain was skipped; no usable canonical lead was found."
                        ),
                    )
                    log_activity(
                        self.guard.conn,
                        "autonomous_domain_reused_existing_lead" if reusable else "autonomous_domain_skipped",
                        reusable.get("reuse_reason") if reusable else reason,
                        source="autonomous_runner",
                        lead_id=reusable.get("canonical_lead_id") if reusable else None,
                        metadata={
                            "task_id": task_id,
                            "url": candidate.normalized_url,
                            "result_status": reusable.get("result_status") if reusable else "skipped",
                            "reason": reason,
                        },
                    )
                    continue
                if should_run_low_effort_freshness_check(self.guard.conn, candidate.normalized_url):
                    reusable = get_reusable_existing_lead_for_domain(self.guard.conn, candidate.normalized_url)
                    lead_id = int((reusable or {}).get("canonical_lead_id") or 0) or None
                    if lead_id:
                        update_lead_fields(
                            self.guard.conn,
                            lead_id,
                            {
                                "last_researched_at": utc_now(),
                                "freshness_score": 90,
                                "stale_lead_label": "Freshness checked",
                                "re_research_reason": "Exported Tier 1 domain received low-effort freshness check.",
                            },
                        )
                    mark_domain_visited(
                        self.guard.conn,
                        candidate.normalized_url,
                        run_id=int(task["run_id"]),
                        lead_id=lead_id,
                        last_status="freshness_checked",
                        rejection_reason="tier_1_exported",
                        notes="Low-effort freshness check only; full deep research was not run.",
                    )
                    stats["items_processed"] += 1
                    stats["user_summary"] = "Low-effort freshness check completed for exported Tier 1 domain."
                    self._checkpoint_item(
                        int(task["run_id"]),
                        item_key,
                        stats,
                        status="completed",
                        task_id=task_id,
                        normalized_domain=normalize_domain(candidate.normalized_url),
                        source_url=candidate.url,
                        lead_id=lead_id,
                        notes=stats["user_summary"],
                    )
                    continue
                item_delay = limits.delay_between_items_seconds
                if item_delay is None:
                    item_delay = limits.delay_between_website_visits_seconds
                if item_delay > 0:
                    time.sleep(item_delay)
                candidate_stats = self._process_candidate(candidate, target, task, limits, confirmed=confirmed)
                for key in [
                    "pages_visited",
                    "leads_found",
                    "verified_leads_found",
                    "strong_leads_found",
                    "duplicate_count",
                    "rejected_count",
                    "timeout_count",
                ]:
                    stats[key] += int(candidate_stats.get(key) or 0)
                for key in [
                    "items_processed",
                    "items_skipped",
                    "items_failed",
                    "new_records_created",
                    "existing_records_updated",
                    "duplicate_records_skipped",
                ]:
                    stats[key] += int(candidate_stats.get(key) or 0)
                self._checkpoint_item(
                    int(task["run_id"]),
                    item_key,
                    stats,
                    status=str(candidate_stats.get("item_status") or "completed"),
                    task_id=task_id,
                    normalized_domain=normalize_domain(candidate.normalized_url or candidate.url),
                    source_url=candidate.url,
                    lead_id=candidate_stats.get("lead_id"),
                    notes=str(candidate_stats.get("user_summary") or ""),
                )
            except Exception as exc:
                stats["rejected_count"] += 1
                stats["items_failed"] += 1
                stats["user_summary"] = "Item was saved as partial."
                log_activity(
                    self.guard.conn,
                    "autonomous_candidate_error",
                    f"Candidate processing failed but run continued: {exc}",
                    source="autonomous_runner",
                    metadata={"task_id": task_id, "result_url": getattr(result, "url", "")},
                )

        quality_score = calculate_search_task_quality_score(
            verified_leads_found=stats["verified_leads_found"],
            leads_found=stats["leads_found"],
            duplicate_count=stats["duplicate_count"],
            rejected_count=stats["rejected_count"],
            timeout_count=stats["timeout_count"],
        )
        mark_query_searched(
            self.guard.conn,
            task["final_query"],
            country=task.get("country"),
            state_region=task.get("state_region"),
            city=task.get("city"),
            niche=task.get("niche"),
            target_type=task.get("target_type"),
            run_id=int(task["run_id"]),
            result_count=search_result_count,
            useful_leads_found=stats["verified_leads_found"],
            duplicate_count=stats["duplicate_count"],
            rejected_count=stats["rejected_count"],
            timeout_count=stats["timeout_count"],
            quality_score=quality_score,
        )
        update_search_task(
            self.guard.conn,
            task_id,
            status="completed",
            leads_found=stats["leads_found"],
            verified_leads_found=stats["verified_leads_found"],
            duplicate_count=stats["duplicate_count"],
            rejected_count=stats["rejected_count"],
            timeout_count=stats["timeout_count"],
        )
        self.guard.conn.execute("UPDATE search_tasks SET quality_score = ? WHERE task_id = ?", (quality_score, task_id))
        self.guard.conn.commit()
        stats["completed"] = True
        return stats

    def _maybe_expand_after_task(
        self,
        task: Dict[str, Any],
        run: Dict[str, Any],
        limits: RunnerLimits,
        stats: Dict[str, Any],
        progress: Dict[str, Any],
    ) -> int:
        if not self._run_flag(run, "use_brave_search", True):
            return 0
        run_id = int(task["run_id"])
        sales_action_rows_found = self._sales_action_row_count(run_id)
        remaining_to_goal = max(0, int(limits.target_verified_leads) - sales_action_rows_found)
        if remaining_to_goal <= 0:
            return 0
        query_capacity = max(0, int(limits.max_search_queries) - int(progress.get("queries_used") or 0))
        if limits.search_budget is not None:
            query_capacity = min(query_capacity, max(0, int(limits.search_budget) - int(progress.get("queries_used") or 0)))
        executed_tasks = int(progress.get("tasks_completed") or 0) + int(progress.get("tasks_failed") or 0)
        task_capacity = max(0, int(limits.max_tasks_per_run) - executed_tasks)
        capacity = min(4, query_capacity, task_capacity, max(1, remaining_to_goal * 2))
        if capacity <= 0:
            return 0

        verified = int(stats.get("verified_leads_found") or 0)
        leads = int(stats.get("leads_found") or 0)
        strong = int(stats.get("strong_leads_found") or 0)
        fresh = int(stats.get("new_records_created") or 0)
        duplicates = int(stats.get("duplicate_count") or 0)
        rejected = int(stats.get("rejected_count") or 0)
        useful_signal = verified > 0 or leads > 0 or fresh > 0
        useful_but_short = useful_signal and strong < min(2, remaining_to_goal)
        duplicate_heavy_with_signal = useful_signal and duplicates >= max(2, fresh + strong + 1)
        raw_results = int(stats.get("raw_results_found") or 0)
        sales_action_short = useful_signal and sales_action_rows_found < int(limits.target_verified_leads)
        low_yield_search = raw_results >= 5 and not useful_signal and (duplicates + rejected) >= 2
        weak_outcome = not useful_signal and (duplicates + rejected) >= max(2, int(stats.get("items_processed") or 0))
        if (weak_outcome and not low_yield_search) or not (
            useful_but_short or sales_action_short or duplicate_heavy_with_signal or low_yield_search
        ):
            return 0

        expansion_tasks = []
        for final_query in self._expansion_query_variants(task, run):
            if len(expansion_tasks) >= capacity:
                break
            skip, _reason = should_skip_query(self.guard.conn, final_query, run_id=run_id)
            if skip:
                continue
            expansion_tasks.append(
                {
                    "run_id": run_id,
                    "country": task.get("country") or run.get("country"),
                    "state_region": task.get("state_region") or run.get("state_region"),
                    "city": task.get("city") or run.get("city"),
                    "area": task.get("area") or run.get("area"),
                    "niche": task.get("niche") or run.get("niche") or "real estate",
                    "target_type": task.get("target_type") or run.get("target_type") or "developer / premium brokerage",
                    "query_template": "smart_expansion",
                    "final_query": final_query,
                    "priority": min(100, int(task.get("priority") or 50) + 8),
                    "max_attempts": 2,
                }
            )
        created_ids = create_search_tasks(self.guard.conn, expansion_tasks)
        if created_ids:
            log_activity(
                self.guard.conn,
                "autonomous_task_expanded",
                "Follow-up discovery tasks were added because a task produced useful signals but not enough fresh leads.",
                source="autonomous_runner",
                metadata={
                    "run_id": run_id,
                    "source_task_id": task.get("task_id"),
                    "created_task_count": len(created_ids),
                    "verified_leads_found": verified,
                    "strong_leads_found": strong,
                    "duplicates": duplicates,
                    "raw_results_found": raw_results,
                },
            )
        return len(created_ids)

    def _expansion_query_variants(self, task: Dict[str, Any], run: Dict[str, Any]) -> List[str]:
        city = str(task.get("city") or run.get("city") or "").strip()
        area = str(task.get("area") or run.get("area") or "").strip()
        target_type = str(task.get("target_type") or run.get("target_type") or "real estate developer").strip()
        target_type = " ".join(target_type.replace("/", " ").split())
        city_phrase = " ".join(part for part in [area, city] if part).strip() or str(run.get("country") or "real estate market").strip()
        country = str(task.get("country") or run.get("country") or "").strip()
        anti_portal_suffix = self._anti_portal_query_suffix(country)
        variants = [
            f'{city_phrase} "our projects" "register interest" "contact us" {anti_portal_suffix}',
            f'{city_phrase} "sales gallery" "request callback" "developer" {anti_portal_suffix}',
            f'{city_phrase} "register your interest" "new launch" "developer" {anti_portal_suffix}',
            f'{city_phrase} "book an appointment" "property developer" official website',
            f'{city_phrase} "our developments" "payment plan" "contact" {anti_portal_suffix}',
            f'{city_phrase} "contact us" "master community" "developer" {anti_portal_suffix}',
            f'{city_phrase} "{target_type}" "register interest" official website',
            f'{city_phrase} "{target_type}" "request callback" contact',
            f'{city_phrase} "register interest" "official website" real estate {anti_portal_suffix}',
            f'{city_phrase} "request callback" "property developer" {anti_portal_suffix}',
            f'{city_phrase} "new launch" "{target_type}" enquiry form',
            f'{city_phrase} "off plan" "{target_type}" WhatsApp',
            f'{city_phrase} "{target_type}" "book a viewing" contact form',
            f'{city_phrase} "payment plan" "{target_type}" official website',
            f'{city_phrase} "book a viewing" "premium brokerage" {anti_portal_suffix}',
            f'{city_phrase} "new launch" "payment plan" "contact" {anti_portal_suffix}',
        ]
        seen = set()
        unique: List[str] = []
        for query in variants:
            normalized = " ".join(query.lower().replace("/", " ").split())
            if normalized in seen or normalized == " ".join(str(task.get("final_query") or "").lower().split()):
                continue
            seen.add(normalized)
            unique.append(query)
        return unique

    def _anti_portal_query_suffix(self, country: str) -> str:
        lowered = (country or "").strip().lower()
        if "arab" in lowered or "uae" in lowered or "emirates" in lowered:
            return "-site:bayut.com -site:propertyfinder.ae -site:dubizzle.com"
        if "india" in lowered:
            return "-site:99acres.com -site:housing.com -site:magicbricks.com -site:justdial.com"
        if "united kingdom" in lowered or lowered == "uk":
            return "-site:rightmove.co.uk -site:zoopla.co.uk -site:onthemarket.com"
        if "united states" in lowered or lowered in {"usa", "us"}:
            return "-site:zillow.com -site:realtor.com -site:redfin.com"
        return ""

    def _search_with_retries(self, task: Dict[str, Any], run: Dict[str, Any], limits: RunnerLimits) -> List[Any]:
        if not self._run_flag(run, "use_brave_search", True):
            log_activity(
                self.guard.conn,
                "autonomous_brave_search_skipped",
                "Brave Search was disabled for this run; portal directory seeds may still run if enabled.",
                source="autonomous_runner",
                metadata={"run_id": task.get("run_id"), "task_id": task.get("task_id")},
            )
            return []
        last_error: Exception | None = None
        attempts = max(1, int(limits.max_retries_per_task) + 1)
        for attempt in range(attempts):
            try:
                if limits.delay_between_searches_seconds > 0:
                    time.sleep(limits.delay_between_searches_seconds)
                started = time.monotonic()
                results = list(
                    self.search_connector.search(
                        task["final_query"],
                        limit=10,
                        country=task.get("country") or "Global",
                        run_id=int(task["run_id"]) if task.get("run_id") else None,
                        task_id=int(task["task_id"]) if task.get("task_id") else None,
                        request_type="discovery",
                        allow_paid_api=True,
                        task_limit_override=1,
                    )
                )
                if time.monotonic() - started > limits.search_timeout_seconds:
                    raise TimeoutError(f"Search timeout after {limits.search_timeout_seconds} seconds.")
                return results
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                time.sleep(min(2, limits.delay_between_searches_seconds))
        raise last_error or RuntimeError("Search failed.")

    def _portal_seed_results_once(self, task: Dict[str, Any], run: Dict[str, Any], *, confirmed: bool) -> List[Dict[str, Any]]:
        if not self._run_flag(run, "use_portal_directories", True):
            return []
        run_id = int(task["run_id"])
        country = str(run.get("country") or task.get("country") or "").strip()
        city = str(run.get("city") or "").strip()
        query_label = f"portal_seed:{country or 'global'}:{city or 'all'}"
        skip_seed, _ = should_skip_query(self.guard.conn, query_label, run_id=run_id)
        if skip_seed:
            return []
        try:
            seeds = self._run_async(
                self.portal_seed_agent.fetch_portal_companies(
                    country=country,
                    city=city or None,
                    max_results=100,
                )
            )
        except Exception as exc:
            mark_query_searched(
                self.guard.conn,
                query_label,
                country=country,
                city=city,
                niche=run.get("niche"),
                target_type=run.get("target_type"),
                run_id=run_id,
                timeout_count=1,
                quality_score=0,
            )
            log_activity(
                self.guard.conn,
                "portal_seed_runner_failed",
                "Portal seed discovery failed safely and normal search results continued.",
                source="autonomous_runner",
                metadata={"run_id": run_id, "reason": str(exc)},
            )
            return []

        results: List[Dict[str, Any]] = []
        unresolved_count = 0
        for seed in seeds:
            official_url = str(seed.get("official_website_url") or "").strip()
            if not official_url:
                unresolved_count += 1
                continue
            company = str(seed.get("company_name") or official_url).strip()
            source_portal = str(seed.get("source_portal_url") or "").strip()
            results.append(
                {
                    "title": company,
                    "url": official_url,
                    "snippet": f"Portal seed from {source_portal}" if source_portal else "Portal seed candidate",
                    "query": query_label,
                    "provider": "portal_seed",
                    "source_type": "portal_seed",
                }
            )
        mark_query_searched(
            self.guard.conn,
            query_label,
            country=country,
            city=city,
            niche=run.get("niche"),
            target_type=run.get("target_type"),
            run_id=run_id,
            result_count=len(seeds),
            useful_leads_found=len(results),
            rejected_count=unresolved_count,
            quality_score=max(0, len(results) * 10 - unresolved_count),
        )
        log_activity(
            self.guard.conn,
            "portal_seed_candidates_added",
            "Portal seed candidates were added to the current run without spending Brave requests.",
            source="autonomous_runner",
            metadata={
                "run_id": run_id,
                "seed_count": len(seeds),
                "official_url_candidates": len(results),
                "unresolved_seed_count": unresolved_count,
            },
        )
        return results

    def _run_flag(self, run: Dict[str, Any], key: str, default: bool = True) -> bool:
        value = run.get(key)
        if value is None:
            return default
        return value in {True, 1, "1", "true", "True", "yes", "Yes"}

    def _run_async(self, coroutine: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coroutine)
        raise RuntimeError("Portal seed discovery must run from the synchronous runner context.")

    def _candidate_from_result(self, result: Any, task: Dict[str, Any]) -> CandidateURL:
        url = self._result_value(result, "url")
        normalized = self.search_connector._official_site_url(url)
        return CandidateURL(
            title=self._result_value(result, "title"),
            url=url,
            snippet=self._result_value(result, "snippet"),
            query=task["final_query"],
            provider=self._result_value(result, "provider") or "autonomous_search",
            source_type=self._result_value(result, "source_type") or "search",
            normalized_url=normalized,
        )

    def _result_value(self, result: Any, key: str) -> str:
        if isinstance(result, dict):
            return str(result.get(key) or "")
        return str(getattr(result, key, "") or "")

    def _level1_candidate_check(self, candidate: CandidateURL) -> tuple[bool, str]:
        if not candidate.normalized_url:
            return False, "Candidate URL could not be normalized."
        text = f"{candidate.title} {candidate.snippet} {candidate.url}".lower()
        junk_terms = [
            "top 10",
            "best real estate websites",
            "news",
            "blog",
            "magazine",
            "wikipedia",
            "directory",
            "jobs",
            "login",
            "sign in",
        ]
        real_estate_terms = [
            "real estate",
            "property",
            "developer",
            "brokerage",
            "realtor",
            "estate agent",
            "homes",
            "residences",
            "off plan",
            "new construction",
        ]
        if any(term in text for term in junk_terms) and not any(term in text for term in ["developer", "brokerage", "property"]):
            return False, "Candidate looks like obvious junk/listicle/news before website visit."
        if not any(term in text for term in real_estate_terms):
            return False, "Candidate has no real-estate signal in title/snippet/URL."
        return True, "Candidate passed Level 1 quick check."

    def _process_candidate(
        self,
        candidate: CandidateURL,
        target: ResearchTarget,
        task: Dict[str, Any],
        limits: RunnerLimits,
        *,
        confirmed: bool,
    ) -> Dict[str, int]:
        stats = {
            "pages_visited": 1,
            "items_processed": 0,
            "items_skipped": 0,
            "items_failed": 0,
            "new_records_created": 0,
            "existing_records_updated": 0,
            "duplicate_records_skipped": 0,
            "leads_found": 0,
            "verified_leads_found": 0,
            "strong_leads_found": 0,
            "duplicate_count": 0,
            "rejected_count": 0,
            "timeout_count": 0,
            "item_status": "completed",
            "user_summary": "",
            "lead_id": None,
        }
        domain_started = time.monotonic()
        try:
            verification = self.verifier.verify(candidate, target, confirmed=confirmed)
        except Exception as exc:
            item_status = "partial" if self._looks_timeout(exc) else "failed"
            mark_domain_visited(
                self.guard.conn,
                candidate.normalized_url or candidate.url,
                run_id=int(task["run_id"]),
                last_status="error",
                is_rejected_source=True,
                rejection_reason=f"Website verification failed: {exc}",
                source_type=candidate.source_type,
            )
            stats["rejected_count"] += 1
            stats["items_failed"] += 1
            stats["item_status"] = item_status
            stats["user_summary"] = "Item was saved as partial." if item_status == "partial" else "Item failed and was skipped."
            return stats

        depth = self._depth_after_verification(verification)
        if not depth.should_continue:
            if verification.manual_review_recommended:
                blocked_reason = verification.rejection_reason or "Website blocked automated access; manual review recommended."
                review_validation = ValidationResult(
                    validation_status="needs_review",
                    validation_notes=blocked_reason,
                )
                review_quality = QualityDecision(passed=False, reasons=[blocked_reason])
                lead_id, is_duplicate = self._save_lead(
                    target, candidate, verification, ContactDiscoveryResult(), review_validation, review_quality
                )
                stats["lead_id"] = lead_id
                assign_lead_to_run(self.guard.conn, lead_id, int(task["run_id"]))
                update_lead_status(self.guard.conn, lead_id, LeadStatus.NEEDS_REVIEW.value, review_notes=blocked_reason)
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "needs_manual_review": True,
                        "manual_review_reason": blocked_reason,
                        "manual_review_status": "needs_manual_review",
                    },
                )
                mark_domain_visited(
                    self.guard.conn,
                    verification.official_website or candidate.normalized_url or candidate.url,
                    run_id=int(task["run_id"]),
                    lead_id=lead_id,
                    last_status=LeadStatus.NEEDS_REVIEW.value,
                    is_rejected_source=False,
                    source_type=candidate.source_type,
                )
                if not is_duplicate:
                    stats["leads_found"] += 1
                    stats["new_records_created"] += 1
                else:
                    stats["duplicate_count"] += 1
                stats["item_status"] = "saved_manual_review"
                stats["user_summary"] = "Website blocked automated access; lead saved for manual review."
                return stats
            mark_domain_visited(
                self.guard.conn,
                verification.official_website or candidate.normalized_url or candidate.url,
                run_id=int(task["run_id"]),
                last_status="rejected",
                is_rejected_source=True,
                rejection_reason=verification.rejection_reason or depth.reason,
                source_type=candidate.source_type,
            )
            stats["rejected_count"] += 1
            stats["items_skipped"] += 1
            stats["item_status"] = "skipped_low_quality"
            stats["user_summary"] = "Item was skipped after official business verification."
            return stats

        contact = ContactDiscoveryResult()
        if depth.run_contact:
            contact_target = target.model_copy(update={"max_pages_per_website": min(depth.max_pages, limits.max_pages_per_domain or depth.max_pages)})
            try:
                if self._domain_timed_out(domain_started, limits):
                    raise TimeoutError("Total domain timeout reached before contact discovery.")
                contact = self.contact_discovery.discover(
                    verification.official_website or candidate.normalized_url or candidate.url,
                    contact_target,
                    company_name=verification.company_name or candidate.title,
                    homepage_html=verification.html,
                    confirmed=confirmed,
                    run_secondary_search=target.research_depth.lower() == "deep",
                )
                stats["pages_visited"] += max(0, len(contact.pages_checked))
            except Exception as exc:
                timeout_reason = self._safe_user_summary("contact_partial")
                contact.notes.append(timeout_reason)
                stats["timeout_count"] += 1 if self._looks_timeout(exc) else 0
                stats["item_status"] = "partial"
                stats["user_summary"] = timeout_reason
                log_activity(
                    self.guard.conn,
                    "autonomous_contact_discovery_error",
                    f"Contact discovery failed safely: {exc}",
                    source="autonomous_runner",
                    metadata={"website": verification.official_website or candidate.normalized_url or candidate.url},
                )

        validation = self.validator.validate(verification, contact, target, source_url=candidate.url)
        quality = self.quality_filter.decide(verification, contact, validation, target, is_duplicate=False)
        existing = self._existing_by_domain(verification.official_website or candidate.normalized_url or candidate.url)
        lead_id, is_duplicate = self._save_lead(target, candidate, verification, contact, validation, quality)
        record_contact_email_verification(self.guard.conn, lead_id, contact)
        stats["lead_id"] = lead_id
        assign_lead_to_run(self.guard.conn, lead_id, int(task["run_id"]))
        if is_duplicate:
            stats["duplicate_count"] += 1
            stats["existing_records_updated"] += 1
            if existing and self._has_meaningful_improvement(existing, verification, contact, validation):
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "updated_since_last_export": bool(existing.get("export_status") == "exported"),
                        "export_quality_notes": "Seen again during autonomous run; useful public data improved.",
                    },
                )
        else:
            stats["leads_found"] += 1
            stats["new_records_created"] += 1

        final_status = LeadStatus.NEEDS_REVIEW.value if quality.passed else LeadStatus.REJECTED.value
        if validation.validation_status in {"verified", "partially_verified"}:
            stats["verified_leads_found"] += 1
        if quality.passed and validation.validation_status in {"verified", "partially_verified"}:
            stats["strong_leads_found"] += 1
        if not quality.passed:
            stats["rejected_count"] += 1
        final_depth = self._depth_after_validation(verification, contact, validation, quality)
        processing_level = self._processing_effort_level(final_depth)
        processing_stage = self._processing_stage(processing_level)
        completion_status = self._completion_status(final_depth, contact, quality, stats)
        if completion_status == "complete" and processing_level < 4:
            completion_status = "needs_manual_review"
        public_contact_status = (
            "complete"
            if contact.best_contact_path and contact.best_contact_path_quality in {"strong", "medium"}
            else "no_public_contact_path"
        )
        manual_review_reason = ""
        if completion_status != "complete":
            manual_review_reason = self._safe_user_summary(completion_status)
        elif not quality.passed:
            manual_review_reason = "Lead quality requires manual review."
        update_lead_fields(
            self.guard.conn,
            lead_id,
            {
                "export_quality_status": "candidate" if quality.passed else "rejected",
                "export_quality_notes": self._safe_user_summary(completion_status),
                "research_effort_level_reached": final_depth.level,
                "research_completion_status": completion_status,
                "partial_research_reason": "" if completion_status == "complete" else self._safe_user_summary(completion_status),
                "effort_level_reached": processing_level,
                "processing_completion_status": completion_status,
                "partial_processing_reason": "" if completion_status == "complete" else self._safe_user_summary(completion_status),
                "last_processing_stage": processing_stage,
                "processing_time_seconds": round(time.monotonic() - domain_started, 2),
                "public_contact_review_status": public_contact_status,
                "lead_journey_review_status": "pending" if final_depth.run_audit else "needs_manual_review",
                "safe_outreach_summary": self._safe_public_summary(final_depth, contact, quality),
                "safe_summary": self._safe_public_summary(final_depth, contact, quality),
                "manual_review_reason": manual_review_reason,
            },
        )
        if final_depth.run_audit:
            audit = self._run_website_audit(
                lead_id,
                verification.official_website or candidate.normalized_url or candidate.url,
                target,
                limits,
                confirmed=confirmed,
            )
            if audit:
                stats["pages_visited"] += 1
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "lead_journey_review_status": "complete",
                        "research_completion_status": "complete" if completion_status == "complete" else completion_status,
                        "processing_completion_status": "complete" if completion_status == "complete" else completion_status,
                        "processing_time_seconds": round(time.monotonic() - domain_started, 2),
                    },
                )
        if final_depth.run_social:
            try:
                if self._domain_timed_out(domain_started, limits):
                    raise TimeoutError("Total domain timeout reached before social enrichment.")
                self.social_enrichment.enrich_lead(lead_id, confirmed=confirmed, use_search=False)
            except Exception as exc:
                log_activity(
                    self.guard.conn,
                    "autonomous_social_enrichment_error",
                    f"Social enrichment failed safely: {exc}",
                    source="autonomous_runner",
                    lead_id=lead_id,
                )
        if quality.passed and processing_level >= 4:
            try:
                if self._domain_timed_out(domain_started, limits):
                    raise TimeoutError("Total domain timeout reached before decision-maker research.")
                self.decision_maker.research_lead(lead_id, confirmed=confirmed)
            except Exception as exc:
                log_activity(
                    self.guard.conn,
                    "autonomous_decision_maker_error",
                    f"Decision-maker research failed safely: {exc}",
                    source="autonomous_runner",
                    lead_id=lead_id,
                )
        try:
            PitchAngleAgent(self.guard).generate_for_lead(lead_id)
            QualificationAgent(self.guard).score_lead(lead_id)
            if final_depth.run_account_strategy:
                run = get_research_run(self.guard.conn, int(task["run_id"])) or {}
                if hasattr(self.account_intelligence, "enable_meta_ad_check"):
                    self.account_intelligence.enable_meta_ad_check = self._run_flag(run, "use_meta_ad_library", True)
                self.account_intelligence.generate_for_lead(lead_id, html=verification.html)
        except Exception as exc:
            log_activity(
                self.guard.conn,
                "autonomous_post_processing_error",
                f"Pitch/scoring/account intelligence failed but run continued: {exc}",
                source="autonomous_runner",
                lead_id=lead_id,
            )
        mark_domain_visited(
            self.guard.conn,
            verification.official_website or candidate.normalized_url or candidate.url,
            run_id=int(task["run_id"]),
            lead_id=lead_id,
            last_status=final_status,
            is_rejected_source=final_status == LeadStatus.REJECTED.value,
            rejection_reason="; ".join(quality.reasons) if final_status == LeadStatus.REJECTED.value else None,
            source_type=candidate.source_type,
        )
        if stats.get("item_status") == "partial" or completion_status != "complete":
            stats["item_status"] = "partial" if completion_status == "partial" else stats.get("item_status", "completed")
        stats["items_processed"] += 1
        stats["user_summary"] = stats.get("user_summary") or self._safe_user_summary(completion_status)
        return stats

    def _save_lead(
        self,
        target: ResearchTarget,
        candidate: CandidateURL,
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        validation: ValidationResult,
        quality: QualityDecision,
    ) -> tuple[int, bool]:
        website = verification.official_website or candidate.normalized_url or candidate.url
        company_name = verification.company_name or candidate.title or website
        clean_name = verification.clean_company_name or company_name
        status = LeadStatus.NEEDS_REVIEW if quality.passed else LeadStatus.REJECTED
        source_urls = [url for url in [candidate.url, website, *contact.source_urls] if url]
        contact_review_note = build_contact_review_note(
            {
                "official_website": website,
                "website": website,
                "business_entity_type": verification.business_entity_type,
                "best_contact_path_type": contact.best_contact_path_type,
                "public_email": contact.public_email,
                "public_phone": contact.public_phone,
                "phone_source_url": contact.phone_source_url,
                "best_contact_source_url": contact.best_contact_source_url,
            }
        )
        lead = LeadCreate(
            business_name=clean_name or company_name,
            company_name=company_name,
            clean_company_name=clean_name,
            raw_company_title=verification.raw_company_title or verification.title,
            category=target.niche,
            business_category=target.niche,
            target_type=target.target_type,
            business_entity_type=verification.business_entity_type,
            target_match_status=verification.target_match_status,
            contact_review_note=contact_review_note,
            website=website,
            official_website=website,
            official_website_confidence_score=verification.confidence_score,
            company_name_confidence_score=verification.company_name_confidence_score,
            location=target.country,
            country=target.country,
            state_region=target.state_region,
            city=target.city,
            area=target.area,
            contact_page_url=contact.contact_form_url,
            contact_form_url=contact.contact_form_url,
            public_phone=contact.public_phone,
            phone_status=contact.phone_status,
            phone_source_url=contact.phone_source_url,
            phone_confidence_score=contact.phone_confidence_score,
            public_email=contact.public_email,
            email_status=contact.email_status,
            email_contact_intent=contact.email_contact_intent,
            email_source_url=contact.email_source_url,
            email_confidence_score=contact.email_confidence_score,
            email_verification_status=contact.email_verification_status,
            email_verification_checked_at=contact.email_verification_checked_at,
            email_verification_notes=contact.email_verification_notes,
            email_verification_mx_host=contact.email_verification_mx_host,
            email_verification_smtp_code=contact.email_verification_smtp_code,
            whatsapp_link=contact.whatsapp_url,
            whatsapp_url=contact.whatsapp_url,
            whatsapp_source_url=contact.whatsapp_source_url,
            inquiry_form_url=contact.inquiry_form_url,
            crm_form_url=contact.crm_form_url,
            company_linkedin_url=contact.company_linkedin_url,
            facebook_url=contact.facebook_url,
            instagram_url=contact.instagram_url,
            source_url=candidate.url,
            source_urls=source_urls,
            source_name=candidate.provider or "autonomous_research_runner",
            source_type=candidate.source_type or "search",
            notes="; ".join(verification.reasons + contact.notes + quality.reasons),
            status=status,
            validation_sources=validation.validation_sources,
            validation_sources_count=validation.validation_sources_count,
            validation_status=validation.validation_status,
            validation_notes=validation.validation_notes,
            confidence_score=validation.confidence_score,
            real_estate_relevance_score=verification.real_estate_relevance_score,
            best_contact_path=contact.best_contact_path,
            best_contact_path_type=contact.best_contact_path_type,
            best_contact_path_quality=contact.best_contact_path_quality,
            best_contact_source_url=contact.best_contact_source_url,
            contact_path=contact.contact_path,
            contact_path_type=contact.contact_path_type,
            contact_path_quality=contact.contact_path_quality,
            has_valid_website=verification.has_valid_website,
            has_contact_path=bool(contact.best_contact_path and contact.best_contact_path_quality in {"strong", "medium"}),
            location_match=verification.location_match,
            not_duplicate=True,
            not_aggregator_only=not verification.aggregator_only,
            high_ticket_mode=target.high_ticket_mode,
            research_depth=target.research_depth,
            export_quality_status="candidate" if quality.passed else "rejected",
            export_quality_notes="; ".join(quality.reasons),
        )
        return insert_or_update_lead(self.guard.conn, lead)

    def _depth_after_verification(self, verification: OfficialWebsiteVerification) -> DepthDecision:
        if (
            verification.rejected
            or verification.aggregator_only
            or verification.confidence_score < 50
            or verification.real_estate_relevance_score < 50
            or not verification.location_match
        ):
            return DepthDecision(
                level=2,
                max_pages=3,
                label="official_website_rejected",
                should_continue=False,
                reason=verification.rejection_reason or "Rejected early after Level 2 official website verification.",
            )
        if verification.confidence_score < 80 or verification.real_estate_relevance_score < 70:
            return DepthDecision(
                level=3,
                max_pages=6,
                label="medium_candidate_contact_only",
                should_continue=True,
                run_contact=True,
                reason="Medium candidate: continue to contact discovery with a limited page budget.",
            )
        return DepthDecision(
            level=5,
            max_pages=12,
            label="strong_candidate_audit",
            should_continue=True,
            run_contact=True,
            run_audit=True,
            reason="Strong candidate: run contact discovery and website audit.",
        )

    def _depth_after_validation(
        self,
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        validation: ValidationResult,
        quality: QualityDecision,
    ) -> DepthDecision:
        if (
            quality.passed
            and verification.confidence_score >= 90
            and verification.real_estate_relevance_score >= 80
            and validation.validation_status in {"verified", "partially_verified"}
            and contact.best_contact_path_quality in {"strong", "medium"}
        ):
            return DepthDecision(
                level=6,
                max_pages=20,
                label="tier_1_full_strategy",
                should_continue=True,
                run_contact=True,
                run_audit=True,
                run_social=True,
                run_account_strategy=True,
                reason="Tier 1 candidate: run full social enrichment and account strategy.",
            )
        if quality.passed:
            return DepthDecision(
                level=5,
                max_pages=12,
                label="strong_candidate_audit",
                should_continue=True,
                run_contact=True,
                run_audit=True,
                reason="Strong verified candidate: run website audit.",
            )
        return DepthDecision(
            level=3,
            max_pages=6,
            label="limited_candidate",
            should_continue=False,
            run_contact=True,
            reason="Candidate did not pass the quality gate after contact/validation.",
        )

    def _run_website_audit(
        self,
        lead_id: int,
        website: str,
        target: ResearchTarget,
        limits: RunnerLimits,
        *,
        confirmed: bool,
    ) -> WebsiteAuditResult | None:
        service = self.audit_service or WebsiteAuditService(
            self.guard,
            browser_mode=getattr(target, "browser_mode", "headless"),
            page_load_timeout_seconds=limits.page_load_timeout_seconds,
            selector_timeout_seconds=limits.selector_timeout_seconds,
        )
        for attempt in range(2):
            try:
                audit = service.audit(website, confirmed=confirmed)
                save_audit(self.guard.conn, lead_id, audit)
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "website_audit_summary": audit.summary,
                        "lead_capture_gap": audit.lead_capture_gap,
                        "lead_journey_review_status": "complete",
                    },
                )
                self._note_domain_processed(limits)
                return audit
            except Exception as exc:
                if self._looks_browser_crash(exc) and attempt == 0:
                    self._restart_browser_session(reason=str(exc))
                    continue
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "export_quality_notes": self._safe_user_summary("lead_journey_partial"),
                        "research_completion_status": "partial",
                        "partial_research_reason": self._safe_user_summary("lead_journey_partial"),
                        "processing_completion_status": "partial",
                        "partial_processing_reason": self._safe_user_summary("lead_journey_partial"),
                        "last_processing_stage": "level_4_enhanced_review",
                        "lead_journey_review_status": "source_unavailable",
                        "safe_outreach_summary": "Lead journey could not be fully reviewed from public data.",
                        "safe_summary": "Lead journey could not be fully reviewed from public data.",
                    },
                )
                log_activity(
                    self.guard.conn,
                    "autonomous_website_audit_error",
                    f"Website audit failed safely: {exc}",
                    source="autonomous_runner",
                    lead_id=lead_id,
                    metadata={"website": website},
                )
                return None
        return None

    def _note_domain_processed(self, limits: RunnerLimits) -> None:
        self.domains_since_browser_restart += 1
        if self.domains_since_browser_restart >= limits.browser_restart_after_domains:
            self._restart_browser_session(reason="browser_restart_after_domains reached")

    def _restart_browser_session(self, reason: str) -> None:
        self.domains_since_browser_restart = 0
        log_activity(
            self.guard.conn,
            "autonomous_browser_session_restart",
            "Browser session restart requested for safe memory cleanup.",
            source="autonomous_runner",
            metadata={
                "reason": reason,
                "policy": "Use fresh Playwright Chromium context; no personal profile, cookies, stealth, or bypass.",
            },
        )

    def _domain_timed_out(self, domain_started: float, limits: RunnerLimits) -> bool:
        return (time.monotonic() - domain_started) >= limits.item_timeout_seconds

    def _looks_timeout(self, exc: Exception) -> bool:
        lowered = str(exc).lower()
        return "timeout" in lowered or "timed out" in lowered

    def _looks_browser_crash(self, exc: Exception) -> bool:
        lowered = str(exc).lower()
        return any(token in lowered for token in ["browser", "target closed", "crash", "context closed"])

    def _target_from_task(self, task: Dict[str, Any], run: Dict[str, Any], limits: RunnerLimits) -> ResearchTarget:
        return ResearchTarget(
            country=task.get("country") or run.get("country") or "Global",
            state_region=task.get("state_region") or run.get("state_region"),
            city=task.get("city") or run.get("city") or "Global",
            area=task.get("area") or run.get("area"),
            niche=task.get("niche") or run.get("niche") or "luxury real estate developers",
            target_type=task.get("target_type") or run.get("target_type") or "developer / premium brokerage",
            high_ticket_mode=bool(run.get("high_ticket_mode")),
            research_depth=run.get("research_depth") or "deep",
            max_leads=limits.target_verified_leads,
            max_search_queries=limits.max_search_queries,
            max_pages_per_website=limits.max_pages_per_domain,
            rate_limit_seconds=limits.delay_between_website_visits_seconds,
            max_runtime_seconds=int(limits.max_runtime_minutes * 60),
        )

    def _existing_by_domain(self, url: str) -> Dict[str, Any] | None:
        domain = normalize_domain(url)
        if not domain:
            return None
        row = self.guard.conn.execute(
            "SELECT * FROM leads WHERE normalized_domain = ? ORDER BY updated_at DESC, id DESC LIMIT 1",
            (domain,),
        ).fetchone()
        return dict(row) if row else None

    def _has_meaningful_improvement(
        self,
        existing: Dict[str, Any],
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        validation: ValidationResult,
    ) -> bool:
        if contact.best_contact_path and not existing.get("best_contact_path"):
            return True
        if contact.public_email and not existing.get("public_email"):
            return True
        if contact.public_phone and not existing.get("public_phone"):
            return True
        if validation.validation_status in {"verified", "partially_verified"} and existing.get("validation_status") not in {
            "verified",
            "partially_verified",
        }:
            return True
        if verification.confidence_score > int(existing.get("official_website_confidence_score") or 0):
            return True
        return False

    def _item_key(self, candidate: CandidateURL) -> str:
        domain = normalize_domain(candidate.normalized_url or candidate.url)
        return domain or (candidate.normalized_url or candidate.url or "").strip().lower()

    def _checkpoint(self, run_id: int, progress: Dict[str, Any], **updates: Any) -> None:
        checkpoint = dict(progress)
        checkpoint.update({key: value for key, value in updates.items() if value is not None or key.startswith("current_")})
        save_run_checkpoint(self.guard.conn, run_id, **checkpoint)

    def _checkpoint_item(
        self,
        run_id: int,
        item_key: str,
        stats: Dict[str, Any],
        *,
        status: str,
        task_id: int,
        normalized_domain: str | None = None,
        source_url: str | None = None,
        lead_id: int | None = None,
        notes: str | None = None,
    ) -> None:
        mark_run_item_state(
            self.guard.conn,
            run_id,
            item_key,
            task_id=task_id,
            normalized_domain=normalized_domain,
            source_url=source_url,
            status=status,
            lead_id=lead_id,
            notes=notes,
            last_error=notes if status in {"failed", "partial"} else None,
        )
        if status != "processing":
            save_run_checkpoint(
                self.guard.conn,
                run_id,
                current_item_key=None,
                last_completed_item_key=item_key,
                items_processed=stats.get("items_processed"),
                items_skipped=stats.get("items_skipped"),
                items_failed=stats.get("items_failed"),
                new_records_created=stats.get("new_records_created"),
                existing_records_updated=stats.get("existing_records_updated"),
                duplicate_records_skipped=stats.get("duplicate_records_skipped"),
                last_error_summary=stats.get("user_summary") or notes,
            )
        else:
            save_run_checkpoint(self.guard.conn, run_id, current_item_key=item_key)

    def _completion_status(
        self,
        final_depth: DepthDecision,
        contact: ContactDiscoveryResult,
        quality: QualityDecision,
        stats: Dict[str, Any],
    ) -> str:
        if stats.get("timeout_count"):
            return "partial"
        if contact.best_contact_path_quality not in {"strong", "medium"}:
            return "no_public_contact_path"
        if not quality.passed:
            return "needs_manual_review"
        if final_depth.level < 5:
            return "needs_manual_review"
        return "complete"

    def _processing_effort_level(self, final_depth: DepthDecision) -> int:
        if final_depth.run_account_strategy:
            return 5
        if final_depth.run_audit or final_depth.run_social:
            return 4
        if final_depth.run_contact:
            return 3
        return min(max(int(final_depth.level or 1), 1), 2)

    def _processing_stage(self, effort_level: int) -> str:
        return {
            1: "level_1_basic_candidate_check",
            2: "level_2_core_verification",
            3: "level_3_required_business_field_review",
            4: "level_4_enhanced_review",
            5: "level_5_account_summary",
        }.get(int(effort_level or 1), "level_1_basic_candidate_check")

    def _safe_user_summary(self, reason: str) -> str:
        messages = {
            "task_failed": "Task failed and was skipped.",
            "partial": "Item was saved as partial.",
            "contact_partial": "Contact path needs manual verification.",
            "lead_journey_partial": "Lead journey could not be fully reviewed from public data.",
            "no_public_contact_path": "No useful public business contact path was confirmed.",
            "needs_manual_review": "Public research needs manual review.",
            "source_unavailable": "Source was unavailable and the item was saved as partial.",
            "complete": "Public research completed.",
        }
        return messages.get(str(reason), "Run can be resumed from the last checkpoint.")

    def _safe_public_summary(
        self,
        final_depth: DepthDecision,
        contact: ContactDiscoveryResult,
        quality: QualityDecision,
    ) -> str:
        if contact.best_contact_path and contact.best_contact_path_quality in {"strong", "medium"}:
            return "Public company presence and contact path were reviewed. Outreach should use the verified business contact path."
        if quality.passed:
            return "Public inquiry journey requires manual review before outreach."
        return "Contact path needs manual verification before this account is used."

    def _cooldown(self, days: int = 1) -> str:
        from datetime import datetime, timedelta, timezone

        return (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)).isoformat()


def run_autonomous_research(run_id: int, guard: SecurityGuard | None = None, confirmed: bool = True) -> Dict[str, Any]:
    own_guard = guard is None
    if guard is None:
        conn = get_connection()
        init_db(conn)
        guard = SecurityGuard(conn=conn)
    try:
        return AutonomousResearchRunner(guard).run_autonomous_research(run_id, confirmed=confirmed)
    finally:
        if own_guard:
            guard.conn.close()
