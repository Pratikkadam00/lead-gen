from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Sequence

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.agents.country_research_planner import CountryResearchPlanner
from app.agents.export_agent import ExportAgent
from app.agents.decision_maker_agent import DecisionMakerAgent
from app.agents.global_lead_hunter_agent import GlobalLeadHunterAgent
from app.agents.review_agent import HumanReviewAgent
from app.agents.smart_research_agent import SmartResearchAgent
from app.agents.website_audit_agent import WebsiteAuditAgent
from app.core.database import (
    create_research_run,
    get_connection,
    get_full_lead_records,
    get_leads_for_export,
    get_latest_research_run,
    get_lead,
    get_research_run,
    get_run_progress,
    init_db,
    list_exports,
    list_logs,
    list_research_runs,
    list_search_tasks,
    pause_run,
    resume_run,
    stop_run,
    update_lead_fields,
)
from app.core.permissions import load_connectors
from app.core.security_guard import SecurityGuard
from app.models.source import model_to_dict
from app.models.global_research import ResearchTarget
from app.models.lead import LeadStatus
from app.services.brave_search_service import BraveSearchService
from app.services.export_service import build_plain_sales_rows
from app.services.health_report_service import generate_full_health_report
from app.services.lead_yield_report_service import generate_lead_yield_report
from app.services.memory_service import clear_memory_cooldown, get_memory_snapshot, set_lead_archive_status, set_lead_do_not_export_status
from app.services.outreach_tracker_service import OutreachTrackerService
from app.services.run_job_service import get_run_job_progress, get_run_job_state, request_cancel_run_job, start_run_job
from app.services.run_visibility_service import (
    build_current_run_summary,
    build_export_preview_summary,
    build_run_saved_confirmation,
    candidate_records_for_export_scope,
    filter_records_by_run,
    records_for_run,
)
from app.services.system_check_service import run_system_check


class ReviewRequest(BaseModel):
    notes: str = ""


class ExportRequest(BaseModel):
    format: str = "csv"
    lead_ids: Optional[List[int]] = None


class ResearchRunRequest(BaseModel):
    run_name: str = "Research run"
    country: str = "United Arab Emirates"
    state_region: str = ""
    city: str = "Dubai"
    area: str = ""
    niche: str = "real estate"
    target_type: str = "developer / premium brokerage"
    high_ticket_mode: bool = True
    research_depth: str = "deep"
    target_verified_leads: int = 10
    max_search_queries: int = 20
    max_pages_total: int = 150
    max_runtime_minutes: float = 30
    max_tasks_per_run: int = 20
    max_items_per_run: int = 150
    delay_between_searches_seconds: float = 1.0
    delay_between_tasks_seconds: float = 1.0
    delay_between_items_seconds: float = 0.5
    task_timeout_seconds: float = 180.0
    item_timeout_seconds: float = 90.0
    use_brave_search: bool = True
    use_portal_directories: bool = True
    use_meta_ad_library: bool = True
    status: str = "created"
    notes: str = ""


class ResearchPlanRequest(BaseModel):
    country: Optional[str] = None
    state_region: Optional[str] = None
    city: Optional[str] = None
    niche: Optional[str] = None
    target_verified_leads: Optional[int] = None
    high_ticket_mode: Optional[bool] = None
    research_depth: Optional[str] = None


class StartRunRequest(BaseModel):
    confirmed: bool = False


class LeadReviewActionRequest(BaseModel):
    action: str
    notes: str = ""


class DecisionMakerApproveRequest(BaseModel):
    name: str
    title: str = ""
    source_url: str = ""
    confidence: str = "high"


class ExportPreviewRequest(BaseModel):
    export_type: str = "sales_action_csv"
    export_scope: str = "current_run_only"
    selected_run_id: Optional[int] = None
    selected_lead_ids: Optional[List[int]] = None
    allow_reexport: bool = False
    only_not_contacted: bool = True


class GenerateExportRequest(ExportPreviewRequest):
    filename: Optional[str] = None


class CooldownClearRequest(BaseModel):
    memory_type: str
    identifier: str | int


class OutreachLogContactRequest(BaseModel):
    channel: str = "email"
    notes: str = ""


