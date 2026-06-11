from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

from app.core.config import EXPORTS_DIR
from app.core.database import (
    get_connection,
    get_full_lead_records,
    get_research_run,
    init_db,
    list_exports,
    list_search_tasks,
)
from app.models.lead import LeadStatus
from app.services.export_service import automation_pain_signal, selected_email_supports_outreach
from app.services.lead_validation_service import has_valid_contact_path, is_valid_company_for_export


def generate_lead_yield_report(conn_or_run_id, run_id: int | None = None) -> Dict[str, Any]:
    """Summarize whether a research run produced usable fresh leads."""

    own_connection = run_id is None
    conn = get_connection() if own_connection else conn_or_run_id
    run_id = int(conn_or_run_id if run_id is None else run_id)
    init_db(conn)
    run = get_research_run(conn, run_id) or {}
    tasks = list_search_tasks(conn, run_id=run_id, limit=5000)
    run_records = _records_for_run(conn, run_id)
    exported_ids = _exported_lead_ids_for_run(conn, run_id)
    export_ready_records = [
        record
        for record in run_records
        if _is_export_ready(record, exported_ids=exported_ids)
    ]

    total_tasks = len(tasks)
    tasks_completed = sum(1 for task in tasks if task.get("status") == "completed")
    tasks_failed = sum(1 for task in tasks if task.get("status") in {"failed", "retry_pending"})
    timeout_count = sum(int(task.get("timeout_count") or 0) for task in tasks)
    candidates_found = _candidate_count(conn, run_id, tasks, run)
    items_reviewed = _items_reviewed(conn, run_id, run)
    new_records_created = int(run.get("new_records_created") or 0)
    existing_records_updated = int(run.get("existing_records_updated") or 0)
    if not new_records_created:
        new_records_created = sum(1 for record in run_records if int(record["lead"].get("first_seen_run_id") or 0) == run_id)
    duplicates_skipped = int(run.get("duplicates_skipped") or run.get("duplicate_records_skipped") or 0)
    if not duplicates_skipped:
        duplicates_skipped = sum(int(task.get("duplicate_count") or 0) for task in tasks)

    verified_records = [
        record
        for record in run_records
        if record["lead"].get("validation_status") in {"verified", "partially_verified"}
    ]
    denominator = max(1, tasks_completed or total_tasks)
    top_worst = _task_performance(tasks)
    skip_reasons = _skip_reasons(conn, run_id, tasks)
    export_skip_reasons = _export_skip_reasons(run_records)

    report = {
        "run_id": run_id,
        "run_name": run.get("run_name") or "",
        "country": run.get("country") or "",
        "state_region": run.get("state_region") or "",
        "city": run.get("city") or "",
        "niche": run.get("niche") or "",
        "target_type": run.get("target_type") or "",
        "target_verified_leads": int(run.get("target_verified_leads") or 0),
        "total_tasks_created": total_tasks,
        "tasks_completed": tasks_completed,
        "tasks_failed": tasks_failed,
        "total_items_reviewed": items_reviewed,
        "candidates_found": candidates_found,
        "new_records_created": new_records_created,
        "existing_records_updated": existing_records_updated,
        "duplicates_skipped": duplicates_skipped,
        "rejected_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.REJECTED.value),
        "needs_review_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.NEEDS_REVIEW.value),
        "approved_records": sum(1 for record in run_records if record["lead"].get("status") == LeadStatus.APPROVED.value),
        "export_ready_records": len(export_ready_records),
        "records_exported": len(exported_ids),
        "portal_seed_count": _portal_seed_count(conn, run_id),
        "reactivated_hot_count": _reactivated_hot_count(run_records),
        "average_export_ready_records_per_task": round(len(export_ready_records) / denominator, 2),
        "average_verified_records_per_task": round(len(verified_records) / denominator, 2),
        "top_performing_city_state": top_worst["top_city_state"],
        "top_performing_target_type": top_worst["top_target_type"],
        "top_performing_query_task_label": top_worst["top_query"],
        "worst_performing_city_state": top_worst["worst_city_state"],
        "worst_performing_target_type": top_worst["worst_target_type"],
        "worst_performing_query_task_label": top_worst["worst_query"],
        "timeout_failure_count": timeout_count + tasks_failed,
        "timeout_count": timeout_count,
        "failure_count": tasks_failed,
        "skip_count_by_reason": dict(skip_reasons),
        "export_skip_count_by_reason": dict(export_skip_reasons),
        "rejection_breakdown": _rejection_breakdown(conn, run_id, run_records),
    }
    interpretation = _interpret_yield(report)
    report["quality_interpretation"] = interpretation
    report["recommended_next_action"] = _recommended_action(report, interpretation)
    report["generated_at"] = datetime.now().replace(microsecond=0).isoformat()
    if own_connection:
        conn.close()
    return report


