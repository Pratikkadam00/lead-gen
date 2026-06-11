from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.country_research_planner import CountryResearchPlanner
from app.agents.export_agent import ExportAgent
from app.core.config import EXPORTS_DIR
from app.core.database import (
    complete_research_run,
    create_export_record,
    create_research_run,
    create_search_tasks,
    get_connection,
    get_full_lead_records,
    get_leads_for_export,
    get_research_run,
    get_run_progress,
    init_db,
    list_search_tasks,
    record_lead_export,
)
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadStatus
from app.services.autonomous_research_runner import AutonomousResearchRunner, RunnerLimits
from app.services.discovery_health_service import get_discovery_source_health
from app.services.export_service import ExportService, contains_technical_failure_text
from app.services.lead_yield_report_service import export_lead_yield_report, generate_lead_yield_report
from app.services.lead_validation_service import has_valid_contact_path


@dataclass(frozen=True)
class AcceptanceConfig:
    country: str = "United Arab Emirates"
    city: str = "Dubai"
    niche: str = "real estate"
    target_type: str = "developer / premium brokerage"
    target_verified_records: int = 10
    max_research_tasks: int = 20
    max_items_to_review: int = 150
    max_runtime_minutes: float = 30
    export_scope: str = "current_run_only"
    research_depth: str = "deep"
    high_ticket_mode: bool = True
    delay_between_searches_seconds: float = 1
    delay_between_website_visits_seconds: float = 0.5
    delay_between_tasks_seconds: float = 1
    delay_between_items_seconds: float = 0.5
    max_retries_per_task: int = 1


def run_live_acceptance_test(
    config: AcceptanceConfig | None = None,
    *,
    guard: SecurityGuard | None = None,
    runner_factory: Callable[[SecurityGuard, RunnerLimits], Any] | None = None,
    export_dir: Path | None = None,
    confirmed: bool = True,
) -> Dict[str, Any]:
    """Run a bounded live acceptance check using the existing run/queue/export services."""

    config = config or AcceptanceConfig()
    own_guard = guard is None
    conn = get_connection() if guard is None else guard.conn
    init_db(conn)
    guard = guard or SecurityGuard(conn=conn)
    started = time.monotonic()
    run_id = 0
    runner_result: Dict[str, Any] = {}
    crash_error = ""
    export_paths = {"simple_csv": "", "simple_docx": "", "internal_csv": ""}
    exported_records: List[Dict[str, Any]] = []
    quality_skipped: List[Dict[str, Any]] = []
    discovery_health = get_discovery_source_health()
    yield_report: Dict[str, Any] = {}
    yield_paths = {"csv": "", "md": ""}

    try:
        run_id = _create_acceptance_run(conn, config)
        tasks_created = _create_acceptance_plan(conn, run_id, config)
        limits = _runner_limits(config)
        runner = (
            runner_factory(guard, limits)
            if runner_factory is not None
            else AutonomousResearchRunner(guard, limits=limits)
        )
        runner_result = runner.run_autonomous_research(run_id, confirmed=confirmed)
        exported_records, quality_skipped, export_paths = _generate_acceptance_exports(
            guard,
            run_id,
            config,
            export_dir=export_dir,
        )
        yield_report = generate_lead_yield_report(conn, run_id)
        yield_paths = export_lead_yield_report(yield_report, export_dir=export_dir or EXPORTS_DIR)
    except Exception as exc:
        crash_error = str(exc)
        if run_id:
            try:
                complete_research_run(conn, run_id, status="failed", notes="Live acceptance test failed safely.")
            except Exception:
                pass
    finally:
        runtime_used = round((time.monotonic() - started) / 60, 2)

    report = _build_acceptance_report(
        conn,
        run_id=run_id,
        config=config,
        runtime_used=runtime_used,
        runner_result=runner_result,
        exported_records=exported_records,
        quality_skipped=quality_skipped,
        export_paths=export_paths,
        crash_error=crash_error,
        discovery_health=discovery_health,
        yield_report=yield_report,
        yield_paths=yield_paths,
    )
    if own_guard:
        conn.close()
    return report


