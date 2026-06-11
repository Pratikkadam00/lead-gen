from __future__ import annotations

import csv
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _load_local_env() -> bool:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return False
    loaded = False
    for env_path in [PROJECT_ROOT / ".env", Path.cwd() / ".env"]:
        if env_path.exists():
            loaded = bool(load_dotenv(env_path, override=True)) or loaded
    return loaded


_ENV_LOADED = _load_local_env()

from app.agents.export_agent import ExportAgent
from app.agents.global_lead_hunter_agent import GlobalLeadHunterAgent
from app.agents.query_planning_agent import QueryPlanningAgent
from app.core.config import EXPORTS_DIR
from app.core.database import get_api_usage_summary, get_connection, init_db, list_api_usage
from app.core.security_guard import SecurityGuard
from app.models.global_research import PlannedQuery, ResearchTarget
from app.services.brave_search_service import BraveSearchService
from app.services.export_service import ExportService, build_sales_action_rows


UAE_SMOKE_QUERIES = [
    "Dubai luxury real estate developer official website contact",
    "Dubai off plan property developer contact",
    "Dubai premium real estate brokerage contact",
    "Dubai property developer inquiry form",
    "Dubai luxury property developer WhatsApp",
    'Dubai "register interest" "official website" real estate -site:bayut.com -site:propertyfinder.ae',
    'Dubai "request callback" "property developer" -site:bayut.com -site:propertyfinder.ae',
    'Dubai "book a viewing" "premium brokerage" -site:bayut.com -site:propertyfinder.ae',
    'Dubai "new launch" "payment plan" "contact" -site:bayut.com -site:propertyfinder.ae',
    'site:.ae "Dubai" "register interest" "real estate"',
    'site:.ae "Dubai" "request callback" "off plan"',
    'site:.ae "Dubai" "book a viewing" "property"',
]
SMOKE_QUERIES = UAE_SMOKE_QUERIES


def _sales_action_yield_smoke_queries(target: ResearchTarget) -> List[str]:
    city = (target.city or "Dubai").strip() or "Dubai"
    target_type = (target.target_type or "developer / premium brokerage").strip() or "developer / premium brokerage"
    country_key = (target.country or "").strip().lower()
    if country_key in {"united arab emirates", "uae"}:
        portal_exclusions = "-site:bayut.com -site:propertyfinder.ae -site:dubizzle.com"
        return [
            f'"{city}" "{target_type}" "register your interest" official website {portal_exclusions}',
            f'"{city}" "{target_type}" "book an appointment" contact {portal_exclusions}',
            f'"{city}" "our projects" "contact us" property developer {portal_exclusions}',
            f'"{city}" "sales gallery" "request callback" property developer {portal_exclusions}',
            f'"{city}" "our developments" "payment plan" contact {portal_exclusions}',
            f'"{city}" "master community" "register interest" developer {portal_exclusions}',
            f'"{city}" "new launch" "register your interest" "contact us" {portal_exclusions}',
            f'"{city}" "book a viewing" "request callback" premium brokerage {portal_exclusions}',
            f'site:.ae "{city}" "our projects" "contact us" developer',
            f'site:.ae "{city}" "register your interest" "real estate"',
        ]
    if country_key == "india":
        return [
            f'"{city}" "RERA" "real estate developer" official website',
            f'"{city}" "new launch" "real estate developer" "contact"',
            f'"{city}" "luxury project" "register interest" developer',
            f'"{city}" "premium property consultant" "enquiry"',
            f'site:.in "{city}" "new launch" "real estate developer"',
            f'site:.in "{city}" "contact" "RERA" developer',
        ]
    if country_key in {"united states", "usa", "us"}:
        return [
            f'"{city}" "new construction" "sales office" real estate',
            f'"{city}" "luxury brokerage" "contact us"',
            f'"{city}" "new development" "request information"',
            f'"{city}" "high end realtor team" "contact"',
            f'"{city}" "real estate developer" "new construction sales"',
        ]
    if country_key in {"united kingdom", "uk"}:
        return [
            f'"{city}" "estate agents" "contact"',
            f'"{city}" "new homes" "register interest"',
            f'"{city}" "property developer" "enquiry form"',
            f'"{city}" "luxury property agency" "contact"',
            f'site:.co.uk "{city}" "estate agents" "contact"',
        ]
    if country_key == "canada":
        return [
            f'"{city}" "new homes" "register interest"',
            f'"{city}" "pre-construction" "request information"',
            f'"{city}" "luxury real estate brokerage" "contact"',
            f'site:.ca "{city}" "real estate developer" "contact"',
        ]
    if country_key == "australia":
        return [
            f'"{city}" "display suite" "register interest"',
            f'"{city}" "new apartments" "enquire now"',
            f'"{city}" "property developer" "enquiry"',
            f'site:.com.au "{city}" "property developer" "contact"',
        ]
    return [
        f'"{city}" "{target_type}" official website contact',
        f'"{city}" "{target_type}" inquiry form',
    ]