def export_lead_yield_report(report: Dict[str, Any], export_dir: Path | None = None) -> Dict[str, str]:
    export_dir = export_dir or EXPORTS_DIR
    export_dir.mkdir(parents=True, exist_ok=True)
    run_id = int(report.get("run_id") or 0)
    date_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"run_yield_report_run_{run_id}_{date_stamp}"
    csv_path = export_dir / f"{base}.csv"
    md_path = export_dir / f"{base}.md"
    _write_yield_csv(report, csv_path)
    _write_yield_markdown(report, md_path)
    return {"csv": str(csv_path), "md": str(md_path)}


def _records_for_run(conn, run_id: int) -> List[Dict[str, Any]]:
    return [
        record
        for record in get_full_lead_records(conn)
        if run_id
        in {
            int(record["lead"].get("first_seen_run_id") or 0),
            int(record["lead"].get("current_run_id") or 0),
            int(record["lead"].get("last_seen_run_id") or 0),
        }
    ]


def _is_export_ready(record: Dict[str, Any], exported_ids: set[int] | None = None) -> bool:
    lead = record.get("lead", {})
    exported_ids = exported_ids or set()
    lead_id = int(lead.get("id") or 0)
    if lead.get("status") not in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}:
        return False
    if lead.get("rejection_type") in {"manual_rejected", "system_rejected", "do_not_export", "duplicate_merged"}:
        return False
    if lead.get("export_status") in {"do_not_export", "archived"}:
        return False
    if lead.get("is_duplicate_of") or lead.get("canonical_lead_id") not in {None, "", lead.get("id")}:
        return False
    if lead.get("export_status") == "exported" and not _as_bool(lead.get("updated_since_last_export")) and lead_id not in exported_ids:
        return False
    if lead.get("is_archived") in {True, 1, "1", "true", "yes"}:
        return False
    if not is_valid_company_for_export(lead):
        return False
    if lead.get("validation_status") not in {"verified", "partially_verified"}:
        return False
    if not (lead.get("official_website") or lead.get("website")):
        return False
    if int(lead.get("official_website_confidence_score") or 0) < 60:
        return False
    if int(lead.get("real_estate_relevance_score") or 0) < 70:
        return False
    if lead.get("location_match") not in {True, 1, "1", "true", "yes"}:
        return False
    if not has_valid_contact_path(lead):
        return False
    pitch = dict(record.get("pitch") or {})
    if record.get("triggers") and "_triggers" not in pitch:
        pitch["_triggers"] = record.get("triggers")
    if not selected_email_supports_outreach(lead) and not automation_pain_signal(lead, record.get("audit", {}), pitch):
        return False
    return True


def _exported_lead_ids_for_run(conn, run_id: int) -> set[int]:
    exported: set[int] = set()
    for row in list_exports(conn):
        if int(row.get("run_id") or 0) != run_id:
            continue
        raw_ids = row.get("exported_lead_ids")
        if isinstance(raw_ids, list):
            parsed = raw_ids
        else:
            try:
                parsed = json.loads(raw_ids or "[]")
            except (TypeError, json.JSONDecodeError):
                parsed = []
        for lead_id in parsed:
            try:
                exported.add(int(lead_id))
            except (TypeError, ValueError):
                continue
    return exported