class OutreachLogReplyRequest(BaseModel):
    interested: bool = True
    notes: str = ""


class OutreachFollowUpRequest(BaseModel):
    date: str
    notes: str = ""


class OutreachStatusRequest(BaseModel):
    status: str
    notes: str = ""


class MemoryRequest(BaseModel):
    run_id: Optional[int] = None
    country: str = ""
    city: str = ""
    status: str = "all"
    exported: str = "all"
    duplicate: str = "all"
    cooldown: str = "all"


class SmartResearchRequest(BaseModel):
    city: str
    country: str = "Global"
    segment: str = "luxury real estate developers"
    max_leads: int = 10
    audit_websites: bool = True
    enrich_public_contact: bool = True
    research_decision_maker: bool = True
    confirmed: bool = False


class GlobalLeadHunterRequest(ResearchTarget):
    confirmed: bool = False


def guard() -> SecurityGuard:
    conn = get_connection()
    init_db(conn)
    return SecurityGuard(conn=conn)


def _clean_run_payload(request: ResearchRunRequest) -> Dict[str, Any]:
    return {
        "run_name": request.run_name,
        "country": request.country,
        "state_region": request.state_region,
        "city": request.city,
        "area": request.area,
        "niche": request.niche,
        "target_type": request.target_type,
        "high_ticket_mode": request.high_ticket_mode,
        "research_depth": request.research_depth,
        "target_verified_leads": max(1, int(request.target_verified_leads or 1)),
        "max_search_queries": max(1, int(request.max_search_queries or 1)),
        "max_pages_total": max(1, int(request.max_pages_total or 1)),
        "max_runtime_minutes": max(1.0, float(request.max_runtime_minutes or 1)),
        "max_tasks_per_run": max(1, int(request.max_tasks_per_run or 1)),
        "max_items_per_run": max(1, int(request.max_items_per_run or 1)),
        "delay_between_searches_seconds": max(0.0, float(request.delay_between_searches_seconds or 0)),
        "delay_between_tasks_seconds": max(0.0, float(request.delay_between_tasks_seconds or 0)),
        "delay_between_items_seconds": max(0.0, float(request.delay_between_items_seconds or 0)),
        "task_timeout_seconds": max(10.0, float(request.task_timeout_seconds or 10)),
        "item_timeout_seconds": max(10.0, float(request.item_timeout_seconds or 10)),
        "use_brave_search": bool(request.use_brave_search),
        "use_portal_directories": bool(request.use_portal_directories),
        "use_meta_ad_library": bool(request.use_meta_ad_library),
        "status": request.status or "created",
        "notes": request.notes,
    }


def _records_response(
    records: Sequence[Dict[str, Any]],
    *,
    selected_run_id: int | None = None,
    include_records: bool = True,
) -> Dict[str, Any]:
    rows = build_plain_sales_rows(records, include_do_not_contact=True)
    for row, record in zip(rows, records):
        lead = record.get("lead", {})
        row["Lead ID"] = lead.get("id")
        row["Priority"] = _priority_signal(record)
        row["Meta Ads"] = _meta_ad_signal(record)
        row["Review Status"] = lead.get("status") or ""
        row["Export Status"] = lead.get("export_status") or ""
        additional = _additional_decision_makers(lead)
        row["Other Decision Makers"] = _other_decision_makers_label(additional)
        if additional:
            first = additional[0]
            row["First Other Decision Maker Name"] = first.get("name") or ""
            row["First Other Decision Maker Title"] = first.get("title") or ""
            row["First Other Decision Maker Source"] = first.get("source_url") or ""
            row["First Other Decision Maker Confidence"] = first.get("confidence") or ""
    response = {
        "selected_run_id": selected_run_id,
        "total": len(records),
        "rows": rows,
    }
    if include_records:
        response["records"] = list(records)
    return response


def _additional_decision_makers(lead: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = lead.get("additional_decision_makers_json")
    if not raw:
        return []
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    try:
        parsed = json.loads(str(raw))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict)]