def print_acceptance_report(report: Dict[str, Any]) -> None:
    print("\n=== Live Acceptance Test Report ===")
    ordered_keys = [
        "discovery_active_source",
        "discovery_estimated_quality",
        "discovery_warning",
        "discovery_recommended_action",
        "status",
        "run_id",
        "country_city_niche",
        "runtime_used_minutes",
        "tasks_created",
        "tasks_completed",
        "candidates_items_reviewed",
        "new_records_created",
        "existing_records_updated",
        "duplicates_skipped",
        "rejected_records",
        "needs_review_records",
        "approved_records",
        "export_ready_records",
        "records_exported",
        "already_exported_records_skipped",
        "old_run_records_skipped",
        "duplicate_child_rows_exported",
        "rejected_records_exported",
        "invalid_phone_values_exported",
        "invalid_decision_maker_values_exported",
        "internal_debug_wording_in_simple_export",
        "simple_sales_csv_path",
        "simple_sales_docx_path",
        "internal_research_csv_path",
        "yield_quality_interpretation",
        "yield_recommended_next_action",
        "yield_report_csv_path",
        "yield_report_md_path",
    ]
    for key in ordered_keys:
        print(f"{key}: {report.get(key)}")

    if report.get("failing_reasons"):
        print("\nFailing reasons:")
        for item in report["failing_reasons"]:
            lead_ids = item.get("lead_ids") or []
            print(f"- {item['reason']} | affected_record_ids={lead_ids}")

    if report.get("runner_stop_reason"):
        print(f"\nrunner_stop_reason: {report['runner_stop_reason']}")


def _create_acceptance_run(conn, config: AcceptanceConfig) -> int:
    return create_research_run(
        conn,
        run_name=f"Live acceptance test - {config.city} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        country=config.country,
        city=config.city,
        niche=config.niche,
        target_type=config.target_type,
        high_ticket_mode=config.high_ticket_mode,
        research_depth=config.research_depth,
        target_verified_leads=config.target_verified_records,
        max_search_queries=config.max_research_tasks,
        max_pages_total=config.max_items_to_review,
        max_runtime_minutes=config.max_runtime_minutes,
        max_tasks_per_run=config.max_research_tasks,
        max_items_per_run=config.max_items_to_review,
        max_consecutive_errors=10,
        max_retries_per_task=config.max_retries_per_task,
        delay_between_tasks_seconds=config.delay_between_tasks_seconds,
        delay_between_items_seconds=config.delay_between_items_seconds,
        checkpoint_after_each_task=True,
        checkpoint_after_each_item=True,
        status="created",
        notes="Controlled live acceptance test. No outreach is sent.",
    )


def _create_acceptance_plan(conn, run_id: int, config: AcceptanceConfig) -> int:
    planner = CountryResearchPlanner()
    planned_tasks = planner.plan(
        country=config.country,
        city=config.city,
        target_verified_leads=config.target_verified_records,
        niche=config.niche,
        high_ticket_mode=config.high_ticket_mode,
        research_depth=config.research_depth,
        run_id=run_id,
    )
    task_ids = create_search_tasks(conn, planned_tasks[: config.max_research_tasks])
    return len(task_ids)


def _runner_limits(config: AcceptanceConfig) -> RunnerLimits:
    return RunnerLimits(
        target_verified_leads=config.target_verified_records,
        max_search_queries=config.max_research_tasks,
        max_pages_total=config.max_items_to_review,
        max_runtime_minutes=config.max_runtime_minutes,
        max_tasks_per_run=config.max_research_tasks,
        max_items_per_run=config.max_items_to_review,
        max_consecutive_errors=10,
        max_retries_per_task=config.max_retries_per_task,
        delay_between_searches_seconds=config.delay_between_searches_seconds,
        delay_between_website_visits_seconds=config.delay_between_website_visits_seconds,
        delay_between_tasks_seconds=config.delay_between_tasks_seconds,
        delay_between_items_seconds=config.delay_between_items_seconds,
        checkpoint_after_each_task=True,
        checkpoint_after_each_item=True,
    )