def _candidate_count(conn, run_id: int, tasks: List[Dict[str, Any]], run: Dict[str, Any]) -> int:
    task_candidate_count = sum(
        max(
            int(task.get("leads_found") or 0),
            int(task.get("leads_found") or 0)
            + int(task.get("duplicate_count") or 0)
            + int(task.get("rejected_count") or 0),
        )
        for task in tasks
    )
    if task_candidate_count:
        return task_candidate_count
    searched = conn.execute(
        "SELECT COALESCE(SUM(result_count), 0) AS total FROM searched_queries WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    return int((searched and searched["total"]) or run.get("total_candidates_found") or 0)


def _items_reviewed(conn, run_id: int, run: Dict[str, Any]) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM research_run_items
        WHERE run_id = ?
          AND status NOT IN ('pending', 'processing')
        """,
        (run_id,),
    ).fetchone()
    return int((row and row["count"]) or run.get("items_processed") or run.get("pages_visited") or 0)


def _portal_seed_count(conn, run_id: int) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS count
        FROM visited_domains
        WHERE (first_seen_run_id = ? OR last_seen_run_id = ?)
          AND source_type = 'portal_seed'
        """,
        (run_id, run_id),
    ).fetchone()
    return int((row and row["count"]) or 0)


def _reactivated_hot_count(records: Iterable[Dict[str, Any]]) -> int:
    return sum(1 for record in records if _as_bool(record.get("lead", {}).get("reactivated_hot")))


def _rejection_breakdown(conn, run_id: int, records: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Counter = Counter()
    rows = conn.execute(
        """
        SELECT rejection_reason, COUNT(*) AS count
        FROM visited_domains
        WHERE (first_seen_run_id = ? OR last_seen_run_id = ?)
          AND (is_rejected_source = 1 OR last_status = 'rejected' OR rejection_reason IS NOT NULL)
        GROUP BY rejection_reason
        """,
        (run_id, run_id),
    ).fetchall()
    for row in rows:
        reason = str(row["rejection_reason"] or "unknown")
        counts[reason] += int(row["count"] or 0)
    for record in records:
        lead = record.get("lead", {})
        if lead.get("status") != LeadStatus.REJECTED.value:
            continue
        reason = str(lead.get("rejection_reason") or "unknown")
        counts[reason] += 1
    return dict(counts)


def _task_performance(tasks: List[Dict[str, Any]]) -> Dict[str, str]:
    city_scores = defaultdict(lambda: {"score": 0, "verified": 0, "leads": 0})
    target_scores = defaultdict(lambda: {"score": 0, "verified": 0, "leads": 0})
    query_scores: List[tuple[int, int, int, str]] = []
    for task in tasks:
        score = int(task.get("quality_score") or 0)
        verified = int(task.get("verified_leads_found") or 0)
        leads = int(task.get("leads_found") or 0)
        city_label = " / ".join(str(task.get(key) or "") for key in ["state_region", "city"] if task.get(key)) or "Unknown"
        target_label = str(task.get("target_type") or "Unknown")
        query_label = str(task.get("final_query") or f"Task {task.get('task_id')}")
        for bucket, label in [(city_scores, city_label), (target_scores, target_label)]:
            bucket[label]["score"] += score
            bucket[label]["verified"] += verified
            bucket[label]["leads"] += leads
        query_scores.append((score, verified, leads, query_label))

    def top_label(bucket: Dict[str, Dict[str, int]]) -> str:
        if not bucket:
            return "No data"
        return max(bucket.items(), key=lambda item: (item[1]["score"], item[1]["verified"], item[1]["leads"], item[0]))[0]

    def worst_label(bucket: Dict[str, Dict[str, int]]) -> str:
        if not bucket:
            return "No data"
        return min(bucket.items(), key=lambda item: (item[1]["score"], item[1]["verified"], item[1]["leads"], item[0]))[0]

    if query_scores:
        top_query = max(query_scores, key=lambda item: (item[0], item[1], item[2], item[3]))[3]
        worst_query = min(query_scores, key=lambda item: (item[0], item[1], item[2], item[3]))[3]
    else:
        top_query = worst_query = "No data"
    return {
        "top_city_state": top_label(city_scores),
        "top_target_type": top_label(target_scores),
        "top_query": top_query,
        "worst_city_state": worst_label(city_scores),
        "worst_target_type": worst_label(target_scores),
        "worst_query": worst_query,
    }


def _skip_reasons(conn, run_id: int, tasks: List[Dict[str, Any]]) -> Counter:
    reasons: Counter = Counter()
    rows = conn.execute(
        "SELECT status, notes, last_error FROM research_run_items WHERE run_id = ?",
        (run_id,),
    ).fetchall()
    for row in rows:
        status = str(row["status"] or "")
        if not status.startswith("skipped") and status not in {"failed", "partial"}:
            continue
        reason = str(row["notes"] or row["last_error"] or status).strip() or status
        reasons[reason] += 1
    for task in tasks:
        if task.get("status") in {"failed", "skipped", "cooldown"}:
            reason = str(task.get("last_error") or task.get("status") or "task skipped").strip()
            reasons[reason] += 1
    return reasons


def _export_skip_reasons(records: Iterable[Dict[str, Any]]) -> Counter:
    reasons: Counter = Counter()
    for record in records:
        lead = record.get("lead", {})
        if _is_export_ready(lead):
            continue
        reason = str(
            lead.get("export_quality_notes")
            or lead.get("rejection_reason")
            or lead.get("manual_review_reason")
            or lead.get("status")
            or "quality gate not passed"
        ).strip()
        reasons[reason[:220]] += 1
    return reasons


def _as_bool(value: Any) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "Yes"}