def _other_decision_makers_label(candidates: Sequence[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for candidate in candidates[:3]:
        name = str(candidate.get("name") or "").strip()
        title = str(candidate.get("title") or "").strip()
        confidence = str(candidate.get("confidence") or "").strip()
        if not name:
            continue
        suffix = f" ({confidence})" if confidence else ""
        label = " - ".join(part for part in [name, title] if part)
        parts.append(f"{label}{suffix}")
    return " | ".join(parts)


def _truthy(value: Any) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "Yes"}


def _priority_signal(record: Dict[str, Any]) -> str:
    lead = record.get("lead", {})
    signals: List[str] = []
    if _truthy(lead.get("reactivated_hot")):
        signals.append("Reactivated Hot")
    for trigger in record.get("triggers", []) or []:
        if trigger.get("trigger_type") == "currently_running_meta_ads":
            signals.append("Active Meta Ads")
            break
    return " | ".join(dict.fromkeys(signals)) if signals else "Standard"


def _meta_ad_signal(record: Dict[str, Any]) -> str:
    for evidence in record.get("evidence", []) or []:
        if evidence.get("evidence_type") != "meta_ad_check" and evidence.get("field_name") != "meta_ad_check":
            continue
        blob = " ".join(
            str(evidence.get(key) or "")
            for key in ("value", "evidence_snippet", "source_url")
        ).strip()
        if "active_ads_found" in blob and "true" in blob.lower():
            return "Active ads found"
        if "no active" in blob.lower() or "active_ads_found" in blob:
            return "No active ads detected"
        return "Checked"
    return "Not checked"


def _filter_run_results(records: List[Dict[str, Any]], result_filter: str) -> List[Dict[str, Any]]:
    result_filter = (result_filter or "all").strip().lower()
    if result_filter in {"all", "all_results", "all results from this run"}:
        return records
    filtered: List[Dict[str, Any]] = []
    for record in records:
        lead = record.get("lead", {})
        is_archived = lead.get("is_archived") in {True, 1, "1", "true"}
        is_duplicate = bool(lead.get("is_duplicate_of"))
        export_status = lead.get("export_status")
        status = lead.get("status")
        first_seen = lead.get("first_seen_run_id")
        current_run = lead.get("current_run_id") or lead.get("last_seen_run_id")
        result_status = record.get("result_status") or record.get("run_item_status")
        if result_filter == "needs_review" and status == LeadStatus.NEEDS_REVIEW.value:
            filtered.append(record)
        elif result_filter in {"ready_to_export", "ready for export"} and status == LeadStatus.APPROVED.value:
            filtered.append(record)
        elif result_filter in {"rejected", "rejected_skipped", "rejected/skipped"} and (
            status == LeadStatus.REJECTED.value or is_archived or is_duplicate or export_status in {"archived", "do_not_export"}
        ):
            filtered.append(record)
        elif result_filter in {"existing_reused", "existing reused"} and (
            result_status in {"existing_record_reused", "existing_lead_reused"} or first_seen != current_run
        ):
            filtered.append(record)
    return filtered


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = get_connection()
    init_db(conn)
    conn.close()
    yield


app = FastAPI(
    title="Local Sales Research Agent System",
    version="1.0.0",
    description="Human-in-the-loop local lead research backend for high-ticket real estate prospects.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health():
    return {"status": "ok", "mode": "local"}


@app.get("/health/full-report")
def full_health_report(run_id: Optional[int] = None):
    local_guard = guard()
    try:
        return generate_full_health_report(local_guard.conn, run_id=run_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/connectors")
def connectors():
    return {name: model_to_dict(connector) for name, connector in load_connectors().items()}


@app.get("/system/check")
def system_check():
    local_guard = guard()
    try:
        return run_system_check(local_guard.conn)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/brave/status")
def brave_status(run_id: Optional[int] = None):
    local_guard = guard()
    try:
        return BraveSearchService(local_guard.conn).status(run_id=run_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/brave/estimate")
def brave_estimate(run_id: Optional[int] = None):
    local_guard = guard()
    try:
        return BraveSearchService(local_guard.conn).pre_run_cost_estimate(run_id=run_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/permission/{connector_name}")
def permission_notice(connector_name: str):
    local_guard = guard()
    try:
        request = local_guard.build_permission_request(connector_name)
        return model_to_dict(request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/leads")
def leads(status: Optional[str] = None):
    local_guard = guard()
    return get_full_lead_records(local_guard.conn, status=status)


@app.get("/runs")
def runs(include_legacy: bool = False, limit: int = 100):
    local_guard = guard()
    return {
        "runs": list_research_runs(local_guard.conn, include_legacy=include_legacy, limit=limit),
        "latest_run": get_latest_research_run(local_guard.conn, include_legacy=include_legacy),
    }


@app.post("/runs")
def create_run(request: ResearchRunRequest):
    local_guard = guard()
    try:
        run_id = create_research_run(local_guard.conn, **_clean_run_payload(request))
        run = get_research_run(local_guard.conn, run_id)
        return {
            "run_id": run_id,
            "run": run,
            "summary": build_current_run_summary(local_guard.conn, run_id),
            "saved_confirmation": build_run_saved_confirmation(build_current_run_summary(local_guard.conn, run_id)),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs/{run_id}")
def run_detail(run_id: int):
    local_guard = guard()
    run = get_research_run(local_guard.conn, run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Research run {run_id} not found.")
    return {
        "run": run,
        "progress": get_run_progress(local_guard.conn, run_id),
        "summary": build_current_run_summary(local_guard.conn, run_id),
    }


@app.post("/runs/{run_id}/plan")
def create_run_plan(run_id: int, request: ResearchPlanRequest):
    local_guard = guard()
    run = get_research_run(local_guard.conn, run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Research run {run_id} not found.")
    try:
        result = CountryResearchPlanner().create_queue(
            local_guard.conn,
            run_id=run_id,
            country=request.country or run.get("country") or "United Arab Emirates",
            state_region=request.state_region if request.state_region is not None else run.get("state_region"),
            city=request.city if request.city is not None else run.get("city"),
            niche=request.niche or run.get("niche") or "real estate",
            target_verified_leads=request.target_verified_leads or int(run.get("target_verified_leads") or 10),
            high_ticket_mode=bool(request.high_ticket_mode if request.high_ticket_mode is not None else run.get("high_ticket_mode")),
            research_depth=request.research_depth or run.get("research_depth") or "deep",
        )
        return {
            **result,
            "tasks": list_search_tasks(local_guard.conn, run_id=run_id),
            "summary": build_current_run_summary(local_guard.conn, run_id),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs/{run_id}/tasks")
def run_tasks(run_id: int, status: Optional[str] = None, limit: int = 500):
    local_guard = guard()
    return {"run_id": run_id, "tasks": list_search_tasks(local_guard.conn, run_id=run_id, status=status, limit=limit)}


@app.post("/runs/{run_id}/start")
def start_run(run_id: int, request: StartRunRequest):
    if not request.confirmed:
        raise HTTPException(status_code=400, detail="Human confirmation is required before starting a research run.")
    local_guard = guard()
    if not get_research_run(local_guard.conn, run_id):
        raise HTTPException(status_code=404, detail=f"Research run {run_id} not found.")
    try:
        job = start_run_job(run_id, confirmed=True, connection_factory=get_connection)
        return {
            "run_id": run_id,
            "accepted": True,
            "job": job,
            "progress": get_run_progress(local_guard.conn, run_id),
            "summary": build_current_run_summary(local_guard.conn, run_id),
            "yield_report": generate_lead_yield_report(local_guard.conn, run_id)
            if job.get("status") in {"completed", "failed", "paused", "stopped_by_user"}
            else {},
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs/{run_id}/job")
def run_job_state(run_id: int):
    try:
        return get_run_job_state(run_id, connection_factory=get_connection)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs/{run_id}/job/progress")
def run_job_progress(run_id: int):
    local_guard = guard()
    try:
        payload = get_run_job_progress(run_id, connection_factory=get_connection)
        payload["summary"] = build_current_run_summary(local_guard.conn, run_id)
        return payload
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/runs/{run_id}/job/cancel")
def cancel_run_job(run_id: int):
    try:
        job = request_cancel_run_job(run_id, connection_factory=get_connection)
        return {"run_id": run_id, "job": job}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/runs/{run_id}/pause")
def pause_research_run_endpoint(run_id: int):
    local_guard = guard()
    try:
        pause_run(local_guard.conn, run_id, notes="Paused through backend API.")
        return {"run_id": run_id, "status": "paused", "progress": get_run_progress(local_guard.conn, run_id)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/runs/{run_id}/resume")
def resume_research_run_endpoint(run_id: int):
    local_guard = guard()
    try:
        resume_run(local_guard.conn, run_id)
        job = start_run_job(run_id, confirmed=True, connection_factory=get_connection)
        return {"run_id": run_id, "status": "running", "job": job, "progress": get_run_progress(local_guard.conn, run_id)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/runs/{run_id}/stop")
def stop_research_run_endpoint(run_id: int):
    local_guard = guard()
    try:
        stop_run(local_guard.conn, run_id, notes="Stopped through backend API.")
        job = request_cancel_run_job(run_id, connection_factory=get_connection)
        return {"run_id": run_id, "status": "stopped_by_user", "job": job, "progress": get_run_progress(local_guard.conn, run_id)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs/{run_id}/progress")
def run_progress(run_id: int):
    local_guard = guard()
    return get_run_progress(local_guard.conn, run_id)


@app.get("/runs/{run_id}/summary")
def run_summary(run_id: int):
    local_guard = guard()
    return build_current_run_summary(local_guard.conn, run_id)


@app.get("/runs/{run_id}/results")
def run_results(run_id: int, result_filter: str = "all", include_records: bool = False):
    local_guard = guard()
    records = records_for_run(local_guard.conn, run_id)
    if (result_filter or "").strip().lower() in {"ready_to_export", "ready for export"}:
        export_ids = {
            int(record.get("lead", {}).get("id") or 0)
            for record in get_leads_for_export(local_guard.conn, export_scope="current_run_only", selected_run_id=run_id)
        }
        filtered = [record for record in records if int(record.get("lead", {}).get("id") or 0) in export_ids]
    else:
        filtered = _filter_run_results(records, result_filter)
    return _records_response(filtered, selected_run_id=run_id, include_records=include_records)


@app.get("/runs/{run_id}/yield-report")
def run_yield_report(run_id: int):
    local_guard = guard()
    try:
        return generate_lead_yield_report(local_guard.conn, run_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/review/queue")
def review_queue(run_id: Optional[int] = None, scope: str = "current_run"):
    local_guard = guard()
    selected_run_id = run_id
    if scope == "latest_run" and selected_run_id is None:
        latest = get_latest_research_run(local_guard.conn, include_legacy=False)
        selected_run_id = int(latest["run_id"]) if latest else None
    records = records_for_run(local_guard.conn, selected_run_id)
    needs_review = [
        record
        for record in records
        if record.get("lead", {}).get("status") == LeadStatus.NEEDS_REVIEW.value
        and record.get("lead", {}).get("manual_review_status") not in {"approved", "rejected", "save_for_later", "do_not_export"}
        and record.get("lead", {}).get("export_status") not in {"exported", "archived", "do_not_export"}
        and not record.get("lead", {}).get("is_archived")
        and not record.get("lead", {}).get("is_duplicate_of")
    ]
    approved = [
        record
        for record in records
        if record.get("lead", {}).get("status") == LeadStatus.APPROVED.value
        and record.get("lead", {}).get("export_status") not in {"exported", "archived", "do_not_export"}
        and not record.get("lead", {}).get("is_archived")
        and not record.get("lead", {}).get("is_duplicate_of")
    ]
    rejected = [
        record
        for record in records
        if record.get("lead", {}).get("status") == LeadStatus.REJECTED.value
        or record.get("lead", {}).get("export_status") in {"archived", "do_not_export"}
        or record.get("lead", {}).get("is_archived")
        or record.get("lead", {}).get("is_duplicate_of")
    ]
    needs_review.sort(
        key=lambda record: (
            0 if _truthy(record.get("lead", {}).get("reactivated_hot")) else 1,
            str(record.get("lead", {}).get("clean_company_name") or record.get("lead", {}).get("company_name") or ""),
        )
    )
    return {
        "selected_run_id": selected_run_id,
        "needs_review": _records_response(needs_review, selected_run_id=selected_run_id),
        "approved_ready_to_export": _records_response(approved, selected_run_id=selected_run_id),
        "rejected": _records_response(rejected, selected_run_id=selected_run_id),
        "empty_message": "No more new leads to review." if not needs_review else "",
    }


@app.post("/leads/{lead_id}/review-action")
def lead_review_action(lead_id: int, request: LeadReviewActionRequest):
    local_guard = guard()
    reviewer = HumanReviewAgent(local_guard)
    action = (request.action or "").strip().lower()
    try:
        if action == "approve":
            review_id = reviewer.approve(lead_id, request.notes or "Approved through backend API.")
        elif action == "reject":
            review_id = reviewer.reject(lead_id, request.notes or "Rejected through backend API.")
        elif action in {"needs_more_research", "needs_review"}:
            review_id = reviewer.needs_more_research(lead_id, request.notes or "Needs more research.")
        elif action == "save_for_later":
            update_lead_fields(
                local_guard.conn,
                lead_id,
                {"lead_tier": "Tier 3: Save for later", "manual_review_status": "save_for_later"},
            )
            review_id = 0
        elif action == "do_not_export":
            set_lead_do_not_export_status(local_guard.conn, lead_id, True)
            review_id = 0
        elif action == "archive":
            set_lead_archive_status(local_guard.conn, lead_id, True)
            review_id = 0
        elif action == "unarchive":
            set_lead_archive_status(local_guard.conn, lead_id, False)
            review_id = 0
        else:
            raise ValueError("Unsupported review action.")
        record = get_full_lead_records(local_guard.conn, lead_ids=[lead_id])
        return {"lead_id": lead_id, "review_id": review_id, "lead": get_lead(local_guard.conn, lead_id), "record": record[0] if record else {}}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/decision-maker/approve-primary")
def approve_primary_decision_maker(lead_id: int, request: DecisionMakerApproveRequest):
    clean_name = (request.name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Decision-maker name is required.")
    local_guard = guard()
    try:
        update_lead_fields(
            local_guard.conn,
            lead_id,
            {
                "decision_maker_name": clean_name,
                "decision_maker_title": (request.title or "").strip(),
                "decision_maker_source_url": (request.source_url or "").strip(),
                "decision_maker_confidence": 90,
                "decision_maker_confidence_score": 90,
                "decision_maker_status": "found",
                "decision_maker_notes": "Operator approved public decision-maker candidate as primary.",
                "primary_decision_maker_name": clean_name,
                "primary_decision_maker_title": (request.title or "").strip(),
                "primary_decision_maker_source_url": (request.source_url or "").strip(),
                "primary_decision_maker_confidence": "high",
            },
        )
        record = get_full_lead_records(local_guard.conn, lead_ids=[lead_id])
        return {
            "lead_id": lead_id,
            "lead": get_lead(local_guard.conn, lead_id),
            "record": record[0] if record else {},
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/outreach/log-contact")
def outreach_log_contact(lead_id: int, request: OutreachLogContactRequest):
    local_guard = guard()
    try:
        lead = OutreachTrackerService(local_guard.conn).log_contact(lead_id, request.channel, request.notes)
        return {"lead_id": lead_id, "lead": lead}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/outreach/log-reply")
def outreach_log_reply(lead_id: int, request: OutreachLogReplyRequest):
    local_guard = guard()
    try:
        lead = OutreachTrackerService(local_guard.conn).log_reply(lead_id, request.interested, request.notes)
        return {"lead_id": lead_id, "lead": lead}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/outreach/set-follow-up")
def outreach_set_follow_up(lead_id: int, request: OutreachFollowUpRequest):
    local_guard = guard()
    try:
        lead = OutreachTrackerService(local_guard.conn).set_next_follow_up(lead_id, request.date, request.notes)
        return {"lead_id": lead_id, "lead": lead}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/outreach/update-status")
def outreach_update_status(lead_id: int, request: OutreachStatusRequest):
    local_guard = guard()
    try:
        lead = OutreachTrackerService(local_guard.conn).update_status(lead_id, request.status, request.notes)
        return {"lead_id": lead_id, "lead": lead}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/outreach/pipeline")
def outreach_pipeline():
    local_guard = guard()
    service = OutreachTrackerService(local_guard.conn)
    return {
        "summary": service.get_pipeline_summary(),
        "due_this_week": service.get_due_follow_ups(within_days=7),
        "stale_no_reply": service.get_stale_no_reply(days=14),
        "recently_contacted": service.get_recently_contacted(days=14),
    }


@app.get("/outreach/due-follow-ups")
def outreach_due_follow_ups(within_days: int = 7):
    local_guard = guard()
    return {"rows": OutreachTrackerService(local_guard.conn).get_due_follow_ups(within_days=within_days)}


@app.get("/outreach/stale-no-reply")
def outreach_stale_no_reply(days: int = 14):
    local_guard = guard()
    return {"rows": OutreachTrackerService(local_guard.conn).get_stale_no_reply(days=days)}


@app.post("/exports/preview")
def export_preview(request: ExportPreviewRequest):
    local_guard = guard()
    try:
        if request.export_scope == "current_run_only" and not request.selected_run_id:
            raise ValueError("Select a run before using Export this run only.")
        export_type = (request.export_type or "sales_action_csv").strip().lower()
        enforce_sales_action_rules = export_type in {"sales_action_csv", "sales_action_docx"}
        candidate_records = candidate_records_for_export_scope(
            local_guard.conn,
            request.export_scope,
            selected_run_id=request.selected_run_id,
            selected_lead_ids=request.selected_lead_ids,
        )
        selected_records, skipped_records = ExportAgent(local_guard)._qualified_records_for_export(
            export_scope=request.export_scope,
            selected_run_id=request.selected_run_id,
            selected_lead_ids=request.selected_lead_ids,
            allow_reexport=request.allow_reexport,
            only_not_contacted=request.only_not_contacted,
            enforce_sales_action_rules=enforce_sales_action_rules,
            log_skips=False,
        )
        skip_reasons: dict[str, int] = {}
        for skipped in skipped_records:
            reason = str(skipped.get("reason") or "not exportable")
            skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
        return {
            "preview": build_export_preview_summary(candidate_records, selected_records, request.selected_run_id),
            "selected_lead_ids": [int(record.get("lead", {}).get("id") or 0) for record in selected_records],
            "candidate_count": len(candidate_records),
            "selected_count": len(selected_records),
            "skipped_count": len(skipped_records),
            "skipped_reasons": skip_reasons,
            "export_type": export_type,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/exports/generate")
def generate_export(request: GenerateExportRequest):
    local_guard = guard()
    exporter = ExportAgent(local_guard)
    export_type = (request.export_type or "sales_action_csv").strip().lower()
    try:
        if request.export_scope == "current_run_only" and not request.selected_run_id:
            raise ValueError("Select a run before using Export this run only.")
        if export_type == "sales_action_csv":
            path = exporter.export_sales_action(
                "csv",
                export_scope=request.export_scope,
                selected_run_id=request.selected_run_id,
                selected_lead_ids=request.selected_lead_ids,
                allow_reexport=request.allow_reexport,
                only_not_contacted=request.only_not_contacted,
                filename=request.filename,
            )
        elif export_type == "sales_action_docx":
            path = exporter.export_sales_action(
                "docx",
                export_scope=request.export_scope,
                selected_run_id=request.selected_run_id,
                selected_lead_ids=request.selected_lead_ids,
                allow_reexport=request.allow_reexport,
                only_not_contacted=request.only_not_contacted,
                filename=request.filename,
            )
        elif export_type == "internal_research_csv":
            path = exporter.export_internal_research(
                export_scope=request.export_scope,
                selected_run_id=request.selected_run_id,
                selected_lead_ids=request.selected_lead_ids,
                allow_reexport=request.allow_reexport,
                only_not_contacted=request.only_not_contacted,
                filename=request.filename,
            )
        elif export_type == "simple_sales_csv":
            path = exporter.export_simple_sales(
                "csv",
                export_scope=request.export_scope,
                selected_run_id=request.selected_run_id,
                selected_lead_ids=request.selected_lead_ids,
                allow_reexport=request.allow_reexport,
                only_not_contacted=request.only_not_contacted,
                filename=request.filename,
            )
        elif export_type == "simple_sales_docx":
            path = exporter.export_simple_sales(
                "docx",
                export_scope=request.export_scope,
                selected_run_id=request.selected_run_id,
                selected_lead_ids=request.selected_lead_ids,
                allow_reexport=request.allow_reexport,
                only_not_contacted=request.only_not_contacted,
                filename=request.filename,
            )
        else:
            raise ValueError("Unsupported export_type.")
        return {"path": str(path), "summary": exporter.last_export_summary}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/memory")
def memory_snapshot(request: MemoryRequest):
    local_guard = guard()
    filters = request.model_dump(exclude_none=True)
    return get_memory_snapshot(local_guard.conn, filters=filters)


@app.post("/memory/cooldown/clear")
def clear_cooldown(request: CooldownClearRequest):
    local_guard = guard()
    try:
        clear_memory_cooldown(local_guard.conn, request.memory_type, request.identifier)
        return {"status": "cleared", "memory_type": request.memory_type, "identifier": request.identifier}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/research/smart-web")
def smart_web_research(request: SmartResearchRequest):
    if not request.confirmed:
        raise HTTPException(status_code=400, detail="Human confirmation is required before web research.")
    if not request.city.strip():
        raise HTTPException(status_code=400, detail="City is required.")
    max_leads = max(1, min(50, request.max_leads))
    local_guard = guard()
    try:
        return SmartResearchAgent(local_guard).run(
            city=request.city.strip(),
            country=request.country.strip() or "Global",
            segment=request.segment.strip() or "luxury real estate developers",
            max_leads=max_leads,
            confirmed=True,
            audit_websites=request.audit_websites,
            enrich_public_contact=request.enrich_public_contact,
            research_decision_maker=request.research_decision_maker,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/research/global-lead-hunter")
def global_lead_hunter(request: GlobalLeadHunterRequest):
    if not request.confirmed:
        raise HTTPException(status_code=400, detail="Human confirmation is required before global lead research.")
    if not request.city.strip():
        raise HTTPException(status_code=400, detail="City is required.")
    target = ResearchTarget(**request.model_dump(exclude={"confirmed"}))
    target.max_leads = max(1, min(50, target.max_leads))
    target.max_search_queries = max(1, min(25, target.max_search_queries))
    target.max_pages_per_website = max(1, min(12, target.max_pages_per_website))
    local_guard = guard()
    try:
        return GlobalLeadHunterAgent(local_guard).run(target, confirmed=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/audit")
def audit_lead(lead_id: int, confirmed: bool = False):
    if not confirmed:
        raise HTTPException(status_code=400, detail="Human confirmation is required before website audit.")
    local_guard = guard()
    try:
        return WebsiteAuditAgent(local_guard).audit_lead(lead_id, confirmed=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/leads/{lead_id}/decision-maker")
def decision_maker_research(lead_id: int, confirmed: bool = False):
    if not confirmed:
        raise HTTPException(
            status_code=400,
            detail="Human confirmation is required before decision-maker research.",
        )
    local_guard = guard()
    try:
        return DecisionMakerAgent(local_guard).research_lead(lead_id, confirmed=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/review/{lead_id}/{decision}")
def review_lead(lead_id: int, decision: str, request: ReviewRequest):
    local_guard = guard()
    reviewer = HumanReviewAgent(local_guard)
    try:
        if decision == "approve":
            review_id = reviewer.approve(lead_id, request.notes)
        elif decision == "reject":
            review_id = reviewer.reject(lead_id, request.notes)
        elif decision == "needs_more_research":
            review_id = reviewer.needs_more_research(lead_id, request.notes)
        else:
            raise ValueError("Decision must be approve, reject, or needs_more_research.")
        return {"review_id": review_id}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/exports")
def export(request: ExportRequest):
    local_guard = guard()
    try:
        path = ExportAgent(local_guard).export_approved(request.format, lead_ids=request.lead_ids)
        return {"path": str(path)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/exports")
def export_history():
    local_guard = guard()
    return list_exports(local_guard.conn)


@app.get("/logs")
def logs(limit: int = 200):
    local_guard = guard()
    return list_logs(local_guard.conn, limit=limit)