def _generate_acceptance_exports(
    guard: SecurityGuard,
    run_id: int,
    config: AcceptanceConfig,
    *,
    export_dir: Path | None,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, str]]:
    export_agent = ExportAgent(guard)
    export_agent.service = ExportService(export_dir or EXPORTS_DIR)
    candidates = get_leads_for_export(
        guard.conn,
        export_scope=config.export_scope,
        selected_run_id=run_id,
    )
    candidate_ids = [int(record["lead"]["id"]) for record in candidates]
    explicit_records = get_full_lead_records(guard.conn, lead_ids=candidate_ids)

    qualified: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for record in explicit_records:
        ok, reason = export_agent._passes_final_export_quality_check(record)
        if ok:
            qualified.append(record)
        else:
            skipped.append({"lead_id": record.get("lead", {}).get("id"), "reason": reason})

    if not qualified:
        return [], skipped, {"simple_csv": "", "simple_docx": "", "internal_csv": ""}

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"live_acceptance_run_{run_id}_{timestamp}"
    report_meta = {
        "Report Name": "Live Acceptance Simple Sales Export",
        "Run ID": str(run_id),
        "Country/City/Niche": f"{config.country} / {config.city} / {config.niche}",
        "Export Scope": config.export_scope,
        "Includes Previously Exported Leads": "No",
        "Total Leads Exported": str(len(qualified)),
        "Generated At": datetime.now().replace(microsecond=0).isoformat(),
    }
    service = export_agent.service
    simple_csv = service.export_simple_sales(
        qualified,
        export_format="csv",
        filename=f"simple_sales_export_{base}",
        report_meta=report_meta,
    )
    simple_docx = service.export_simple_sales(
        qualified,
        export_format="docx",
        filename=f"simple_sales_export_{base}",
        report_meta=report_meta,
    )
    internal_csv = service.export_internal_research(
        qualified,
        filename=f"internal_research_export_{base}",
    )

    lead_ids = [int(record["lead"]["id"]) for record in qualified]
    export_id = create_export_record(
        guard.conn,
        "csv",
        str(simple_csv),
        len(qualified),
        export_name=f"live_acceptance_simple_sales_{run_id}",
        run_id=run_id,
        export_scope=config.export_scope,
        exported_lead_ids=lead_ids,
        includes_previously_exported=False,
        notes="Created by live acceptance test.",
    )
    create_export_record(
        guard.conn,
        "docx",
        str(simple_docx),
        len(qualified),
        export_name=f"live_acceptance_simple_sales_docx_{run_id}",
        run_id=run_id,
        export_scope=config.export_scope,
        exported_lead_ids=lead_ids,
        includes_previously_exported=False,
        notes="Created by live acceptance test.",
    )
    create_export_record(
        guard.conn,
        "csv",
        str(internal_csv),
        len(qualified),
        export_name=f"live_acceptance_internal_research_{run_id}",
        run_id=run_id,
        export_scope=config.export_scope,
        exported_lead_ids=lead_ids,
        includes_previously_exported=False,
        notes="Created by live acceptance test.",
    )
    for lead_id in lead_ids:
        record_lead_export(guard.conn, lead_id, export_id)

    return qualified, skipped, {
        "simple_csv": str(simple_csv),
        "simple_docx": str(simple_docx),
        "internal_csv": str(internal_csv),
    }