def _interpret_yield(report: Dict[str, Any]) -> List[str]:
    interpretations: List[str] = []
    target = int(report.get("target_verified_leads") or 0)
    export_ready = int(report.get("export_ready_records") or 0)
    candidates = int(report.get("candidates_found") or 0)
    items_reviewed = int(report.get("total_items_reviewed") or 0)
    duplicates = int(report.get("duplicates_skipped") or 0)
    failure_timeout = int(report.get("timeout_failure_count") or 0)
    tasks_created = int(report.get("total_tasks_created") or 0)

    if target and export_ready >= target:
        interpretations.append("Target reached.")
    if export_ready < max(1, target) and (items_reviewed >= max(20, target * 3) or candidates >= max(20, target * 3)):
        interpretations.append("Discovery produced candidates but quality gates rejected most records.")
    if candidates < max(3, min(10, target or 5)):
        interpretations.append("Discovery source may be weak for this market.")
    if duplicates >= max(2, int(max(items_reviewed, candidates, 1) * 0.3)):
        interpretations.append(
            "This market has already been heavily researched. Try another city/target type or use updated-since-last-export scope."
        )
    if failure_timeout >= max(1, int(max(tasks_created, 1) * 0.3)):
        interpretations.append("Run reliability needs review before scaling.")
    if not interpretations:
        interpretations.append("Run produced measurable activity. Review export-ready records and task quality before scaling.")
    return interpretations


def _recommended_action(report: Dict[str, Any], interpretations: List[str]) -> str:
    joined = " ".join(interpretations).lower()
    if "target reached" in joined:
        return "Review the export-ready records, approve only useful accounts, then export with current_run_only."
    if "heavily researched" in joined:
        return "Move to a different city/area/target type, or use updated_since_last_export for changed records."
    if "reliability" in joined:
        return "Check source health, task errors, network/API configuration, and timeout settings before running a larger batch."
    if "discovery source may be weak" in joined:
        return "Configure a search API or switch to manual/verified seed inputs for this market before scaling."
    if "quality gates rejected" in joined:
        return "Inspect rejected/needs-review records, then refine target type, location, or quality thresholds."
    return "Continue with a small follow-up run and compare yield before increasing limits."