@dataclass(frozen=True)
class ProviderSmokeConfig:
    country: str = "United Arab Emirates"
    city: str = "Dubai"
    niche: str = "real estate"
    target_type: str = "developer / premium brokerage"
    target_usable_records: int = 5
    max_provider_requests: int = 5
    max_results_per_request: int = 5
    max_runtime_seconds: int = 1800


class _NoopDecisionMaker:
    def research_lead(self, *_args, **_kwargs):
        return None


class _NoopSocialEnrichment:
    def enrich_lead(self, *_args, **_kwargs):
        return {"social_enrichment_status": "skipped_due_to_compliance"}


def _apply_smoke_provider_limits(config: ProviderSmokeConfig) -> Dict[str, str | None]:
    overrides = {
        "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": str(config.max_provider_requests),
        "BRAVE_SEARCH_MAX_REQUESTS_PER_TASK": "1",
        "BRAVE_SEARCH_RESULTS_PER_QUERY": str(config.max_results_per_request),
    }
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    return previous


def _restore_env(previous: Dict[str, str | None]) -> None:
    for key, value in previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def run_provider_smoke_test(
    config: ProviderSmokeConfig | None = None,
    *,
    guard: SecurityGuard | None = None,
    export_dir: Path | None = None,
    confirmed: bool = True,
) -> Dict[str, Any]:
    config = config or ProviderSmokeConfig()
    export_dir = export_dir or EXPORTS_DIR
    export_dir.mkdir(parents=True, exist_ok=True)
    previous_env = _apply_smoke_provider_limits(config)
    own_conn = guard is None
    conn = get_connection() if guard is None else guard.conn
    init_db(conn)
    guard = guard or SecurityGuard(conn)
    started = time.monotonic()
    run_id = 0
    result: Dict[str, Any] = {}
    action_export_path = ""
    diagnostics_path = ""
    provider_errors: List[str] = []
    try:
        brave = BraveSearchService(conn)
        if not brave.is_configured():
            return _failure_report(
                config,
                run_id=0,
                provider_errors=["provider error: Brave Search API key is missing"],
                action_export_path="",
                diagnostics_path="",
                started=started,
                exact_reason="provider error",
                brave=brave,
            )
        if not brave.is_enabled():
            return _failure_report(
                config,
                run_id=0,
                provider_errors=["provider error: Brave Search is disabled"],
                action_export_path="",
                diagnostics_path="",
                started=started,
                exact_reason="provider error",
                brave=brave,
            )
        estimate = brave.pre_run_cost_estimate()
        if int(estimate.get("max_requests_allowed_this_run") or 0) < 1:
            return _failure_report(
                config,
                run_id=0,
                provider_errors=[str(estimate.get("monthly_warning") or "provider request budget is exhausted")],
                action_export_path="",
                diagnostics_path="",
                started=started,
                exact_reason="provider error",
                brave=brave,
            )

        target = ResearchTarget(
            country=config.country,
            city=config.city,
            niche=config.niche,
            target_type=config.target_type,
            high_ticket_mode=True,
            research_depth="deep",
            max_leads=config.target_usable_records,
            max_search_queries=config.max_provider_requests,
            max_pages_per_website=8,
            rate_limit_seconds=0,
            max_runtime_seconds=config.max_runtime_seconds,
        )
        agent = GlobalLeadHunterAgent(guard)
        agent.query_planner.plan = lambda _target: _smoke_query_plan(target, config.max_provider_requests)
        agent.decision_maker = _NoopDecisionMaker()
        agent.social_enrichment = _NoopSocialEnrichment()
        result = agent.run(target, confirmed=confirmed)
        run_id = int(result.get("run_id") or 0)
        diagnostics_path = _write_diagnostics_csv(export_dir, run_id, result.get("diagnostics") or [])

        export_agent = ExportAgent(guard)
        export_agent.service = ExportService(export_dir)
        selected_ids = _selected_record_ids(result)
        if selected_ids:
            try:
                action_export_path = str(
                    export_agent.export_sales_action(
                        "csv",
                        export_scope="selected_leads_only",
                        selected_run_id=run_id,
                        selected_lead_ids=selected_ids,
                        allow_reexport=True,
                        filename=f"action_records_run_{run_id}_{datetime.now().strftime('%Y-%m-%d')}",
                    )
                )
            except Exception as exc:
                provider_errors.append(f"export filter removed everything: {exc}")
        else:
            provider_errors.append("existing saved records were not reusable" if _existing_reuse_attempted(result) else "all results failed verification")

        report = _build_report(
            config,
            run_id=run_id,
            result=result,
            action_export_path=action_export_path,
            diagnostics_path=diagnostics_path,
            provider_errors=provider_errors,
            started=started,
            brave=brave,
        )
        return report
    except Exception as exc:
        brave = BraveSearchService(conn)
        return _failure_report(
            config,
            run_id=run_id,
            provider_errors=[f"other exact error: {exc}"],
            action_export_path=action_export_path,
            diagnostics_path=diagnostics_path,
            started=started,
            exact_reason="other exact error",
            brave=brave,
            result=result,
        )
    finally:
        if own_conn:
            conn.close()
        _restore_env(previous_env)