def _build_acceptance_report(
    conn,
    *,
    run_id: int,
    config: AcceptanceConfig,
    runtime_used: float,
    runner_result: Dict[str, Any],
    exported_records: Sequence[Dict[str, Any]],
    quality_skipped: Sequence[Dict[str, Any]],
    export_paths: Dict[str, str],
    crash_error: str,
    discovery_health: Dict[str, Any],
    yield_report: Dict[str, Any],
    yield_paths: Dict[str, str],
) -> Dict[str, Any]:
    run = get_research_run(conn, run_id) if run_id else {}
    progress = get_run_progress(conn, run_id) if run_id else {}
    tasks = list_search_tasks(conn, run_id=run_id, limit=1000) if run_id else []
    run_records = _records_for_run(conn, run_id) if run_id else []
    old_run_skipped = _old_run_status_candidates(conn, run_id)
    exported_ids = {int(record["lead"]["id"]) for record in exported_records}
    already_exported_skipped = [
        record
        for record in run_records
        if int(record["lead"].get("id") or 0) not in exported_ids
        if record["lead"].get("status") in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}
        and record["lead"].get("export_status") == "exported"
        and not _as_bool(record["lead"].get("updated_since_last_export"))
    ]

    checks = _run_acceptance_checks(
        exported_records,
        export_paths=export_paths,
        run_id=run_id,
        crash_error=crash_error,
    )
    failing_reasons = checks["failures"]
    tasks_completed = sum(1 for task in tasks if task.get("status") == "completed")
    candidates_reviewed = int(progress.get("items_processed") or run.get("items_processed") or 0)
    if tasks_completed > 0 and candidates_reviewed == 0:
        failing_reasons.append(
            {
                "reason": "Search tasks completed, but no candidate URLs/items were processed. Check the configured search provider or public-search fallback.",
                "lead_ids": [],
            }
        )
    status = "PASS" if not failing_reasons else "FAIL"

    report = {
        "discovery_source_health": discovery_health,
        "discovery_available_sources": ", ".join(discovery_health.get("available_sources") or []),
        "discovery_active_source": discovery_health.get("active_source") or "",
        "discovery_has_search_api_key": bool(discovery_health.get("has_search_api_key")),
        "discovery_estimated_quality": discovery_health.get("estimated_discovery_quality") or "",
        "discovery_warning": discovery_health.get("warning_message") or "",
        "discovery_recommended_action": discovery_health.get("recommended_action") or "",
        "status": status,
        "run_id": run_id,
        "country_city_niche": f"{config.country} / {config.city} / {config.niche}",
        "runtime_used_minutes": runtime_used,
        "tasks_created": len(tasks),
        "tasks_completed": tasks_completed,
        "candidates_items_reviewed": candidates_reviewed,
        "new_records_created": int(progress.get("new_records_created") or run.get("new_records_created") or 0),
        "existing_records_updated": int(progress.get("existing_records_updated") or run.get("existing_records_updated") or 0),
        "duplicates_skipped": int(progress.get("duplicates_skipped") or progress.get("duplicate_records_skipped") or 0),
        "rejected_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.REJECTED.value),
        "needs_review_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.NEEDS_REVIEW.value),
        "approved_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.APPROVED.value),
        "export_ready_records": len(exported_records),
        "records_exported": len(exported_records),
        "quality_skipped_records": len(quality_skipped),
        "already_exported_records_skipped": len(already_exported_skipped),
        "old_run_records_skipped": len(old_run_skipped),
        "duplicate_child_rows_exported": "yes" if checks["duplicate_child_ids"] else "no",
        "rejected_records_exported": "yes" if checks["rejected_ids"] else "no",
        "invalid_phone_values_exported": "yes" if checks["invalid_phone_ids"] else "no",
        "invalid_decision_maker_values_exported": "yes" if checks["invalid_decision_maker_ids"] else "no",
        "internal_debug_wording_in_simple_export": "yes" if checks["technical_wording_found"] else "no",
        "simple_sales_csv_path": export_paths.get("simple_csv") or "",
        "simple_sales_docx_path": export_paths.get("simple_docx") or "",
        "internal_research_csv_path": export_paths.get("internal_csv") or "",
        "yield_report": yield_report,
        "yield_quality_interpretation": " | ".join(yield_report.get("quality_interpretation") or []),
        "yield_recommended_next_action": yield_report.get("recommended_next_action") or "",
        "yield_report_csv_path": yield_paths.get("csv") or "",
        "yield_report_md_path": yield_paths.get("md") or "",
        "runner_status": runner_result.get("status") or run.get("status") or "",
        "runner_stop_reason": runner_result.get("stop_reason") or run.get("notes") or "",
        "failing_reasons": failing_reasons,
    }
    return report