def _write_yield_csv(report: Dict[str, Any], path: Path) -> None:
    summary_keys = [
        "run_id",
        "run_name",
        "country",
        "state_region",
        "city",
        "niche",
        "target_type",
        "target_verified_leads",
        "total_tasks_created",
        "tasks_completed",
        "tasks_failed",
        "total_items_reviewed",
        "candidates_found",
        "new_records_created",
        "existing_records_updated",
        "duplicates_skipped",
        "rejected_records",
        "needs_review_records",
        "approved_records",
        "export_ready_records",
        "records_exported",
        "portal_seed_count",
        "reactivated_hot_count",
        "average_export_ready_records_per_task",
        "average_verified_records_per_task",
        "top_performing_city_state",
        "top_performing_target_type",
        "top_performing_query_task_label",
        "worst_performing_city_state",
        "worst_performing_target_type",
        "worst_performing_query_task_label",
        "timeout_failure_count",
        "quality_interpretation",
        "recommended_next_action",
        "generated_at",
    ]
    row = {}
    for key in summary_keys:
        value = report.get(key)
        row[key] = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
    row["skip_count_by_reason"] = json.dumps(report.get("skip_count_by_reason") or {}, ensure_ascii=False)
    row["export_skip_count_by_reason"] = json.dumps(report.get("export_skip_count_by_reason") or {}, ensure_ascii=False)
    row["rejection_breakdown"] = json.dumps(report.get("rejection_breakdown") or {}, ensure_ascii=False)
    columns = [*summary_keys, "skip_count_by_reason", "export_skip_count_by_reason", "rejection_breakdown"]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerow(row)


def _write_yield_markdown(report: Dict[str, Any], path: Path) -> None:
    lines = [
        f"# Run Yield Report - Run {report.get('run_id')}",
        "",
        f"Generated at: {report.get('generated_at')}",
        "",
        "## Summary Metrics",
        "",
    ]
    metric_keys = [
        "total_tasks_created",
        "tasks_completed",
        "tasks_failed",
        "total_items_reviewed",
        "candidates_found",
        "new_records_created",
        "existing_records_updated",
        "duplicates_skipped",
        "rejected_records",
        "needs_review_records",
        "approved_records",
        "export_ready_records",
        "records_exported",
        "portal_seed_count",
        "reactivated_hot_count",
        "average_export_ready_records_per_task",
        "average_verified_records_per_task",
        "timeout_failure_count",
    ]
    for key in metric_keys:
        lines.append(f"- {key.replace('_', ' ').title()}: {report.get(key)}")
    lines.extend(["", "## Best Performing Groups", ""])
    lines.append(f"- City/State: {report.get('top_performing_city_state')}")
    lines.append(f"- Target Type: {report.get('top_performing_target_type')}")
    lines.append(f"- Query/Task: {report.get('top_performing_query_task_label')}")
    lines.extend(["", "## Worst Performing Groups", ""])
    lines.append(f"- City/State: {report.get('worst_performing_city_state')}")
    lines.append(f"- Target Type: {report.get('worst_performing_target_type')}")
    lines.append(f"- Query/Task: {report.get('worst_performing_query_task_label')}")
    lines.extend(["", "## Skip Reasons", ""])
    for reason, count in (report.get("skip_count_by_reason") or {}).items():
        lines.append(f"- {reason}: {count}")
    lines.extend(["", "## Export Skip Reasons", ""])
    for reason, count in (report.get("export_skip_count_by_reason") or {}).items():
        lines.append(f"- {reason}: {count}")
    lines.extend(["", "## Rejection Breakdown", ""])
    for reason, count in (report.get("rejection_breakdown") or {}).items():
        lines.append(f"- {reason}: {count}")
    lines.extend(["", "## Quality Interpretation", ""])
    for item in report.get("quality_interpretation") or []:
        lines.append(f"- {item}")
    lines.extend(["", "## Recommended Next Action", "", str(report.get("recommended_next_action") or "")])
    path.write_text("\n".join(lines), encoding="utf-8")