def _selected_record_ids(result: Dict[str, Any]) -> List[int]:
    ids = [int(lead_id) for lead_id in result.get("lead_ids") or []]
    for item in result.get("diagnostics") or []:
        if item.get("result_status") == "existing_record_reused" and item.get("canonical_lead_id"):
            ids.append(int(item["canonical_lead_id"]))
    unique: List[int] = []
    seen = set()
    for lead_id in ids:
        if lead_id not in seen:
            seen.add(lead_id)
            unique.append(lead_id)
    return unique


def _smoke_query_plan(target: ResearchTarget, max_queries: int) -> List[PlannedQuery]:
    queries: List[PlannedQuery] = []
    seen = set()
    country_key = (target.country or "").strip().lower()
    global_smoke_queries = UAE_SMOKE_QUERIES if country_key in {"united arab emirates", "uae"} else []
    for query in [*_sales_action_yield_smoke_queries(target), *global_smoke_queries]:
        key = " ".join(query.lower().split())
        if key not in seen:
            seen.add(key)
            queries.append(PlannedQuery(query=query, intent="provider_smoke"))
    for planned in QueryPlanningAgent().plan(target):
        key = " ".join(planned.query.lower().split())
        if key in seen:
            continue
        seen.add(key)
        queries.append(planned)
        if len(queries) >= max_queries:
            break
    return queries[:max_queries]


def _existing_reuse_attempted(result: Dict[str, Any]) -> bool:
    return any((item.get("result_status") or "").startswith("existing") for item in result.get("diagnostics") or [])


def _write_diagnostics_csv(export_dir: Path, run_id: int, diagnostics: List[Dict[str, Any]]) -> str:
    path = export_dir / f"provider_smoke_diagnostics_run_{run_id or 'none'}_{datetime.now().strftime('%Y-%m-%d')}.csv"
    columns = sorted({key for item in diagnostics for key in item.keys()}) or ["message"]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for item in diagnostics:
            writer.writerow({key: item.get(key, "") for key in columns})
    return str(path)


def _count_action_rows(path: str) -> int:
    if not path:
        return 0
    file_path = Path(path)
    if not file_path.exists():
        return 0
    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        return len(list(csv.DictReader(handle)))


def _status_for_usable_count(count: int) -> str:
    if count >= 5:
        return "STRONG PASS"
    if count >= 1:
        return "PASS"
    return "FAIL"


def _failure_reason(report: Dict[str, Any]) -> str:
    if report.get("provider_errors"):
        joined = " | ".join(report["provider_errors"])
        lowered = joined.lower()
        if "key is missing" in lowered or "disabled" in lowered or "provider" in lowered:
            return "provider error"
        if "export filter" in lowered:
            return "export filter removed everything"
        return joined
    if int(report.get("raw_results_returned") or 0) == 0:
        return "provider returned no results"
    if int(report.get("candidates_found") or 0) == 0:
        return "all results failed verification"
    if int(report.get("official_websites_verified") or 0) == 0:
        return "verification failed"
    if int(report.get("usable_records_produced") or 0) == 0:
        return "export filter removed everything"
    return "other exact error"