def _run_acceptance_checks(
    exported_records: Sequence[Dict[str, Any]],
    *,
    export_paths: Dict[str, str],
    run_id: int,
    crash_error: str,
) -> Dict[str, Any]:
    failures: List[Dict[str, Any]] = []
    duplicate_child_ids = _lead_ids(record for record in exported_records if record["lead"].get("is_duplicate_of"))
    rejected_ids = _lead_ids(
        record
        for record in exported_records
        if record["lead"].get("status") == LeadStatus.REJECTED.value
        or record["lead"].get("rejection_type") in {"manual_rejected", "system_rejected", "do_not_export", "duplicate_merged"}
    )
    archived_ids = _lead_ids(record for record in exported_records if _as_bool(record["lead"].get("is_archived")))
    do_not_export_ids = _lead_ids(
        record
        for record in exported_records
        if record["lead"].get("export_status") == "do_not_export" or record["lead"].get("rejection_type") == "do_not_export"
    )
    already_exported_ids = _lead_ids(
        record
        for record in exported_records
        if record["lead"].get("export_status") == "exported"
        and not _as_bool(record["lead"].get("updated_since_last_export"))
    )
    wrong_run_ids = _lead_ids(
        record
        for record in exported_records
        if run_id
        and run_id
        not in {
            int(record["lead"].get("first_seen_run_id") or 0),
            int(record["lead"].get("current_run_id") or 0),
            int(record["lead"].get("last_seen_run_id") or 0),
        }
    )
    invalid_website_ids = _lead_ids(
        record
        for record in exported_records
        if not str(record["lead"].get("official_website") or record["lead"].get("website") or "").startswith(("http://", "https://"))
    )
    invalid_contact_ids = _lead_ids(record for record in exported_records if not _has_contact_or_manual_review(record["lead"]))
    invalid_phone_ids = _lead_ids(record for record in exported_records if _invalid_phone_exported(record["lead"]))
    invalid_decision_maker_ids = _lead_ids(record for record in exported_records if _invalid_decision_maker_exported(record["lead"]))
    company_name_ids = _lead_ids(record for record in exported_records if not _simple_name_is_clean(record["lead"]))
    technical_wording_found = _simple_export_has_technical_wording(export_paths.get("simple_csv") or "")

    _add_failure(failures, bool(crash_error), f"App crashed: {crash_error}", [])
    _add_failure(failures, len(exported_records) == 0, "No fresh usable records were exported.", [])
    _add_failure(failures, bool(duplicate_child_ids), "Duplicate child rows were exported.", duplicate_child_ids)
    _add_failure(failures, bool(rejected_ids), "Rejected records were exported.", rejected_ids)
    _add_failure(failures, bool(archived_ids), "Archived records were exported.", archived_ids)
    _add_failure(failures, bool(do_not_export_ids), "do_not_export records were exported.", do_not_export_ids)
    _add_failure(failures, bool(already_exported_ids), "Already-exported unchanged records were exported.", already_exported_ids)
    _add_failure(failures, bool(company_name_ids), "Simple export did not use clean company names.", company_name_ids)
    _add_failure(failures, technical_wording_found, "Simple export contains raw internal/debug wording.", [])
    _add_failure(failures, bool(invalid_website_ids), "Exported records include invalid websites.", invalid_website_ids)
    _add_failure(
        failures,
        bool(invalid_contact_ids),
        "Exported records lack a usable contact path or clear manual-review marker.",
        invalid_contact_ids,
    )
    _add_failure(failures, bool(wrong_run_ids), "current_run_only export included unrelated old-run records.", wrong_run_ids)
    _add_failure(failures, bool(invalid_phone_ids), "Invalid phone values were exported.", invalid_phone_ids)
    _add_failure(
        failures,
        bool(invalid_decision_maker_ids),
        "Invalid decision-maker values were exported.",
        invalid_decision_maker_ids,
    )

    return {
        "failures": failures,
        "duplicate_child_ids": duplicate_child_ids,
        "rejected_ids": rejected_ids,
        "invalid_phone_ids": invalid_phone_ids,
        "invalid_decision_maker_ids": invalid_decision_maker_ids,
        "technical_wording_found": technical_wording_found,
    }