def _build_report(
    config: ProviderSmokeConfig,
    *,
    run_id: int,
    result: Dict[str, Any],
    action_export_path: str,
    diagnostics_path: str,
    provider_errors: List[str],
    started: float,
    brave: BraveSearchService,
) -> Dict[str, Any]:
    usage = get_api_usage_summary(brave.conn, provider="brave", run_id=run_id) if run_id else brave.pre_run_cost_estimate()
    api_rows = list_api_usage(brave.conn, provider="brave", run_id=run_id, limit=100) if run_id else []
    diagnostics = result.get("diagnostics") or []
    raw_results = sum(
        1
        for row in api_rows
        if row.get("status") == "success" and row.get("request_type", "").startswith("discovery")
    ) * config.max_results_per_request
    raw_results = max(raw_results, int(result.get("candidate_count") or 0))
    usable_count = _count_action_rows(action_export_path)
    report = {
        "run_id": run_id,
        "provider": "Brave Search API",
        "brave_enabled": "yes" if brave.settings.enabled else "no",
        "brave_key_configured": "yes" if brave.is_configured() else "no",
        "masked_provider_key": brave.masked_api_key(),
        "provider_requests_used": int(usage.get("requests_used_in_run") or 0),
        "estimated_cost": round(float(usage.get("estimated_cost_in_run") or 0.0), 4),
        "provider_errors": provider_errors
        + [
            str(row.get("error_message") or row.get("status"))
            for row in api_rows
            if row.get("status") not in {"success", "query_skipped_memory"}
        ],
        "raw_results_returned": raw_results,
        "candidates_found": int(result.get("candidate_count") or 0),
        "official_websites_verified": sum(
            1 for item in diagnostics if int(item.get("official_website_confidence_score") or 0) >= 60
        ),
        "saved_records_reused": sum(1 for item in diagnostics if item.get("result_status") == "existing_record_reused"),
        "new_records_created": len(result.get("lead_ids") or []),
        "duplicate_records_merged": sum(1 for item in diagnostics if item.get("is_duplicate")),
        "rejected_records": int(result.get("rejected_count") or 0),
        "usable_records_produced": usable_count,
        "action_export_path": action_export_path,
        "internal_diagnostics_path": diagnostics_path,
        "runtime_seconds": round(time.monotonic() - started, 2),
    }
    report["status"] = _status_for_usable_count(usable_count)
    report["fail_reason"] = "" if report["status"] != "FAIL" else _failure_reason(report)
    return report


def _failure_report(
    config: ProviderSmokeConfig,
    *,
    run_id: int,
    provider_errors: List[str],
    action_export_path: str,
    diagnostics_path: str,
    started: float,
    exact_reason: str,
    brave: BraveSearchService,
    result: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    report = _build_report(
        config,
        run_id=run_id,
        result=result or {},
        action_export_path=action_export_path,
        diagnostics_path=diagnostics_path,
        provider_errors=provider_errors,
        started=started,
        brave=brave,
    )
    report["status"] = "FAIL"
    report["fail_reason"] = exact_reason
    return report


def print_provider_smoke_report(report: Dict[str, Any]) -> None:
    print("\nPROVIDER SMOKE TEST REPORT")
    for key in [
        "run_id",
        "provider",
        "brave_enabled",
        "brave_key_configured",
        "masked_provider_key",
        "provider_requests_used",
        "estimated_cost",
        "provider_errors",
        "raw_results_returned",
        "saved_records_reused",
        "new_records_created",
        "duplicate_records_merged",
        "rejected_records",
        "usable_records_produced",
        "action_export_path",
        "internal_diagnostics_path",
    ]:
        print(f"{key}: {report.get(key)}")
    print(report.get("status", "FAIL"))
    if report.get("status") == "FAIL":
        print(f"fail_reason: {report.get('fail_reason')}")


def main() -> int:
    report = run_provider_smoke_test()
    print_provider_smoke_report(report)
    return 0 if report.get("status") in {"PASS", "STRONG PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