def _records_for_run(conn, run_id: int) -> List[Dict[str, Any]]:
    records = get_full_lead_records(conn)
    return [
        record
        for record in records
        if run_id
        in {
            int(record["lead"].get("first_seen_run_id") or 0),
            int(record["lead"].get("current_run_id") or 0),
            int(record["lead"].get("last_seen_run_id") or 0),
        }
    ]


def _old_run_status_candidates(conn, run_id: int) -> List[Dict[str, Any]]:
    records = get_full_lead_records(conn)
    return [
        record
        for record in records
        if record["lead"].get("status") in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}
        and run_id
        not in {
            int(record["lead"].get("first_seen_run_id") or 0),
            int(record["lead"].get("current_run_id") or 0),
            int(record["lead"].get("last_seen_run_id") or 0),
        }
    ]


def _simple_export_has_technical_wording(path: str) -> bool:
    if not path or not Path(path).exists():
        return False
    text = Path(path).read_text(encoding="utf-8-sig", errors="ignore")
    return contains_technical_failure_text(text)


def _simple_name_is_clean(lead: Dict[str, Any]) -> bool:
    clean = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "").strip()
    if not clean:
        return False
    raw = str(lead.get("raw_company_title") or lead.get("company_name") or "")
    if raw and clean == raw and any(sep in raw for sep in [" | ", " - ", " : "]):
        return False
    return True


def _has_contact_or_manual_review(lead: Dict[str, Any]) -> bool:
    if has_valid_contact_path(lead):
        return True
    status = str(lead.get("status") or "")
    manual_reason = str(lead.get("manual_review_reason") or lead.get("safe_summary") or "")
    return status == LeadStatus.NEEDS_REVIEW.value and bool(manual_reason)


def _invalid_phone_exported(lead: Dict[str, Any]) -> bool:
    if not lead.get("public_phone"):
        return False
    status = str(lead.get("phone_status") or "").lower()
    confidence = int(lead.get("phone_confidence_score") or 0)
    return status in {"invalid", "rejected", "low_confidence"} or (confidence and confidence < 70)


def _invalid_decision_maker_exported(lead: Dict[str, Any]) -> bool:
    if not lead.get("decision_maker_name"):
        return False
    confidence = int(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or 0)
    return confidence < 70


def _lead_ids(records: Iterable[Dict[str, Any]]) -> List[int]:
    return [int(record["lead"]["id"]) for record in records if record.get("lead", {}).get("id") is not None]


def _add_failure(failures: List[Dict[str, Any]], condition: bool, reason: str, lead_ids: Sequence[int]) -> None:
    if condition:
        failures.append({"reason": reason, "lead_ids": list(lead_ids)})


def _as_bool(value: Any) -> bool:
    return value in {True, 1, "1", "true", "yes", "True", "YES"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a small live acceptance test for the local research system.")
    parser.add_argument("--country", default=AcceptanceConfig.country)
    parser.add_argument("--city", default=AcceptanceConfig.city)
    parser.add_argument("--niche", default=AcceptanceConfig.niche)
    parser.add_argument("--target-type", default=AcceptanceConfig.target_type)
    parser.add_argument("--target-verified-records", type=int, default=AcceptanceConfig.target_verified_records)
    parser.add_argument("--max-research-tasks", type=int, default=AcceptanceConfig.max_research_tasks)
    parser.add_argument("--max-items-to-review", type=int, default=AcceptanceConfig.max_items_to_review)
    parser.add_argument("--max-runtime-minutes", type=float, default=AcceptanceConfig.max_runtime_minutes)
    args = parser.parse_args()

    config = AcceptanceConfig(
        country=args.country,
        city=args.city,
        niche=args.niche,
        target_type=args.target_type,
        target_verified_records=args.target_verified_records,
        max_research_tasks=args.max_research_tasks,
        max_items_to_review=args.max_items_to_review,
        max_runtime_minutes=args.max_runtime_minutes,
    )
    report = run_live_acceptance_test(config)
    print_acceptance_report(report)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
