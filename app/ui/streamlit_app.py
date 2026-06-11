from __future__ import annotations

import sys
import html
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.export_agent import ExportAgent
from app.agents.country_research_planner import CountryResearchPlanner
from app.agents.decision_maker_agent import DecisionMakerAgent
from app.agents.global_lead_hunter_agent import GlobalLeadHunterAgent
from app.agents.review_agent import HumanReviewAgent
from app.agents.smart_research_agent import SmartResearchAgent
from app.agents.social_enrichment_agent import SocialEnrichmentAgent
from app.agents.source_discovery_agent import SourceDiscoveryAgent
from app.agents.website_audit_agent import WebsiteAuditAgent
from app.agents.workflow import ResearchWorkflow
from app.core.config import STRICT_TARGET_MATCH
from app.core.database import (
    create_research_run,
    get_leads_for_export,
    get_connection,
    get_full_lead_records,
    get_latest_research_run,
    get_lead,
    get_reusable_existing_lead_for_domain,
    get_research_run,
    get_run_progress,
    init_db,
    list_research_runs,
    list_search_tasks,
    list_exports,
    list_leads,
    list_logs,
    pause_run,
    resume_run,
    stop_run,
    update_lead_fields,
    update_search_task,
)
from app.core.location_presets import (
    NICHE_PRESETS,
    TARGET_TYPE_PRESETS,
    area_options,
    city_options,
    country_options,
)
from app.core.permissions import load_connectors, save_connectors
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadStatus
from app.models.global_research import ResearchTarget
from app.services.api_client import (
    api_brave_status,
    api_create_run,
    api_create_run_plan,
    api_export_preview,
    api_generate_export,
    api_pause_run,
    api_run_job,
    api_run_job_progress,
    api_review_action,
    api_review_queue,
    api_run_progress,
    api_run_results,
    api_run_summary,
    api_run_yield_report,
    api_start_run,
    api_stop_run,
    api_system_check,
    api_resume_run,
    backend_health,
)
from app.services.autonomous_research_runner import AutonomousResearchRunner
from app.services.brave_search_service import BraveSearchService
from app.services.discovery_health_service import get_discovery_source_health
from app.services.lead_yield_report_service import export_lead_yield_report, generate_lead_yield_report
from app.services.local_notification_service import build_run_completion_notice, send_local_run_notification
from app.services.memory_service import (
    clear_memory_cooldown,
    get_memory_snapshot,
    set_lead_archive_status,
    set_lead_do_not_export_status,
)
from app.services.operator_speed_service import (
    draft_builder_rows,
    eligible_batch_approval_records,
    review_hotkey_labels,
    tier_heatmap_summary,
)
from app.services.research_scheduler import ResearchScheduler
from app.services.run_visibility_service import (
    EXPORT_SCOPE_EXPLANATIONS,
    EXPORT_SCOPE_LABELS,
    RUN_RECORDS_HELP_TEXT,
    build_current_run_summary,
    build_export_preview_summary,
    build_run_saved_confirmation,
    candidate_records_for_export_scope,
    export_scope_includes_old_records,
    export_scope_includes_previously_exported,
    filter_records_by_run,
    resolve_run_selection,
)
from app.services.system_check_service import run_system_check
from app.ui.view_models import records_to_advanced_dataframe, records_to_dataframe


st.set_page_config(page_title="Sales Research Agent System", layout="wide")


THEME_CSS = """
<style>
    :root {
        --bg: #0b1016;
        --surface: #111923;
        --surface-soft: #182433;
        --surface-strong: #1f2d3d;
        --ink: #e8eef6;
        --muted: #9aa9ba;
        --line: #2a394b;
        --teal: #2dd4bf;
        --teal-dark: #14b8a6;
        --amber: #f59e0b;
        --green: #22c55e;
        --red: #f87171;
    }

    .stApp {
        background: var(--bg);
        color: var(--ink);
    }

    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1440px;
    }

    [data-testid="stSidebar"] {
        background: #080d13;
        border-right: 1px solid var(--line);
    }

    [data-testid="stSidebar"] * {
        color: var(--ink);
    }

    [data-testid="stSidebar"] .stAlert {
        background: rgba(45, 212, 191, 0.08);
        border: 1px solid rgba(45, 212, 191, 0.18);
        border-radius: 8px;
    }

    .app-shell-title {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
        padding: 1rem 1.2rem;
        margin-bottom: 1rem;
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 8px;
        box-shadow: 0 12px 28px rgba(0, 0, 0, 0.28);
    }

    .app-shell-title h1 {
        margin: 0;
        font-size: 1.65rem;
        line-height: 1.2;
        letter-spacing: 0;
        color: var(--ink);
    }

    h1 {
        font-size: 1.8rem !important;
        letter-spacing: 0 !important;
        color: var(--ink) !important;
        padding-bottom: 0.1rem !important;
    }

    .app-shell-title p {
        margin: 0.25rem 0 0;
        color: var(--muted);
        font-size: 0.94rem;
    }

    .app-badge {
        display: inline-flex;
        align-items: center;
        white-space: nowrap;
        border-radius: 999px;
        border: 1px solid rgba(45, 212, 191, 0.42);
        background: rgba(45, 212, 191, 0.12);
        color: #99f6e4;
        padding: 0.35rem 0.72rem;
        font-weight: 700;
        font-size: 0.8rem;
    }

    h2, h3 {
        color: var(--ink);
        letter-spacing: 0;
    }

    div[data-testid="stTabs"] button[role="tab"] {
        background: transparent;
        border-radius: 8px 8px 0 0;
        color: var(--muted);
        padding: 0.65rem 1rem;
        font-weight: 650;
    }

    div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
        color: #99f6e4;
        background: rgba(45, 212, 191, 0.12);
        border-bottom: 3px solid var(--teal);
    }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-color: var(--line) !important;
        border-radius: 8px !important;
        background: var(--surface);
        box-shadow: 0 8px 22px rgba(0, 0, 0, 0.22);
    }

    .stAlert {
        border-radius: 8px;
        border: 1px solid var(--line);
        background: var(--surface-soft);
        color: var(--ink);
    }

    .stAlert * {
        color: var(--ink);
    }

    .stButton > button,
    .stDownloadButton > button,
    div[data-testid="stFormSubmitButton"] > button {
        border-radius: 8px !important;
        border: 1px solid #334155 !important;
        background: #1e293b !important;
        color: #f8fafc !important;
        font-weight: 700 !important;
        min-height: 2.45rem;
        box-shadow: 0 8px 18px rgba(0, 0, 0, 0.16);
    }

    .stButton > button p,
    .stDownloadButton > button p,
    div[data-testid="stFormSubmitButton"] > button p {
        color: inherit !important;
        font-weight: inherit !important;
    }

    .stButton > button[kind="primary"],
    .stButton > button[data-testid="baseButton-primary"],
    div[data-testid="stFormSubmitButton"] > button[kind="primary"],
    div[data-testid="stFormSubmitButton"] > button[data-testid="baseButton-primary"] {
        border: 1px solid transparent !important;
        background: linear-gradient(135deg, #14b8a6, #06b6d4) !important;
        color: #021316 !important;
        box-shadow: 0 10px 24px rgba(6, 182, 212, 0.28);
    }

    .stButton > button:hover,
    .stDownloadButton > button:hover,
    div[data-testid="stFormSubmitButton"] > button:hover {
        background: #27364a !important;
        border-color: var(--teal) !important;
        color: #f8fafc !important;
    }

    .stButton > button[kind="primary"]:hover,
    .stButton > button[data-testid="baseButton-primary"]:hover,
    div[data-testid="stFormSubmitButton"] > button[kind="primary"]:hover,
    div[data-testid="stFormSubmitButton"] > button[data-testid="baseButton-primary"]:hover {
        background: linear-gradient(135deg, #2dd4bf, #22d3ee) !important;
        color: #021316 !important;
    }

    .stButton > button:disabled,
    .stDownloadButton > button:disabled {
        background: #263445 !important;
        border-color: #263445 !important;
        color: #718096 !important;
        box-shadow: none;
    }

    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div,
    div[data-baseweb="textarea"] > div,
    input,
    textarea {
        border-radius: 8px !important;
        border-color: var(--line) !important;
        background: #0f1721 !important;
        color: var(--ink) !important;
    }

    div[data-baseweb="select"] * {
        color: var(--ink) !important;
        background-color: transparent !important;
    }

    input::placeholder,
    textarea::placeholder {
        color: #6f8092 !important;
    }

    label,
    .stRadio p,
    .stCheckbox p {
        color: #cbd5e1 !important;
        font-weight: 650;
    }

    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        border-radius: 8px;
        border: 1px solid var(--line);
        overflow: hidden;
        background: var(--surface);
    }

    [data-testid="stDataFrame"] * {
        color: var(--ink);
    }

    .stCaption,
    small {
        color: var(--muted) !important;
    }

    code {
        color: #fbbf24;
        background: #1f2937;
        border-radius: 6px;
        padding: 0.08rem 0.32rem;
    }

    hr {
        border-color: var(--line);
    }

    div[data-testid="stMetric"] {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 8px;
        padding: 0.75rem;
    }

    div[data-testid="stMetric"] * {
        color: var(--ink) !important;
    }

    div[data-testid="stExpander"] {
        background: var(--surface);
        border: 1px solid var(--line);
        border-radius: 8px;
    }

    div[data-testid="stMarkdownContainer"],
    p,
    li,
    span {
        color: var(--ink);
    }

    .operator-hero,
    .operator-card,
    .metric-card,
    .info-card {
        background: linear-gradient(180deg, rgba(30, 41, 59, 0.94), rgba(17, 24, 39, 0.96));
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 1rem;
        min-height: 148px;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: flex-start;
        box-shadow: 0 12px 28px rgba(0, 0, 0, 0.26);
    }

    .operator-hero {
        padding: 1.25rem 1.35rem;
        margin-bottom: 1rem;
    }

    .operator-hero h1,
    .section-title {
        margin: 0;
        color: #f8fafc !important;
        letter-spacing: 0 !important;
    }

    .section-subtitle,
    .metric-subtitle {
        color: #94a3b8 !important;
        margin-top: 0.2rem;
        overflow: hidden;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow-wrap: anywhere;
    }

    .metric-title {
        color: #94a3b8 !important;
        font-size: 0.82rem;
        font-weight: 700;
        text-transform: uppercase;
    }

    .metric-value {
        color: #f8fafc !important;
        font-size: 1.65rem;
        font-weight: 800;
        line-height: 1.2;
        margin-top: 0.2rem;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .status-badge {
        display: inline-flex;
        align-self: flex-start;
        align-items: center;
        border-radius: 999px;
        padding: 0.22rem 0.58rem;
        font-weight: 800;
        font-size: 0.78rem;
        border: 1px solid #334155;
        color: #f8fafc;
        background: #1e293b;
    }

    .status-ready { border-color: rgba(34, 197, 94, 0.45); background: rgba(34, 197, 94, 0.13); color: #bbf7d0; }
    .status-warning { border-color: rgba(245, 158, 11, 0.48); background: rgba(245, 158, 11, 0.13); color: #fde68a; }
    .status-danger { border-color: rgba(239, 68, 68, 0.48); background: rgba(239, 68, 68, 0.13); color: #fecaca; }
    .status-info { border-color: rgba(6, 182, 212, 0.48); background: rgba(6, 182, 212, 0.13); color: #a5f3fc; }

    [data-testid="stSidebar"] {
        background: #0b1020;
    }

    [data-testid="stSidebar"] [role="radiogroup"] label {
        border-radius: 8px;
        padding: 0.35rem 0.45rem;
    }
</style>
"""


def inject_theme() -> None:
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def get_guard():
    conn = get_connection()
    init_db(conn)
    return SecurityGuard(conn=conn)


def _api_payload(response: dict, fallback=None, *, show_error: bool = True):
    if response.get("ok"):
        return response.get("payload")
    if show_error:
        st.error(f"Backend API error: {response.get('error') or 'Unknown error'}")
    return fallback


def render_permission(guard: SecurityGuard, connector_name: str, key_suffix: str = "default") -> bool:
    request = guard.build_permission_request(connector_name)
    with st.container(border=True):
        st.subheader("Safety Check")
        st.write(f"Source: **{request.display_name}**")
        st.write(f"Allowed method: {request.allowed_method}")
        st.write("Data collected: " + ", ".join(request.data_to_collect))
        st.info(request.compliance_notes)
        for warning in request.warnings:
            st.warning(warning)
        return st.checkbox(request.confirmation_prompt, key=f"confirm_{connector_name}_{key_suffix}")


def render_discovery_source_health(mode: str = "research") -> dict:
    health = get_discovery_source_health(mode=mode)
    with st.container(border=True):
        st.subheader("Discovery Source Health")
        col1, col2, col3 = st.columns(3)
        col1.metric("Active source", health["active_source"])
        col2.metric("Estimated quality", health["estimated_discovery_quality"])
        col3.metric("Available sources", len(health["available_sources"]))
        st.write("Available sources: " + ", ".join(health["available_sources"]))
        st.warning(health["warning_message"])
        st.info("Recommended action: " + health["recommended_action"])
    return health


def render_brave_usage_panel(guard: SecurityGuard, run_id: int | None = None, key_suffix: str = "default") -> dict:
    service = BraveSearchService(guard.conn)
    status = service.status(run_id=run_id)
    with st.container(border=True):
        st.subheader("Brave API Usage")
        col1, col2, col3 = st.columns(3)
        col1.metric("Brave enabled", "Yes" if status["brave_enabled"] else "No")
        col2.metric("Used today", f"{status['requests_used_today']} / {status['per_day_limit']}")
        col3.metric("Cost today", f"${status['estimated_cost_today']:.3f}")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Used this month", f"{status['requests_used_this_month']} / {status['monthly_hard_stop']}")
        col2.metric("Cost this month", f"${status['estimated_cost_this_month']:.2f} / ${status['monthly_budget_usd']:.2f}")
        col3.metric("Remaining budget", f"${status['remaining_monthly_budget_usd']:.2f}")
        col4.metric("Monthly remaining", status["remaining_monthly_requests"])
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Used in run", status["requests_used_in_run"])
        col2.metric("Run limit", status["per_run_limit"])
        col3.metric("Task limit", status["per_task_limit"])
        col4.metric("Daily remaining", status["remaining_daily_request_allowance"])
        st.caption(
            f"Monthly soft limit: {status['monthly_soft_limit']} requests. "
            f"Monthly hard stop: {status['monthly_hard_stop']} requests. "
            f"Configured monthly request limit: {status['monthly_request_limit']} requests."
        )
        if status["last_api_status"]:
            st.caption(
                f"Last status: {status['last_api_status']} "
                f"{status['last_http_status'] or ''} {status['last_api_error'] or ''}".strip()
            )
        estimate = service.pre_run_cost_estimate(run_id=run_id)
        if status["active"]:
            st.info(
                "This run may use up to "
                f"{estimate['max_requests_allowed_this_run']} Brave Search requests. "
                f"Estimated max cost: ${estimate['estimated_max_cost']:.2f}. "
                f"Used today: {estimate['requests_used_today']} / {estimate['configured_daily_limit']}."
            )
            if estimate["monthly_warning"]:
                if estimate["run_start_blocked"]:
                    st.error(estimate["monthly_warning"])
                else:
                    st.warning(estimate["monthly_warning"])
        else:
            st.warning(estimate["warning"])
        if st.button("Refresh Brave Usage", key=f"refresh_brave_usage_{key_suffix}_{run_id or 'none'}"):
            st.rerun()
    return status


def render_run_yield_report(guard: SecurityGuard, run_id: int) -> dict:
    report = _api_payload(api_run_yield_report(run_id), fallback=None, show_error=False)
    if not report:
        report = generate_lead_yield_report(guard.conn, run_id)
    st.subheader("Run Yield Report")
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Export-ready", report["export_ready_records"])
    col2.metric("Candidates", report["candidates_found"])
    col3.metric("Reviewed", report["total_items_reviewed"])
    col4.metric("Duplicates", report["duplicates_skipped"])
    col5.metric("Failures/timeouts", report["timeout_failure_count"])
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Avg export-ready/task", report["average_export_ready_records_per_task"])
    col2.metric("Avg verified/task", report["average_verified_records_per_task"])
    col3.metric("Rejected", report["rejected_records"])
    col4.metric("Exported", report["records_exported"])
    for line in report["quality_interpretation"]:
        st.info(line)
    st.write("**Recommended next action:** " + report["recommended_next_action"])
    col_best, col_worst = st.columns(2)
    with col_best:
        st.write("**Best performing task groups**")
        st.write(f"City/state: {report['top_performing_city_state']}")
        st.write(f"Target type: {report['top_performing_target_type']}")
        st.write(f"Query/task: {report['top_performing_query_task_label']}")
    with col_worst:
        st.write("**Worst performing task groups**")
        st.write(f"City/state: {report['worst_performing_city_state']}")
        st.write(f"Target type: {report['worst_performing_target_type']}")
        st.write(f"Query/task: {report['worst_performing_query_task_label']}")
    col_skip, col_export_skip = st.columns(2)
    with col_skip:
        st.write("**Skip reasons**")
        skip_rows = [{"reason": key, "count": value} for key, value in report["skip_count_by_reason"].items()]
        st.dataframe(pd.DataFrame(skip_rows), width="stretch", hide_index=True) if skip_rows else st.caption("No skip reasons recorded.")
    with col_export_skip:
        st.write("**Export skip reasons**")
        export_skip_rows = [{"reason": key, "count": value} for key, value in report["export_skip_count_by_reason"].items()]
        st.dataframe(pd.DataFrame(export_skip_rows), width="stretch", hide_index=True) if export_skip_rows else st.caption("No export skip reasons recorded.")
    col_csv, col_md = st.columns(2)
    with col_csv:
        if st.button("Export Yield CSV", key=f"export_yield_csv_{run_id}"):
            paths = export_lead_yield_report(report)
            st.success(f"Created {paths['csv']}")
    with col_md:
        if st.button("Export Yield Markdown", key=f"export_yield_md_{run_id}"):
            paths = export_lead_yield_report(report)
            st.success(f"Created {paths['md']}")
    return report


def render_run_selector(guard: SecurityGuard, key: str, *, include_all: bool = True) -> tuple[str, int | None]:
    current_run_id = st.session_state.get("current_run_id") or st.session_state.get("selected_run_id")
    modes = ["Current run", "Latest Run", "Specific Run ID"] if current_run_id else ["Latest Run", "Specific Run ID"]
    if include_all:
        modes.append("All Runs")
    session_mode = st.session_state.get(f"{key}_mode")
    index = modes.index(session_mode) if session_mode in modes else 0
    mode = st.selectbox("Run view", modes, index=index, key=f"{key}_mode")
    runs = list_research_runs(guard.conn, include_legacy=False, limit=200)
    specific_run_id = None
    if mode == "Current run":
        selected_run_id = int(current_run_id) if current_run_id else None
    elif mode == "Specific Run ID":
        if runs:
            options = {f"{run['run_id']} - {run['run_name']} ({run['status']})": int(run["run_id"]) for run in runs}
            label = st.selectbox("Specific Run ID", list(options.keys()), key=f"{key}_specific")
            specific_run_id = options[label]
        else:
            st.info("No research runs exist yet.")
        selected_run_id = resolve_run_selection(guard.conn, mode, specific_run_id)
    else:
        selected_run_id = resolve_run_selection(guard.conn, mode, specific_run_id)
    if selected_run_id:
        st.caption(f"Selected Run ID: {selected_run_id}")
    elif mode == "All Runs":
        st.caption("Showing records from all runs.")
    return mode, selected_run_id


def render_current_run_summary_panel(guard: SecurityGuard, run_id: int | None, key: str) -> dict:
    summary = {}
    if run_id:
        summary = _api_payload(api_run_summary(int(run_id)), fallback={}, show_error=False) or {}
    if not summary:
        summary = build_current_run_summary(guard.conn, run_id)
    with st.container(border=True):
        st.subheader("Current Run Summary")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Current Run ID", summary.get("run_id") or "None")
        col2.metric("Status", summary.get("status") or "")
        col3.metric("New Records Saved", summary.get("new_records_saved", 0))
        col4.metric("Export-Ready Records", summary.get("export_ready_records", 0))
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Existing Records Reused", summary.get("existing_records_reused", 0))
        col2.metric("Duplicate Records Skipped", summary.get("duplicate_records_skipped", 0))
        col3.metric("Rejected Records", summary.get("rejected_records", 0))
        col4.metric("Needs Review Records", summary.get("needs_review_records", 0))
        st.caption(
            f"Run Name: {summary.get('run_name') or ''} | Country: {summary.get('country') or ''} | "
            f"City: {summary.get('city') or ''} | Niche: {summary.get('niche') or ''} | "
            f"Target Type: {summary.get('target_type') or ''}"
        )
        st.caption(
            f"Started At: {summary.get('started_at') or ''} | Completed At: {summary.get('completed_at') or ''} | "
            f"Last Checkpoint Time: {summary.get('last_checkpoint_time') or ''}"
        )
        st.info(summary.get("note") or "Records from this run are saved in the local database and linked to this Run ID.")
    return summary


def render_where_records_go() -> None:
    st.caption(RUN_RECORDS_HELP_TEXT)


def _ui_text(value) -> str:
    return html.escape(str(value if value is not None else ""))


def status_badge(label: str, kind: str = "info") -> str:
    css_kind = {
        "ready": "ready",
        "success": "ready",
        "warning": "warning",
        "attention": "warning",
        "danger": "danger",
        "failed": "danger",
        "info": "info",
    }.get(kind, "info")
    return f'<span class="status-badge status-{css_kind}">{_ui_text(label)}</span>'


def metric_card(title: str, value, subtitle: str = "", status: str = "info") -> None:
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-title">{_ui_text(title)}</div>
            <div class="metric-value">{_ui_text(value)}</div>
            <div class="metric-subtitle">{_ui_text(subtitle)}</div>
            {status_badge(status.replace("_", " ").title(), "ready" if status in {"ready", "success"} else "warning" if status in {"warning", "attention"} else "info")}
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_header(title: str, subtitle: str = "") -> None:
    st.markdown(
        f"""
        <div style="margin: 1.15rem 0 0.7rem;">
            <h2 class="section-title">{_ui_text(title)}</h2>
            <div class="section-subtitle">{_ui_text(subtitle)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def info_card(title: str, body: str, kind: str = "info") -> None:
    st.markdown(
        f"""
        <div class="info-card">
            <div style="display:flex; justify-content:space-between; gap:1rem; align-items:center;">
                <strong>{_ui_text(title)}</strong>{status_badge(kind.replace("_", " ").title(), kind)}
            </div>
            <div class="section-subtitle" style="margin-top:0.45rem;">{_ui_text(body)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def lead_usefulness_badge(value: str) -> str:
    label = str(value or "Review before contact")
    kind = "ready" if label == "Ready to contact" else "warning" if label in {"Review before contact", "Save for later"} else "danger"
    return status_badge(label, kind)


def cost_estimate_card(requests: int, cost: float) -> None:
    metric_card("Estimated Cost", f"${float(cost or 0):.2f}", f"Up to {int(requests or 0)} Brave requests", "info")


def render_tier_heatmap(records: list[dict]) -> None:
    summary = tier_heatmap_summary(records)
    labels = [
        ("Tier 1", "Contact first", "ready"),
        ("Tier 2", "Good review", "info"),
        ("Needs Review", "Operator queue", "warning"),
        ("Export Ready", "Fresh qualified", "ready"),
        ("Rejected", "Filtered out", "danger"),
    ]
    cols = st.columns(len(labels))
    for column, (label, subtitle, status) in zip(cols, labels):
        with column:
            metric_card(label, summary.get(label, 0), subtitle, status)


def _run_feedback_payload(guard: SecurityGuard, run_id: int) -> dict:
    summary = _api_payload(api_run_summary(int(run_id)), fallback=None, show_error=False) or build_current_run_summary(guard.conn, run_id)
    report = _api_payload(api_run_yield_report(int(run_id)), fallback=None, show_error=False)
    if not report:
        try:
            report = generate_lead_yield_report(guard.conn, run_id)
        except Exception:
            report = {}
    brave = _brave_status(guard, run_id)
    return {"summary": summary, "report": report or {}, "brave": brave or {}}


def _run_outcome_label(report: dict, summary: dict) -> tuple[str, str]:
    interpretations = " ".join(str(item) for item in report.get("quality_interpretation") or [])
    export_ready = int(report.get("export_ready_records") or summary.get("export_ready_records") or 0)
    needs_review = int(report.get("needs_review_records") or summary.get("needs_review_records") or 0)
    rejected = int(report.get("rejected_records") or summary.get("rejected_records") or 0)
    if "Target reached." in interpretations:
        return "Target reached", "ready"
    if export_ready > 0 or needs_review > 0:
        return "Usable records found", "ready"
    if "Run reliability needs review" in interpretations:
        return "Needs attention", "warning"
    if rejected > 0 or "quality gates rejected" in interpretations.lower():
        return "Quality filters did their job", "warning"
    return "Review run quality", "info"


def render_run_completion_panel(
    guard: SecurityGuard,
    run_id: int | None,
    *,
    title: str = "Run Complete",
    compact: bool = False,
    show_saved_note: bool = True,
) -> dict:
    if not run_id:
        return {}
    data = _run_feedback_payload(guard, int(run_id))
    summary = data["summary"]
    report = data["report"]
    brave = data["brave"]
    outcome, kind = _run_outcome_label(report, summary)
    records_saved = int(summary.get("records_saved") or report.get("new_records_created") or 0)
    export_ready = int(report.get("export_ready_records") or summary.get("export_ready_records") or 0)
    needs_review = int(report.get("needs_review_records") or summary.get("needs_review_records") or 0)
    rejected = int(report.get("rejected_records") or summary.get("rejected_records") or 0)
    reused = int(summary.get("existing_records_reused") or report.get("existing_records_updated") or 0)
    duplicates = int(summary.get("duplicate_records_skipped") or report.get("duplicates_skipped") or 0)
    candidates = int(report.get("candidates_found") or 0)
    brave_requests = int(brave.get("requests_used_in_run") or 0)
    brave_cost = float(brave.get("estimated_cost_in_run") or 0)
    next_action = str(report.get("recommended_next_action") or RUN_SAVED_NEXT_ACTION)
    usable_leads = export_ready + needs_review

    with st.container(border=True):
        st.markdown(
            f"""
            <div style="display:flex; justify-content:space-between; gap:1rem; align-items:center; margin-bottom:0.6rem;">
                <div>
                    <h3 style="margin:0; color:#f8fafc;">{_ui_text(title)}</h3>
                    <div class="section-subtitle">Run ID {_ui_text(run_id)} · {_ui_text(summary.get("country") or "")} {_ui_text(summary.get("city") or "")}</div>
                </div>
                {status_badge(outcome, kind)}
            </div>
            """,
            unsafe_allow_html=True,
        )
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Records Saved", records_saved)
        c2.metric("Ready / Review", f"{export_ready} / {needs_review}")
        c3.metric("Rejected", rejected)
        c4.metric("Brave Cost", f"${brave_cost:.2f}")
        if not compact:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Leads Found", candidates)
            c2.metric("Existing Reused", reused)
            c3.metric("Duplicates Skipped", duplicates)
            c4.metric("Brave Requests", brave_requests)
            st.caption(f"Usable leads: {usable_leads}. Review-ready plus export-ready records are counted here.")
        st.info("Recommended next action: " + next_action)
        if show_saved_note:
            st.caption(f"Records saved locally under Run ID {run_id}. Open Review Leads to approve useful records, then Export using 'Export this run only'.")
        interpretations = [str(item) for item in report.get("quality_interpretation") or [] if str(item).strip()]
        if interpretations and not compact:
            with st.expander("Why this run worked or failed", expanded=False):
                for item in interpretations:
                    st.write("- " + item)
    return data


def notify_run_completion(run_id: int, report: dict | None = None) -> None:
    key = f"run_completion_toast_{run_id}"
    if st.session_state.get(key):
        return
    status = str((get_research_run(get_guard().conn, int(run_id)) or {}).get("status") or "completed")
    notice = build_run_completion_notice(int(run_id), report, status=status)
    if hasattr(st, "toast"):
        st.toast(notice["message"])
    st.session_state[f"run_completion_notice_{run_id}"] = send_local_run_notification(
        int(run_id),
        report,
        status=status,
        play_sound=True,
    )
    st.session_state[key] = True


def maybe_show_run_end_summary(guard: SecurityGuard) -> None:
    run_id = st.session_state.get("current_run_id") or st.session_state.get("last_completed_run_id")
    if not run_id:
        return
    run = get_research_run(guard.conn, int(run_id)) or {}
    if run.get("status") not in {"completed", "stopped_by_user", "failed", "paused"}:
        return
    ack_key = f"run_end_summary_ack_{run_id}_{run.get('status')}"
    if st.session_state.get(ack_key):
        return
    data = render_run_completion_panel(guard, int(run_id), title="Run Finished - What Happened", compact=False)
    notify_run_completion(int(run_id), data.get("report", {}))
    c1, c2, c3 = st.columns(3)
    if c1.button("Review this run", use_container_width=True, key=f"run_end_review_{run_id}"):
        st.session_state["selected_run_id"] = int(run_id)
        st.session_state["review_scope"] = "Current run"
        st.session_state["operator_nav_redirect"] = "Review Leads"
        st.rerun()
    if c2.button("Export this run", type="primary", use_container_width=True, key=f"run_end_export_{run_id}"):
        st.session_state["selected_run_id"] = int(run_id)
        st.session_state["export_scope"] = "current_run_only"
        st.session_state["operator_nav_redirect"] = "Export"
        st.rerun()
    if c3.button("Dismiss summary", use_container_width=True, key=f"run_end_dismiss_{run_id}"):
        st.session_state[ack_key] = True
        st.rerun()


def render_live_progress_poll(run_id: int, interval_seconds: int = 5) -> None:
    st.caption(f"Live progress polling is on. This page refreshes about every {interval_seconds} seconds while Run ID {run_id} is active.")
    components.html(
        f"""
        <script>
        window.setTimeout(function() {{
            window.parent.location.reload();
        }}, {int(interval_seconds) * 1000});
        </script>
        """,
        height=0,
    )


FIND_RESULTS_COLUMNS = [
    "Company",
    "Website",
    "Location",
    "Business Type",
    "Contact Method",
    "Contact Details",
    "Why This Is A Good Lead",
    "What To Check",
    "Lead Usefulness",
    "Status",
]


def _is_true(value) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "YES"}


def _lead_is_active_canonical(lead: dict) -> bool:
    if not lead:
        return False
    if _is_true(lead.get("is_archived")):
        return False
    if lead.get("export_status") in {"archived", "do_not_export"}:
        return False
    if lead.get("is_duplicate_of"):
        return False
    return True


def _lead_reactivated_hot(lead: dict) -> bool:
    return _is_true(lead.get("reactivated_hot"))


def _lead_needs_review(lead: dict) -> bool:
    if not _lead_is_active_canonical(lead):
        return False
    if lead.get("export_status") == "exported":
        return False
    if lead.get("manual_review_status") in {"approved", "rejected", "save_for_later", "do_not_export"}:
        return False
    return lead.get("status") == LeadStatus.NEEDS_REVIEW.value


def _lead_is_approved_export_candidate(lead: dict) -> bool:
    if not _lead_is_active_canonical(lead):
        return False
    if lead.get("status") != LeadStatus.APPROVED.value:
        return False
    return lead.get("export_status") != "exported"


def _lead_is_rejected_or_skipped(lead: dict) -> bool:
    if not lead:
        return True
    return (
        lead.get("status") == LeadStatus.REJECTED.value
        or _is_true(lead.get("is_archived"))
        or lead.get("export_status") in {"archived", "do_not_export"}
        or bool(lead.get("is_duplicate_of"))
    )


def _lead_plain_status(lead: dict, selected_run_id: int | None = None, result_status: str | None = None) -> str:
    if _lead_reactivated_hot(lead):
        return "🔥 Reactivated Hot"
    if result_status in {"existing_record_reused", "existing_lead_reused", "reused_existing_lead"}:
        return "Existing record reused"
    if _is_true(lead.get("is_archived")) or lead.get("export_status") == "archived":
        return "Archived"
    if lead.get("export_status") == "do_not_export":
        return "Do not export"
    if lead.get("is_duplicate_of"):
        return "Duplicate merged"
    if lead.get("status") == LeadStatus.APPROVED.value:
        return "Approved / ready to export"
    if lead.get("status") == LeadStatus.NEEDS_REVIEW.value:
        return "Needs review"
    if lead.get("status") == LeadStatus.REJECTED.value:
        return "Rejected/skipped"
    if lead.get("export_status") == "exported":
        return "Already exported"
    return freshness_label(lead, selected_run_id=selected_run_id, result_status=result_status)


def _plain_results_dataframe(records: list[dict], selected_run_id: int | None = None) -> pd.DataFrame:
    df = records_to_dataframe(records, selected_run_id=selected_run_id)
    if df.empty:
        return pd.DataFrame(columns=FIND_RESULTS_COLUMNS)
    if "What To Check Before Contacting" in df.columns:
        df = df.rename(columns={"What To Check Before Contacting": "What To Check"})
    statuses = [
        _lead_plain_status(record.get("lead", {}), selected_run_id=selected_run_id, result_status=record.get("result_status"))
        for record in records
    ]
    df["Status"] = statuses
    for column in FIND_RESULTS_COLUMNS:
        if column not in df.columns:
            df[column] = ""
    return df[FIND_RESULTS_COLUMNS]


def _ready_review_records(records: list[dict], selected_run_id: int | None = None) -> list[dict]:
    if not records:
        return []
    plain = records_to_dataframe(records, selected_run_id=selected_run_id)
    ready_ids = {
        int(row.get("Lead ID") or records[index].get("lead", {}).get("id") or 0)
        for index, row in plain.iterrows()
        if str(row.get("Lead Usefulness") or "") == "Ready to contact"
    }
    return [
        record
        for record in records
        if int(record.get("lead", {}).get("id") or 0) in ready_ids and _lead_needs_review(record.get("lead", {}))
    ]


def _lead_option_label(record: dict) -> str:
    lead = record.get("lead", {})
    lead_id = int(lead.get("id") or 0)
    company = lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "Unnamed record"
    method = lead.get("best_contact_path_type") or lead.get("contact_path_type") or "contact"
    return f"{lead_id} - {company} ({method})"


def render_copy_message_button(message: str, key: str) -> None:
    text = str(message or "").strip()
    if not text:
        st.caption("No suggested message available.")
        return
    button_id = html.escape(f"copy_message_{key}")
    payload = json.dumps(text)
    components.html(
        f"""
        <button id="{button_id}" style="
            width: 100%;
            border: 1px solid #14B8A6;
            border-radius: 8px;
            background: linear-gradient(135deg, #14B8A6, #06B6D4);
            color: #061018;
            font-weight: 700;
            padding: 0.7rem 0.9rem;
            cursor: pointer;
        ">Copy Message</button>
        <script>
        const button = document.getElementById("{button_id}");
        button.addEventListener("click", async () => {{
            try {{
                await navigator.clipboard.writeText({payload});
                button.textContent = "Copied";
            }} catch (error) {{
                button.textContent = "Select message text to copy";
            }}
        }});
        </script>
        """,
        height=52,
    )


def render_meta_ad_check_result(record: dict) -> None:
    evidence_rows = record.get("evidence") or []
    meta_rows = [
        row
        for row in evidence_rows
        if row.get("evidence_type") == "meta_ad_check" or row.get("field_name") == "meta_ad_check"
    ]
    if not meta_rows:
        return
    latest = meta_rows[0]
    raw_value = latest.get("value") or "{}"
    try:
        parsed = json.loads(raw_value) if isinstance(raw_value, str) else raw_value
    except json.JSONDecodeError:
        parsed = {}
    active = bool(parsed.get("active_ads_found"))
    label = "✅ Active Meta Ads Found" if active else "— No active ads detected"
    estimate = parsed.get("ad_count_estimate") or "unknown"
    source_url = str(latest.get("source_url") or "")
    st.write(f"**Meta Ad Library:** {label} · estimate: {estimate}")
    if source_url:
        st.markdown(f"[Open Meta Ad Library check]({source_url})")


def _filter_find_results(guard: SecurityGuard, records: list[dict], selected_filter: str, selected_run_id: int | None) -> list[dict]:
    if selected_filter == "Needs review":
        return [record for record in records if _lead_needs_review(record.get("lead", {}))]
    if selected_filter == "Ready to export":
        export_ids = {
            int(record.get("lead", {}).get("id") or 0)
            for record in get_leads_for_export(guard.conn, export_scope="current_run_only", selected_run_id=selected_run_id)
        }
        return [record for record in records if int(record.get("lead", {}).get("id") or 0) in export_ids]
    if selected_filter == "Rejected/skipped":
        return [record for record in records if _lead_is_rejected_or_skipped(record.get("lead", {}))]
    if selected_filter == "Existing reused":
        return [
            record
            for record in records
            if _lead_plain_status(record.get("lead", {}), selected_run_id, record.get("result_status")) == "Existing record reused"
        ]
    return records


def _latest_run_id(guard: SecurityGuard) -> int | None:
    latest = get_latest_research_run(guard.conn, include_legacy=False)
    return int(latest["run_id"]) if latest else None


def _latest_recent_running_run_with_records(guard: SecurityGuard) -> int | None:
    latest = get_latest_research_run(guard.conn, include_legacy=False)
    if not latest or latest.get("status") != "running":
        return None
    run_id = int(latest["run_id"])
    summary = build_current_run_summary(guard.conn, run_id)
    if int(summary.get("records_saved") or 0) <= 0:
        return None
    started_at = str(latest.get("started_at") or "")
    max_runtime = float(latest.get("max_runtime_minutes") or 10)
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        elapsed_minutes = (datetime.now(timezone.utc) - started.astimezone(timezone.utc)).total_seconds() / 60
        if elapsed_minutes > max_runtime + max(5, max_runtime * 0.5):
            return None
    except ValueError:
        pass
    return run_id


def _brave_status(guard: SecurityGuard, run_id: int | None = None) -> dict:
    api_status = _api_payload(api_brave_status(run_id), fallback=None, show_error=False)
    if api_status:
        return api_status
    try:
        return BraveSearchService(guard.conn).status(run_id=run_id)
    except Exception as exc:
        return {"brave_enabled": False, "error": str(exc), "requests_used_today": 0, "estimated_cost_today": 0.0}


def _dashboard_counts(guard: SecurityGuard, run_id: int | None) -> dict:
    summary = build_current_run_summary(guard.conn, run_id)
    try:
        export_ready = len(get_leads_for_export(guard.conn, export_scope="current_run_only", selected_run_id=run_id))
    except Exception:
        export_ready = 0
    exports = list_exports(guard.conn)
    return {
        "summary": summary,
        "export_ready": export_ready,
        "last_export": exports[0]["file_path"] if exports else "No export yet",
    }


def render_operator_sidebar(guard: SecurityGuard) -> str:
    with st.sidebar:
        st.markdown("### Sales Research")
        st.caption("Local public-business lead research")
        pages = ["Dashboard", "Find Leads", "Review Leads", "Draft Builder", "Export", "Runs", "Memory", "Settings"]
        redirect = st.session_state.pop("operator_nav_redirect", None)
        if redirect in pages:
            st.session_state["operator_nav"] = redirect
        page = st.radio(
            "Navigation",
            pages,
            key="operator_nav",
            label_visibility="collapsed",
        )
        st.divider()
        health = backend_health()
        st.caption("Backend")
        st.markdown(status_badge("Connected" if health["ok"] else "Offline", "ready" if health["ok"] else "danger"), unsafe_allow_html=True)
        latest = _latest_run_id(guard)
        st.caption(f"Latest Run: {latest or 'None'}")
        st.caption("All outreach is manual. No messages are sent by this app.")
    return page


def render_dashboard_page(guard: SecurityGuard) -> None:
    st.title("Sales Research Agent System")
    st.caption("A dark, local operator dashboard for finding, reviewing, and exporting sales-ready real estate business records.")
    latest_run_id = _latest_run_id(guard)
    counts = _dashboard_counts(guard, latest_run_id)
    summary = counts["summary"]
    brave = _brave_status(guard, latest_run_id)

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        metric_card("Latest Run", summary.get("run_id") or "None", summary.get("status") or "No run selected", "info")
    with col2:
        metric_card("Leads Found", summary.get("records_saved", 0), "Saved in local SQLite", "success")
    with col3:
        metric_card("Ready To Review", summary.get("needs_review_records", 0), "Needs action", "warning")
    with col4:
        metric_card("Ready To Export", counts["export_ready"], "Fresh qualified records", "success")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        metric_card("Brave Used Today", brave.get("requests_used_today", 0), f"${float(brave.get('estimated_cost_today') or 0):.2f}", "info")
    with col2:
        metric_card("Duplicate Skips", summary.get("duplicate_records_skipped", 0), "Saved budget", "info")
    with col3:
        metric_card("Rejected", summary.get("rejected_records", 0), "Filtered out", "warning")
    with col4:
        last_export = counts["last_export"]
        last_export_name = Path(str(last_export)).name if last_export != "No export yet" else "No export yet"
        metric_card("Last Export", "Available" if last_export != "No export yet" else "None", last_export_name, "info")

    if latest_run_id and summary.get("status") in {"completed", "stopped_by_user", "failed"}:
        section_header("Latest Run Outcome", "See whether the last run produced useful records and what to do next.")
        render_run_completion_panel(guard, latest_run_id, title="Latest Run Summary", compact=True)

    section_header("Lead Tier Heatmap", "Fast view of review priority and export readiness.")
    heatmap_records = filter_records_by_run(get_full_lead_records(guard.conn), latest_run_id) if latest_run_id else []
    render_tier_heatmap(heatmap_records)

    section_header("Next Action", "Use the main workflow below. Advanced data is hidden unless you open it.")
    c1, c2, c3, c4, c5 = st.columns(5)
    if c1.button("Start New Lead Run", type="primary", use_container_width=True):
        st.session_state.pop("find_show_results_run_id", None)
        st.session_state["operator_nav_redirect"] = "Find Leads"
        st.rerun()
    if c2.button("Review Leads", use_container_width=True):
        st.session_state["operator_nav_redirect"] = "Review Leads"
        st.rerun()
    if c3.button("Export Sales File", use_container_width=True):
        st.session_state["operator_nav_redirect"] = "Export"
        st.rerun()
    if c4.button("View Memory", use_container_width=True):
        st.session_state["operator_nav_redirect"] = "Memory"
        st.rerun()
    if c5.button("Draft Builder", use_container_width=True):
        st.session_state["operator_nav_redirect"] = "Draft Builder"
        st.rerun()

    section_header("System Check", "Quick readiness check before a live run.")
    if st.button("Run System Check", use_container_width=True):
        result = _api_payload(api_system_check(), fallback=None)
        st.session_state["system_check_result"] = result or run_system_check(guard.conn)
    result = st.session_state.get("system_check_result")
    if result:
        kind = "ready" if result["status"] == "Ready" else "warning" if result["status"] == "Needs attention" else "danger"
        info_card("System Check Result", result["status"], kind)
        visible = [{"Check": item["label"], "Result": item["status"].replace("_", " ").title(), "Message": item["message"]} for item in result["checks"]]
        st.dataframe(pd.DataFrame(visible), width="stretch", hide_index=True)
        with st.expander("Show technical details", expanded=False):
            st.json(result, expanded=False)


def render_find_leads_results(guard: SecurityGuard, run_id: int | None) -> None:
    if not run_id:
        st.info("No current run selected yet. Start a lead run to see results here.")
        return

    result_payload = _api_payload(api_run_results(int(run_id), result_filter="all"), fallback=None, show_error=False)
    records = list(result_payload.get("records", [])) if result_payload else filter_records_by_run(get_full_lead_records(guard.conn), run_id)
    summary = _api_payload(api_run_summary(int(run_id)), fallback=None, show_error=False) or build_current_run_summary(guard.conn, run_id)
    preview_payload = _api_payload(
        api_export_preview(export_scope="current_run_only", selected_run_id=int(run_id)),
        fallback={},
        show_error=False,
    )
    export_ready_count = int(preview_payload.get("selected_count") or 0) if preview_payload else 0

    section_header("Results from this run", f"These records were saved locally under Run ID {run_id}.")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total results", len(records))
    c2.metric("New records", summary.get("new_records_saved", 0))
    c3.metric("Existing reused", summary.get("existing_records_reused", 0))
    c4.metric("Needs review", sum(1 for record in records if _lead_needs_review(record.get("lead", {}))))
    c5.metric("Ready to export", export_ready_count)
    c6.metric("Rejected/skipped", sum(1 for record in records if _lead_is_rejected_or_skipped(record.get("lead", {}))))

    if not records:
        st.info("No results found for this run. Try increasing runtime, changing city, or increasing Brave request limit.")
        return
    if summary.get("new_records_saved", 0) == 0 and summary.get("existing_records_reused", 0) > 0:
        st.info("No brand-new records, but existing records were reused from memory.")

    result_filter = st.selectbox(
        "Results filter",
        ["All results from this run", "Needs review", "Ready to export", "Rejected/skipped", "Existing reused"],
        key=f"find_results_filter_{run_id}",
    )
    api_filter = {
        "All results from this run": "all",
        "Needs review": "needs_review",
        "Ready to export": "ready_to_export",
        "Rejected/skipped": "rejected_skipped",
        "Existing reused": "existing_reused",
    }.get(result_filter, "all")
    filtered_payload = _api_payload(api_run_results(int(run_id), result_filter=api_filter), fallback=None, show_error=False)
    filtered_records = list(filtered_payload.get("records", [])) if filtered_payload else _filter_find_results(guard, records, result_filter, run_id)
    if filtered_records:
        st.dataframe(_plain_results_dataframe(filtered_records, selected_run_id=run_id), width="stretch", hide_index=True)
    else:
        st.info("No records match this filter.")

    c1, c2, c3 = st.columns(3)
    if c1.button("Go to Review These Leads", type="primary", use_container_width=True, key=f"find_go_review_{run_id}"):
        st.session_state["current_run_id"] = run_id
        st.session_state["selected_run_id"] = run_id
        st.session_state["review_scope"] = "Current run"
        st.session_state["operator_nav_redirect"] = "Review Leads"
        st.rerun()
    if c2.button("Export This Run", use_container_width=True, key=f"find_go_export_{run_id}"):
        st.session_state["current_run_id"] = run_id
        st.session_state["selected_run_id"] = run_id
        st.session_state["export_scope"] = "current_run_only"
        st.session_state["operator_nav_redirect"] = "Export"
        st.info("Go to Export tab. It is already set to Export this run only.")
        st.rerun()
    if c3.button("Start Another Search", use_container_width=True, key=f"find_start_another_{run_id}"):
        st.session_state.pop("find_show_results_run_id", None)
        st.rerun()


def render_find_leads_page(guard: SecurityGuard) -> None:
    st.title("Find Leads")
    st.caption("Start small. Recommended: 10 leads, 20 Brave requests, 10 minutes.")
    brave = _brave_status(guard)

    section_header("Step 1: Choose Market", "Pick the market and business type you want.")
    c1, c2, c3, c4 = st.columns(4)
    countries = country_options()
    default_country = "United Arab Emirates" if "United Arab Emirates" in countries else countries[0]
    if st.session_state.get("find_country") not in countries:
        st.session_state["find_country"] = default_country
    country = c1.selectbox(
        "Country",
        countries,
        index=countries.index(st.session_state["find_country"]),
        key="find_country",
    )

    cities_for_country = city_options(country)
    city_choices = ["Any city"] + cities_for_country
    if country == "United Arab Emirates" and "Dubai" in city_choices:
        default_city = "Dubai"
    elif cities_for_country:
        default_city = cities_for_country[0]
    else:
        default_city = "Any city"
    if st.session_state.get("find_city_country") != country:
        st.session_state["find_city"] = default_city
        st.session_state["find_city_country"] = country
    elif st.session_state.get("find_city") not in city_choices:
        st.session_state["find_city"] = default_city
    city = c2.selectbox("City", city_choices, key="find_city")

    if st.session_state.get("find_niche") not in NICHE_PRESETS:
        st.session_state["find_niche"] = NICHE_PRESETS[0]
    niche = c3.selectbox("Niche", NICHE_PRESETS, key="find_niche")

    if st.session_state.get("find_target_type") not in TARGET_TYPE_PRESETS:
        st.session_state["find_target_type"] = TARGET_TYPE_PRESETS[0]
    target_type = c4.selectbox("Target Type", TARGET_TYPE_PRESETS, key="find_target_type")

    section_header("Step 2: Set Limits", "Keep the first run small, then scale after reviewing quality.")
    c1, c2, c3 = st.columns(3)
    target_leads = c1.number_input("Target Leads", min_value=1, max_value=100, value=10, step=1, key="find_target_leads")
    max_brave_requests = c2.number_input("Max Brave Requests", min_value=1, max_value=100, value=20, step=1, key="find_max_brave_requests")
    max_runtime_minutes = c3.number_input("Max Runtime", min_value=1, max_value=180, value=10, step=5, key="find_max_runtime")
    st.caption(
        f"This run may use up to {int(max_brave_requests)} Brave requests, estimated cost "
        f"${int(max_brave_requests) * float(brave.get('cost_per_request') or 0.005):.2f}."
    )

    with st.expander("Advanced settings", expanded=False):
        a1, a2, a3, a4 = st.columns(4)
        high_ticket_mode = a1.toggle("High-ticket mode", value=True, key="find_high_ticket")
        research_depth = a2.selectbox("Research depth", ["fast", "deep"], index=1, key="find_research_depth")
        max_tasks = a3.number_input("Max tasks", min_value=1, max_value=300, value=20, step=1, key="find_max_tasks")
        max_items = a4.number_input("Max candidates/items", min_value=10, max_value=2000, value=150, step=10, key="find_max_items")
        a1, a2, a3 = st.columns(3)
        task_delay = a1.number_input("Task delay", min_value=0.0, max_value=30.0, value=5.0, step=0.5, key="find_task_delay")
        item_delay = a2.number_input("Item delay", min_value=0.0, max_value=30.0, value=2.0, step=0.5, key="find_item_delay")
        strict_target = a3.toggle("Strict target match", value=STRICT_TARGET_MATCH, key="find_strict_target")
    st.caption(f"Advanced limits selected: {int(max_tasks)} tasks, {int(max_items)} candidates/items.")

    start = st.button("Start Lead Run", type="primary", use_container_width=True)

    if start:
        try:
            run_payload = {
                "run_name": f"{country} {city if city != 'Any city' else 'country'} {target_type} run",
                "country": country,
                "city": "" if city == "Any city" else city,
                "niche": niche,
                "target_type": target_type,
                "high_ticket_mode": high_ticket_mode,
                "research_depth": research_depth,
                "target_verified_leads": int(target_leads),
                "max_search_queries": int(max_brave_requests),
                "max_pages_total": int(max_items),
                "max_runtime_minutes": float(max_runtime_minutes),
                "max_tasks_per_run": int(max_tasks),
                "max_items_per_run": int(max_items),
                "delay_between_tasks_seconds": float(task_delay),
                "delay_between_items_seconds": float(item_delay),
                "status": "created",
                "notes": "Created from Streamlit Find Leads through FastAPI control layer.",
            }
            with st.spinner("Creating run and search plan through backend API..."):
                created = _api_payload(api_create_run(run_payload), fallback=None)
                if not created:
                    return
                run_id = int(created.get("run_id") or 0)
                planned = _api_payload(api_create_run_plan(run_id, {}), fallback=None)
                if not planned:
                    return
            with st.spinner("Starting background public lead research through backend API..."):
                result = _api_payload(api_start_run(run_id, confirmed=True), fallback=None)
                if not result:
                    return
            if run_id:
                st.session_state["selected_run_id"] = run_id
                st.session_state["current_run_id"] = run_id
                st.session_state["find_show_results_run_id"] = run_id
                st.session_state["active_run_job_id"] = result.get("job", {}).get("job_id", "")
            summary = result.get("summary", {}) if isinstance(result, dict) else {}
            job = result.get("job", {}) if isinstance(result, dict) else {}
            st.success(
                f"Run {run_id} started in the background. "
                f"{summary.get('records_saved', 0)} records are currently saved for review/export."
            )
            if job.get("already_running"):
                st.info("This run was already active. Showing the existing background job progress below.")
            render_current_run_summary_panel(guard, run_id, "operator_find_saved")
        except Exception as exc:
            st.error(f"Lead run failed: {exc}")

    results_run_id = st.session_state.get("find_show_results_run_id") or _latest_recent_running_run_with_records(guard)
    if results_run_id:
        run = get_research_run(guard.conn, int(results_run_id)) or {}
        if run.get("status") == "running":
            st.info("This run is still in progress. Showing saved partial results as they arrive.")
            render_live_progress_poll(int(results_run_id))
        elif run.get("status") in {"completed", "stopped_by_user", "failed"}:
            st.session_state["last_completed_run_id"] = int(results_run_id)
            render_run_completion_panel(guard, int(results_run_id), title="Run Outcome")
        render_find_leads_results(guard, int(results_run_id))
        section_header("Run Monitor", "Latest saved progress.")
        render_run_monitor_cards(guard, int(results_run_id))
    else:
        latest_run_id = _latest_run_id(guard)
        info_card(
            "No active search on this page yet",
            "Start a new lead run above. Saved records from older runs stay available in Review, Export, Runs, and Memory.",
            "info",
        )
        if latest_run_id:
            c1, c2 = st.columns(2)
            if c1.button("View latest saved run results", use_container_width=True):
                st.session_state["find_show_results_run_id"] = latest_run_id
                st.session_state["selected_run_id"] = latest_run_id
                st.rerun()
            if c2.button("Go to Review Leads", use_container_width=True):
                st.session_state["selected_run_id"] = latest_run_id
                st.session_state["review_scope"] = "Latest run"
                st.session_state["operator_nav_redirect"] = "Review Leads"
                st.rerun()


def render_run_monitor_cards(guard: SecurityGuard, run_id: int) -> None:
    job_payload = _api_payload(api_run_job_progress(int(run_id)), fallback=None, show_error=False) or {}
    job = job_payload.get("job", {}) if isinstance(job_payload, dict) else {}
    progress = (
        job_payload.get("progress")
        if isinstance(job_payload, dict) and job_payload.get("progress")
        else _api_payload(api_run_progress(int(run_id)), fallback=None, show_error=False)
    ) or get_run_progress(guard.conn, run_id)
    summary = (
        job_payload.get("summary")
        if isinstance(job_payload, dict) and job_payload.get("summary")
        else _api_payload(api_run_summary(int(run_id)), fallback=None, show_error=False)
    ) or build_current_run_summary(guard.conn, run_id)
    brave = _brave_status(guard, run_id)
    target = int(progress.get("target_verified_leads") or summary.get("export_ready_records") or 0)
    current = int(progress.get("progress_toward_target") or summary.get("export_ready_records") or 0)
    if target > 0:
        st.progress(min(1.0, current / target), text=f"{current}/{target} target progress")
    if job:
        st.markdown(
            status_badge(f"Background job: {str(job.get('status') or 'not started').replace('_', ' ')}", "ready" if job.get("status") == "running" else "info"),
            unsafe_allow_html=True,
        )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Status", progress.get("run_status") or summary.get("status") or "")
    c2.metric("Brave requests", brave.get("requests_used_in_run", 0))
    c3.metric("Estimated cost", f"${float(brave.get('estimated_cost_in_run') or 0):.2f}")
    c4.metric("Runtime used", f"{progress.get('elapsed_minutes') or 0} min")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("New records", summary.get("new_records_saved", 0))
    c2.metric("Existing reused", summary.get("existing_records_reused", 0))
    c3.metric("Duplicates skipped", summary.get("duplicate_records_skipped", 0))
    c4.metric("Ready for review", summary.get("needs_review_records", 0))


def render_runs_page(guard: SecurityGuard) -> None:
    st.title("Runs")
    _mode, run_id = render_run_selector(guard, "operator_runs", include_all=False)
    if run_id:
        selected_run = get_research_run(guard.conn, int(run_id)) or {}
        if selected_run.get("status") in {"completed", "stopped_by_user", "failed"}:
            render_run_completion_panel(guard, int(run_id), title="Selected Run Outcome", compact=False)
        render_run_monitor_cards(guard, run_id)
        c1, c2, c3, c4 = st.columns(4)
        if c1.button("Pause Run", use_container_width=True):
            if _api_payload(api_pause_run(run_id), fallback=None):
                st.success("Run paused.")
        if c2.button("Resume Run", type="primary", use_container_width=True):
            if _api_payload(api_resume_run(run_id), fallback=None):
                st.success("Run resumed.")
        if c3.button("Stop Run", use_container_width=True):
            if _api_payload(api_stop_run(run_id), fallback=None):
                st.warning("Run stopped.")
        if c4.button("View run details", use_container_width=True):
            st.session_state["show_run_details"] = not st.session_state.get("show_run_details", False)
        if st.session_state.get("show_run_details", False):
            with st.expander("Advanced run details", expanded=True):
                st.dataframe(pd.DataFrame(list_search_tasks(guard.conn, run_id=run_id)), width="stretch", hide_index=True)
                render_run_yield_report(guard, run_id)
    st.subheader("Recent Runs")
    st.dataframe(pd.DataFrame(list_research_runs(guard.conn, include_legacy=False, limit=50)), width="stretch", hide_index=True)


def render_review_scope_selector(guard: SecurityGuard) -> int | None:
    current_run_id = st.session_state.get("current_run_id") or st.session_state.get("selected_run_id")
    scopes = ["Current run", "Latest run", "All runs"] if current_run_id else ["Latest run", "All runs"]
    preferred = st.session_state.get("review_scope") or st.session_state.get("review_scope_widget")
    index = scopes.index(preferred) if preferred in scopes else 0
    scope = st.selectbox("Review scope", scopes, index=index, key="review_scope_widget")
    st.session_state["review_scope"] = scope
    if scope == "Current run":
        selected_run_id = int(current_run_id) if current_run_id else None
    elif scope == "Latest run":
        selected_run_id = _latest_run_id(guard)
    else:
        selected_run_id = None
    if selected_run_id:
        st.caption(f"Selected Run ID: {selected_run_id}")
    else:
        st.caption("Showing records from all runs.")
    return selected_run_id


def render_review_page(guard: SecurityGuard) -> None:
    st.title("Review Leads")
    run_id = render_review_scope_selector(guard)
    queue_payload = _api_payload(
        api_review_queue(run_id, scope="current_run" if run_id else "all_runs"),
        fallback=None,
        show_error=False,
    )
    if queue_payload:
        needs_review_records = queue_payload.get("needs_review", {}).get("records", [])
        approved_records = queue_payload.get("approved_ready_to_export", {}).get("records", [])
        rejected_records = queue_payload.get("rejected", {}).get("records", [])
        records = needs_review_records + approved_records + rejected_records
    else:
        records = filter_records_by_run(get_full_lead_records(guard.conn), run_id)
        needs_review_records = [record for record in records if _lead_needs_review(record.get("lead", {}))]
        approved_records = [record for record in records if _lead_is_approved_export_candidate(record.get("lead", {}))]
        rejected_records = [record for record in records if _lead_is_rejected_or_skipped(record.get("lead", {}))]
    needs_review_records = sorted(
        needs_review_records,
        key=lambda record: 0 if _lead_reactivated_hot(record.get("lead", {})) else 1,
    )
    review_priority_filter = st.selectbox(
        "Priority filter",
        ["All review leads", "Reactivated Hot"],
        key=f"review_priority_filter_{run_id or 'all'}",
    )
    if review_priority_filter == "Reactivated Hot":
        needs_review_records = [record for record in needs_review_records if _lead_reactivated_hot(record.get("lead", {}))]

    c1, c2, c3 = st.columns(3)
    c1.metric("Needs review", len(needs_review_records))
    c2.metric("Approved / ready to export", len(approved_records))
    c3.metric("Rejected", len(rejected_records))
    section_header("Tier Heatmap", "Prioritize Tier 1 and export-ready records first.")
    render_tier_heatmap(records)

    ready_records = eligible_batch_approval_records(needs_review_records)
    if ready_records:
        with st.expander("Batch approve ready records", expanded=False):
            st.caption("Only Tier 1 records labeled Ready to contact are shown here. Approval only moves them to export-ready review status; it does not send outreach.")
            ready_options = {_lead_option_label(record): int(record.get("lead", {}).get("id") or 0) for record in ready_records}
            st.caption(f"{len(ready_options)} Tier 1 ready record(s) eligible for batch approval.")
            selected_ready = st.multiselect(
                "Ready records to approve",
                list(ready_options.keys()),
                default=list(ready_options.keys()),
                key=f"batch_ready_records_{run_id or 'all'}",
            )
            confirm_batch = st.checkbox(
                "I reviewed these records and want to approve the selected ready leads.",
                key=f"batch_ready_confirm_{run_id or 'all'}",
            )
            if st.button(
                "Approve Selected Ready Leads",
                type="primary",
                use_container_width=True,
                disabled=not selected_ready or not confirm_batch,
                key=f"batch_ready_approve_{run_id or 'all'}",
            ):
                approved_count = 0
                for label in selected_ready:
                    lead_to_approve = ready_options[label]
                    if _api_payload(
                        api_review_action(lead_to_approve, "approve", "Batch approved from operator dashboard."),
                        fallback=None,
                        show_error=False,
                    ):
                        approved_count += 1
                st.success(f"Approved {approved_count} ready record{'s' if approved_count != 1 else ''}.")
                st.rerun()

    st.subheader("Needs Review")
    if needs_review_records:
        st.dataframe(_plain_results_dataframe(needs_review_records, selected_run_id=run_id), width="stretch", hide_index=True)
    else:
        st.success("No more new leads to review.")

    with st.expander("Approved / Ready to Export", expanded=not needs_review_records and bool(approved_records)):
        if approved_records:
            st.dataframe(_plain_results_dataframe(approved_records, selected_run_id=run_id), width="stretch", hide_index=True)
        else:
            st.caption("No approved records ready to export in this scope.")

    with st.expander("Rejected", expanded=False):
        if rejected_records:
            st.dataframe(_plain_results_dataframe(rejected_records, selected_run_id=run_id), width="stretch", hide_index=True)
        else:
            st.caption("No rejected records in this scope.")

    if st.button("Export This Run", use_container_width=True, key=f"review_export_run_{run_id or 'all'}"):
        if run_id:
            st.session_state["current_run_id"] = run_id
            st.session_state["selected_run_id"] = run_id
        st.session_state["export_scope"] = "current_run_only"
        st.session_state["operator_nav_redirect"] = "Export"
        st.info("Go to Export tab. It is already set to Export this run only.")
        st.rerun()

    leads = [record.get("lead", {}) for record in needs_review_records if record.get("lead", {}).get("id")]
    if not leads:
        if run_id and not records:
            st.info("No results found for this run. Try increasing runtime, changing city, or increasing Brave request limit.")
        return
    options = {f"{lead['id']} - {lead.get('clean_company_name') or lead.get('business_name')}": int(lead["id"]) for lead in leads}
    option_labels = list(options.keys())
    index_key = f"review_selected_index_{run_id or 'all'}"
    st.session_state[index_key] = min(int(st.session_state.get(index_key, 0) or 0), max(0, len(option_labels) - 1))
    selected = st.selectbox(
        "Select lead needing review",
        option_labels,
        index=st.session_state[index_key],
        key=f"review_selected_label_{run_id or 'all'}",
    )
    st.session_state[index_key] = option_labels.index(selected)
    lead_id = options[selected]
    record = next((item for item in needs_review_records if int(item.get("lead", {}).get("id") or 0) == lead_id), None)
    if record is None:
        record = (get_full_lead_records(guard.conn, lead_ids=[lead_id]) or [{}])[0]
    plain = records_to_dataframe([record], selected_run_id=run_id)
    if not plain.empty:
        selected_row = plain.iloc[0].to_dict()
        st.markdown(lead_usefulness_badge(selected_row.get("Lead Usefulness")), unsafe_allow_html=True)
        st.write("**Best next action:** " + str(selected_row.get("Best Next Action") or "Review before outreach."))
        selected_message = str(selected_row.get("Suggested First Message") or "")
        st.code(selected_message, language="text")
        render_copy_message_button(selected_message, key=f"review_{lead_id}")
    with st.expander("Review hotkeys", expanded=False):
        hotkeys_enabled = st.checkbox(
            "Enable keyboard-style review buttons for this selected lead",
            value=False,
            key=f"review_hotkeys_enabled_{run_id or 'all'}",
        )
        labels = review_hotkey_labels(hotkeys_enabled)
        st.caption(labels.get("message") or "Hotkeys are enabled for this selected lead only.")
        h1, h2, h3, h4 = st.columns(4)
        if h1.button("A - Approve", disabled=not hotkeys_enabled, use_container_width=True, key=f"hotkey_approve_{lead_id}"):
            if _api_payload(api_review_action(lead_id, "approve", "Approved with review hotkey controls."), fallback=None):
                st.success("Approved.")
                st.rerun()
        if h2.button("R - Reject", disabled=not hotkeys_enabled, use_container_width=True, key=f"hotkey_reject_{lead_id}"):
            if _api_payload(api_review_action(lead_id, "reject", "Rejected with review hotkey controls."), fallback=None):
                st.warning("Rejected.")
                st.rerun()
        if h3.button("S - Save Later", disabled=not hotkeys_enabled, use_container_width=True, key=f"hotkey_save_{lead_id}"):
            if _api_payload(api_review_action(lead_id, "save_for_later", "Saved for later with review hotkey controls."), fallback=None):
                st.info("Saved for later.")
                st.rerun()
        if h4.button("N - Next", disabled=not hotkeys_enabled, use_container_width=True, key=f"hotkey_next_{lead_id}"):
            st.session_state[index_key] = (st.session_state[index_key] + 1) % max(1, len(option_labels))
            st.rerun()
        st.caption("These controls are off by default so keyboard-style review actions cannot fire accidentally.")
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Approve", type="primary", use_container_width=True):
        if _api_payload(api_review_action(lead_id, "approve", "Approved in operator dashboard."), fallback=None):
            st.success("Approved.")
            st.rerun()
    if c2.button("Reject", use_container_width=True):
        if _api_payload(api_review_action(lead_id, "reject", "Rejected in operator dashboard."), fallback=None):
            st.warning("Rejected.")
            st.rerun()
    if c3.button("Save for Later", use_container_width=True):
        if _api_payload(api_review_action(lead_id, "save_for_later", "Saved for later in operator dashboard."), fallback=None):
            st.info("Saved for later.")
            st.rerun()
    if c4.button("Mark Do Not Export", use_container_width=True):
        if _api_payload(api_review_action(lead_id, "do_not_export", "Marked do_not_export in operator dashboard."), fallback=None):
            st.info("Marked do_not_export.")
            st.rerun()
    lead = record.get("lead", {}) or get_lead(guard.conn, lead_id) or {}
    website = lead.get("official_website") or lead.get("website")
    if website:
        st.markdown(f"[Open Website]({website})")
    with st.expander("Advanced details", expanded=False):
        st.dataframe(records_to_advanced_dataframe([record], selected_run_id=run_id), width="stretch", hide_index=True)
        st.json(record, expanded=False)


def render_draft_builder_page(guard: SecurityGuard) -> None:
    st.title("Draft Builder")
    st.caption("Approved Tier 1 records only. Messages are editable drafts and this page never sends outreach.")
    _mode, run_id = render_run_selector(guard, "draft_builder_run_selector")
    records = filter_records_by_run(get_full_lead_records(guard.conn), run_id)
    drafts = draft_builder_rows(records)
    section_header("Approved Tier 1 Drafts", "Copy messages for manual outreach after checking contact details.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Drafts available", len(drafts))
    c2.metric("Selected run", run_id or "All")
    c3.metric("Sends from app", "0")
    st.caption("No emails, DMs, WhatsApp messages, forms, connection requests, or comments are sent by this app.")
    if not drafts:
        st.info("No approved Tier 1 drafts in this scope. Approve ready Tier 1 records first, then return here.")
        return

    table_rows = [
        {
            "Lead ID": row["Lead ID"],
            "Company": row["Company"],
            "Website": row["Website"],
            "Contact Method": row["Contact Method"],
            "Contact Details": row["Contact Details"],
            "Why Good": row["Why Good"],
            "What To Check": row["What To Check"],
        }
        for row in drafts
    ]
    st.dataframe(pd.DataFrame(table_rows), width="stretch", hide_index=True)
    st.subheader("Editable Drafts")
    for row in drafts:
        lead_id = row["Lead ID"]
        company = row["Company"] or f"Lead {lead_id}"
        with st.container(border=True):
            st.markdown(f"**{company}**")
            st.caption(f"{row['Contact Method']} - {row['Contact Details']}")
            edited = st.text_area(
                "Suggested first message",
                value=row["Suggested First Message"],
                key=f"draft_builder_message_{lead_id}",
                height=140,
            )
            render_copy_message_button(edited, key=f"draft_builder_{lead_id}")


def render_export_page(guard: SecurityGuard) -> None:
    st.title("Export")
    st.caption("Default: export fresh qualified records from the selected run only.")
    _mode, run_id = render_run_selector(guard, "operator_export")
    scope_labels = {label: scope for scope, label in EXPORT_SCOPE_LABELS.items()}
    default_scope = st.session_state.get("export_scope", "current_run_only")
    default_label = EXPORT_SCOPE_LABELS.get(default_scope, EXPORT_SCOPE_LABELS["current_run_only"])
    selected_scope_label = st.selectbox(
        "Export option",
        list(scope_labels.keys()),
        index=list(scope_labels.keys()).index(default_label),
        key="operator_export_scope_label",
    )
    export_scope = scope_labels[selected_scope_label]
    st.session_state["export_scope"] = export_scope
    st.info(EXPORT_SCOPE_EXPLANATIONS[export_scope])
    allow_reexport = False
    selected_ids: list[int] = []
    if export_scope == "selected_leads_only":
        selectable = get_full_lead_records(guard.conn)
        selected_ids = st.multiselect("Selected record IDs", [int(record["lead"]["id"]) for record in selectable if record.get("lead", {}).get("id")])
        allow_reexport = st.checkbox("Allow selected old records to be exported again", value=False)
    elif export_scope == "all_approved_reexport":
        st.warning("This re-exports old approved records. Use only when you intentionally want a full file.")
        allow_reexport = st.checkbox("Confirm full re-export", value=False)
    try:
        api_preview = _api_payload(
            api_export_preview(
                export_scope=export_scope,
                selected_run_id=run_id,
                selected_lead_ids=selected_ids or None,
                allow_reexport=allow_reexport,
            ),
            fallback=None,
        )
        if api_preview:
            preview_ids = [int(lead_id) for lead_id in api_preview.get("selected_lead_ids", []) if int(lead_id or 0)]
            preview = get_full_lead_records(guard.conn, lead_ids=preview_ids) if preview_ids else []
            preview_summary = api_preview.get("preview", {})
            candidate_count = int(api_preview.get("candidate_count") or 0)
        else:
            candidates = candidate_records_for_export_scope(guard.conn, export_scope, selected_run_id=run_id, selected_lead_ids=selected_ids)
            preview = get_leads_for_export(guard.conn, export_scope=export_scope, selected_run_id=run_id, selected_lead_ids=selected_ids or None, allow_reexport=allow_reexport)
            preview_summary = build_export_preview_summary(candidates, preview, run_id)
            candidate_count = len(candidates)
    except Exception as exc:
        preview = []
        preview_summary = {}
        candidate_count = 0
        st.error(f"Could not build export preview: {exc}")
    section_header("Export Preview", "Review counts before creating a file.")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Selected run", preview_summary.get("selected_run_id") or "None")
    c2.metric("Records to export", preview_summary.get("total_records_selected", 0))
    c3.metric("Records skipped", max(0, candidate_count - len(preview)) if preview_summary else 0)
    c4.metric("Old records included", "Yes" if export_scope_includes_old_records(export_scope) else "No")
    st.caption("Already exported records included: " + ("Yes" if export_scope_includes_previously_exported(export_scope, allow_reexport) else "No"))
    if preview:
        st.dataframe(records_to_dataframe(preview, selected_run_id=run_id), width="stretch", hide_index=True)
    else:
        st.info("No qualified fresh records match this export option.")
    disabled = not preview or (export_scope == "all_approved_reexport" and not allow_reexport)
    c1, c2, c3 = st.columns(3)
    if c1.button("Export Sales Action File", type="primary", disabled=disabled, use_container_width=True):
        result = _api_payload(
            api_generate_export(
                export_type="sales_action_csv",
                export_scope=export_scope,
                selected_run_id=run_id,
                selected_lead_ids=selected_ids or None,
                allow_reexport=allow_reexport,
            ),
            fallback=None,
        )
        if result:
            path = Path(result["path"])
            st.session_state["last_export_path"] = str(path)
            st.success(f"Created {path.name}")
    if c2.button("Export Sales Action DOCX", disabled=disabled, use_container_width=True):
        result = _api_payload(
            api_generate_export(
                export_type="sales_action_docx",
                export_scope=export_scope,
                selected_run_id=run_id,
                selected_lead_ids=selected_ids or None,
                allow_reexport=allow_reexport,
            ),
            fallback=None,
        )
        if result:
            path = Path(result["path"])
            st.session_state["last_export_path"] = str(path)
            st.success(f"Created {path.name}")
    if c3.button("Export Internal Debug CSV", disabled=disabled, use_container_width=True):
        result = _api_payload(
            api_generate_export(
                export_type="internal_research_csv",
                export_scope=export_scope,
                selected_run_id=run_id,
                selected_lead_ids=selected_ids or None,
                allow_reexport=allow_reexport,
            ),
            fallback=None,
        )
        if result:
            path = Path(result["path"])
            st.session_state["last_export_path"] = str(path)
            st.success(f"Created {path.name}")
    last = st.session_state.get("last_export_path")
    if last and Path(last).exists():
        path = Path(last)
        st.download_button("Download latest export", data=path.read_bytes(), file_name=path.name, use_container_width=True)


def render_memory_page(guard: SecurityGuard) -> None:
    st.title("Memory")
    _mode, run_id = render_run_selector(guard, "operator_memory")
    snapshot = get_memory_snapshot(guard.conn, {"run_id": "" if run_id is None else str(run_id)})
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Researched Domains", len(snapshot["researched_domains"]))
    c2.metric("Exported Records", len(snapshot["export_history"]))
    c3.metric("Duplicate Merges", len(snapshot["duplicate_merge_history"]))
    c4.metric("Cooldown Records", sum(1 for row in snapshot["researched_domains"] if row.get("cooldown_until")))
    c5.metric("Do Not Export", len([lead for lead in list_leads(guard.conn) if lead.get("export_status") == "do_not_export"]))
    with st.expander("Researched Domains", expanded=True):
        st.dataframe(pd.DataFrame(snapshot["researched_domains"]), width="stretch", hide_index=True)
    with st.expander("Search and Task History", expanded=False):
        st.dataframe(pd.DataFrame(snapshot["search_task_history"]), width="stretch", hide_index=True)
    with st.expander("Export History", expanded=False):
        st.dataframe(pd.DataFrame(snapshot["export_history"]), width="stretch", hide_index=True)
    with st.expander("Duplicate Merge History", expanded=False):
        st.dataframe(pd.DataFrame(snapshot["duplicate_merge_history"]), width="stretch", hide_index=True)
    leads = list_leads(guard.conn)
    options = {f"{lead['id']} - {lead.get('clean_company_name') or lead.get('business_name')}": int(lead["id"]) for lead in leads if lead.get("id")}
    if options:
        st.subheader("Record Actions")
        selected = st.selectbox("Record", list(options.keys()))
        lead_id = options[selected]
        c1, c2, c3, c4 = st.columns(4)
        if c1.button("View Existing Record", use_container_width=True):
            st.json(get_full_lead_records(guard.conn, lead_ids=[lead_id])[0], expanded=False)
        if c2.button("Archive", use_container_width=True):
            set_lead_archive_status(guard.conn, lead_id, True)
            st.warning("Archived.")
        if c3.button("Unarchive", use_container_width=True):
            set_lead_archive_status(guard.conn, lead_id, False)
            st.success("Unarchived.")
        if c4.button("Remove Do Not Export", use_container_width=True):
            set_lead_do_not_export_status(guard.conn, lead_id, False)
            st.success("do_not_export removed.")
    cooldown_domains = [row["domain"] for row in snapshot["researched_domains"] if row.get("cooldown_until")]
    if cooldown_domains:
        domain = st.selectbox("Cooldown domain", cooldown_domains)
        if st.button("Clear Cooldown"):
            clear_memory_cooldown(guard.conn, "domain", domain)
            st.success("Cooldown cleared.")


def render_settings_page(guard: SecurityGuard) -> None:
    st.title("Settings")
    brave_service = BraveSearchService(guard.conn)
    brave = brave_service.status()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Brave", "On" if brave.get("brave_enabled") else "Off")
    c2.metric("Brave key", "Yes" if brave_service.is_configured() else "No")
    c3.metric("Used today", brave.get("requests_used_today", 0))
    c4.metric("Cost today", f"${float(brave.get('estimated_cost_today') or 0):.2f}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Monthly budget", f"${float(brave.get('monthly_budget_usd') or 0):.2f}")
    c2.metric("Used this month", brave.get("requests_used_this_month", 0))
    c3.metric("Remaining budget", f"${float(brave.get('remaining_monthly_budget_usd') or 0):.2f}")
    c4.metric("Run limit", brave.get("per_run_limit", 0))
    section_header("Defaults", "These are UI defaults only unless you save connector settings below.")
    c1, c2, c3 = st.columns(3)
    c1.selectbox("Theme", ["Dark"], index=0)
    c2.selectbox("Default country", country_options(), index=0)
    c3.selectbox("Default niche", NICHE_PRESETS, index=0)
    with st.expander("Connector settings", expanded=False):
        connectors = load_connectors()
        with st.form("operator_connector_settings"):
            updated = {}
            for name, connector in connectors.items():
                enabled = st.checkbox(connector.display_name, value=connector.enabled, key=f"operator_enabled_{name}")
                rate_limit = st.number_input(f"{connector.display_name} rate limit", min_value=0.0, max_value=60.0, value=float(connector.rate_limit_seconds), step=0.5, key=f"operator_rate_{name}")
                connector.enabled = enabled
                connector.rate_limit_seconds = rate_limit
                updated[name] = connector
            if st.form_submit_button("Save Settings"):
                save_connectors(updated)
                st.success("Connector settings saved.")
    with st.expander("Logs", expanded=False):
        st.dataframe(pd.DataFrame(list_logs(guard.conn, limit=300)), width="stretch", hide_index=True)
    with st.expander("Internal Diagnostics", expanded=False):
        st.dataframe(records_to_advanced_dataframe(get_full_lead_records(guard.conn)), width="stretch", hide_index=True)
    with st.expander("Developer Tools", expanded=False):
        st.json(run_system_check(guard.conn), expanded=False)


def render_operator_app() -> None:
    inject_theme()
    guard = get_guard()
    page = render_operator_sidebar(guard)
    maybe_show_run_end_summary(guard)
    if page == "Dashboard":
        render_dashboard_page(guard)
    elif page == "Find Leads":
        render_find_leads_page(guard)
    elif page == "Review Leads":
        render_review_page(guard)
    elif page == "Draft Builder":
        render_draft_builder_page(guard)
    elif page == "Export":
        render_export_page(guard)
    elif page == "Runs":
        render_runs_page(guard)
    elif page == "Memory":
        render_memory_page(guard)
    elif page == "Settings":
        render_settings_page(guard)


render_operator_app()
st.stop()


inject_theme()

st.title("Sales Research Agent System")
st.caption("Local lead intelligence workspace for high-ticket real estate research.")
st.markdown('<span class="app-badge">Human reviewed</span>', unsafe_allow_html=True)

with st.sidebar:
    st.subheader("Local Backend")
    health = backend_health()
    if health["ok"]:
        st.success(f"Connected: {health['url']}")
    else:
        st.warning(f"Backend not reachable: {health['url']}")
        st.caption(health["error"])

tab_sources, tab_runs, tab_scheduler, tab_leads, tab_intelligence, tab_social, tab_review, tab_exports, tab_memory, tab_logs, tab_settings = st.tabs(
    [
        "Sources",
        "Runs",
        "Scheduler",
        "Leads",
        "Intel",
        "Social",
        "Review",
        "Exports",
        "Memory",
        "Logs",
        "Cfg",
    ]
)

with tab_sources:
    guard = get_guard()
    st.header("Add a Source")
    source_type = st.radio(
        "Choose source type",
        [
            "Global Lead Hunter",
            "CSV upload",
            "Manual website/business list",
            "Research helper / disabled connectors",
        ],
        horizontal=True,
    )

    if source_type == "Global Lead Hunter":
        st.write(
            "Quality-first public research. The system searches, verifies official websites, discovers compliant "
            "business contact paths, validates sources, audits gaps, and rejects weak/random candidates."
        )
        render_discovery_source_health("research")
        brave_source_status = render_brave_usage_panel(guard, key_suffix="sources")
        countries = country_options()
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            country_choice = st.selectbox("Country", countries + ["Custom..."], index=countries.index("United Arab Emirates"))
            country = (
                st.text_input("Custom country", value="")
                if country_choice == "Custom..."
                else country_choice
            )
        with col2:
            state_region = st.text_input("State/region", value="")
        with col3:
            cities = city_options(country)
            default_city_index = cities.index("Dubai") if "Dubai" in cities else 0
            city_choice = st.selectbox("City", cities + ["Custom..."], index=default_city_index if cities else 0)
            city = st.text_input("Custom city", value="") if city_choice == "Custom..." else city_choice
        with col4:
            areas = area_options(country, city)
            area_choice = st.selectbox("Target area/locality", ["Any"] + areas + ["Custom..."])
            area = (
                st.text_input("Custom area/locality", value="")
                if area_choice == "Custom..."
                else ("" if area_choice == "Any" else area_choice)
            )

        col1, col2, col3 = st.columns([1.2, 1.2, 1])
        with col1:
            niche_choice = st.selectbox("Niche", NICHE_PRESETS + ["Custom..."])
            niche = st.text_input("Custom niche", value="") if niche_choice == "Custom..." else niche_choice
        with col2:
            target_choice = st.selectbox("Target type", TARGET_TYPE_PRESETS + ["Custom..."])
            target_type = st.text_input("Custom target type", value="") if target_choice == "Custom..." else target_choice
        with col3:
            optional_keyword = st.text_input("Optional keyword", value="")

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            high_ticket_mode = st.toggle("High-Ticket Mode", value=True)
        with col2:
            research_depth = st.selectbox("Research depth", ["fast", "deep"], index=0)
        with col3:
            browser_mode = st.selectbox("Browser mode", ["headless", "headed"], index=0)
        with col4:
            language_hint = st.text_input("Language hint", value="")
        strict_target_match = st.toggle(
            "Strict Target Match",
            value=STRICT_TARGET_MATCH,
            help="When enabled, only exact-fit business types are eligible for sales/action export.",
        )

        col1, col2, col3, col4, col5 = st.columns(5)
        with col1:
            max_leads = st.number_input("Max leads to find", min_value=1, max_value=50, value=5, step=1)
        with col2:
            target_verified_leads = st.number_input("Target verified leads", min_value=1, max_value=500, value=25, step=5)
        with col3:
            max_search_queries = st.number_input("Max search queries", min_value=1, max_value=25, value=4, step=1)
        with col4:
            max_pages_per_website = st.number_input("Max pages per website", min_value=1, max_value=12, value=3, step=1)
        with col5:
            rate_limit_seconds = st.number_input("Rate limit seconds", min_value=0.0, max_value=30.0, value=1.5, step=0.5)

        st.caption(
            "Chromium is used for normal public website auditing when available. No personal Chrome profile, "
            "private cookies, login bypass, captcha bypass, or auto-outreach is used."
        )
        plan_col, run_col = st.columns([1, 2])
        with plan_col:
            create_plan = st.button("Create Research Plan")
        if create_plan:
            try:
                plan_result = CountryResearchPlanner().create_queue(
                    guard.conn,
                    country=country.strip() or "Global",
                    state_region=state_region.strip() or None,
                    city=city.strip() or None,
                    target_verified_leads=int(target_verified_leads),
                    niche=niche.strip() or "luxury real estate developers",
                    high_ticket_mode=high_ticket_mode,
                    research_depth=research_depth,
                )
                st.session_state["last_search_plan_run_id"] = int(plan_result["run_id"])
                st.success(
                    f"Created run {plan_result['run_id']} with {plan_result['tasks_created']} search tasks. "
                    "No external browsing was started."
                )
            except Exception as exc:
                st.error(f"Research plan creation failed: {exc}")
        last_plan_run_id = st.session_state.get("last_search_plan_run_id")
        if last_plan_run_id:
            queued_tasks = list_search_tasks(guard.conn, run_id=int(last_plan_run_id), limit=200)
            with st.expander(f"Generated search tasks for run {last_plan_run_id}", expanded=True):
                if queued_tasks:
                    st.dataframe(pd.DataFrame(queued_tasks), width="stretch", hide_index=True)
                else:
                    st.info("No queued tasks found for this run.")

        smart_confirmed = render_permission(guard, "smart_web_research", "smart")
        website_confirmed = render_permission(guard, "public_website", "smart_website")
        decision_confirmed = render_permission(guard, "decision_maker_research", "smart_decision")
        social_confirmed = render_permission(guard, "social_enrichment", "smart_social")
        if st.button("Start Research", type="primary"):
            if not smart_confirmed or not website_confirmed or not decision_confirmed or not social_confirmed:
                st.error("Confirm every safety check before web research or website visits.")
            elif brave_source_status.get("active") and brave_source_status.get("run_start_blocked"):
                st.error("Monthly Brave Search hard stop would be exceeded. Change limits or wait until next billing cycle.")
            elif not city.strip():
                st.error("Enter a target city.")
            else:
                try:
                    target = ResearchTarget(
                        country=country.strip() or "Global",
                        state_region=state_region.strip() or None,
                        city=city.strip(),
                        area=area.strip() or None,
                        language_hint=language_hint.strip() or None,
                        niche=niche.strip() or "luxury real estate developers",
                        target_type=target_type.strip() or "developer / premium brokerage",
                        optional_keyword=optional_keyword.strip() or None,
                        high_ticket_mode=high_ticket_mode,
                        strict_target_match=strict_target_match,
                        research_depth=research_depth,
                        max_leads=int(max_leads),
                        max_search_queries=int(max_search_queries),
                        max_pages_per_website=int(max_pages_per_website),
                        browser_mode=browser_mode,
                        rate_limit_seconds=float(rate_limit_seconds),
                        max_runtime_seconds=120 if research_depth == "fast" else 240,
                    )
                    with st.spinner("Running quality-first global lead research..."):
                        result = GlobalLeadHunterAgent(guard).run(
                            target=target,
                            confirmed=True,
                        )
                    st.success(
                        f"Global Lead Hunter checked {result['candidate_count']} candidates, saved "
                        f"{result['saved_count']} review-ready leads, and rejected {result['rejected_count']} weak leads."
                    )
                    run_id = int(result.get("run_id") or 0)
                    if run_id:
                        st.session_state["selected_run_id"] = run_id
                        summary = render_current_run_summary_panel(guard, run_id, "source_run_saved")
                        confirmation = build_run_saved_confirmation(summary)
                        st.success(
                            f"{confirmation['title']}: Run {confirmation['run_id']} saved. "
                            f"{confirmation['records_saved']} records saved, "
                            f"{confirmation['records_ready_for_review']} ready for review, "
                            f"{confirmation['export_ready_records']} export-ready. "
                            f"Suggested next action: {confirmation['suggested_next_action']}"
                        )
                        render_where_records_go()
                    if result.get("planned_queries"):
                        with st.expander("Search queries used"):
                            st.dataframe(pd.DataFrame(result["planned_queries"]), width="stretch", hide_index=True)
                    if result.get("diagnostics"):
                        with st.expander("Research diagnostics", expanded=result["saved_count"] == 0):
                            diagnostics_df = pd.DataFrame(result["diagnostics"])
                            if "result_status" in diagnostics_df.columns:
                                reused_count = int((diagnostics_df["result_status"] == "existing_record_reused").sum())
                                if reused_count:
                                    st.info(f"{reused_count} cooldown domain(s) shown as Existing record reused from database.")
                            st.dataframe(diagnostics_df, width="stretch", hide_index=True)
                    if result["lead_ids"]:
                        st.write("Review-ready lead IDs:", ", ".join(str(lead_id) for lead_id in result["lead_ids"]))
                    if result["rejected_lead_ids"]:
                        st.write("Rejected lead IDs:", ", ".join(str(lead_id) for lead_id in result["rejected_lead_ids"]))
                except Exception as exc:
                    st.error(f"Global Lead Hunter failed: {exc}")

    elif source_type == "CSV upload":
        render_discovery_source_health("manual")
        confirmed = render_permission(guard, "manual_csv", "csv")
        uploaded = st.file_uploader("Upload CSV", type=["csv"])
        run_audit = st.checkbox("Audit websites after import", value=True)
        enrich_contact = st.checkbox("Collect public contact fields from official websites", value=False)
        allow_no_website = st.checkbox("Allow leads without websites because I manually approve them", value=False)
        website_confirmed = True
        if run_audit or enrich_contact:
            website_confirmed = render_permission(guard, "public_website", "csv_website")
        if st.button("Start Research", type="primary", disabled=uploaded is None):
            if not confirmed or not website_confirmed:
                st.error("Confirm every safety check before importing or visiting websites.")
            else:
                try:
                    dataframe = pd.read_csv(uploaded)
                    discovery = SourceDiscoveryAgent(guard)
                    candidates = discovery.from_csv_dataframe(dataframe, confirmed=True)
                    workflow = ResearchWorkflow(guard)
                    saved = workflow.run(
                        candidates,
                        confirmed=True,
                        allow_without_website=allow_no_website,
                        enrich_public_contact=enrich_contact,
                        audit_websites=run_audit,
                    )
                    st.success(f"Saved {len(saved)} leads. Duplicates were merged automatically.")
                except Exception as exc:
                    st.error(f"Import failed: {exc}")

    elif source_type == "Manual website/business list":
        render_discovery_source_health("manual")
        confirmed = render_permission(guard, "manual_website_list", "manual_text")
        st.write("Use one lead per line. Format can be `Business Name | website | city | area`.")
        manual_text = st.text_area(
            "Manual input",
            height=180,
            placeholder="Aurum Heights Developers | https://example.com | Mumbai | Worli",
        )
        run_audit = st.checkbox("Audit websites after import", value=True, key="manual_run_audit")
        enrich_contact = st.checkbox("Collect public contact fields from official websites", value=False, key="manual_enrich")
        allow_no_website = st.checkbox(
            "Allow leads without websites because I manually approve them",
            value=False,
            key="manual_allow_no_website",
        )
        website_confirmed = True
        if run_audit or enrich_contact:
            website_confirmed = render_permission(guard, "public_website", "manual_website")
        if st.button("Start Manual Research", type="primary"):
            if not confirmed or not website_confirmed:
                st.error("Confirm every safety check before running research or visiting websites.")
            else:
                try:
                    discovery = SourceDiscoveryAgent(guard)
                    candidates = discovery.from_manual_text(manual_text, confirmed=True)
                    workflow = ResearchWorkflow(guard)
                    saved = workflow.run(
                        candidates,
                        confirmed=True,
                        allow_without_website=allow_no_website,
                        enrich_public_contact=enrich_contact,
                        audit_websites=run_audit,
                    )
                    st.success(f"Saved {len(saved)} leads. Duplicates were merged automatically.")
                except Exception as exc:
                    st.error(f"Manual research failed: {exc}")

    else:
        st.subheader("Connector Templates")
        connectors = load_connectors()
        for connector in connectors.values():
            if connector.name in {"manual_csv", "manual_website_list", "public_website"}:
                continue
            with st.expander(connector.display_name):
                st.write(f"Enabled: **{connector.enabled}**")
                st.write(f"Allowed method: {connector.allowed_method}")
                st.write(connector.compliance_notes)
                if connector.reason_disabled:
                    st.warning(connector.reason_disabled)

with tab_runs:
    guard = get_guard()
    st.header("Controlled Research Runs")
    st.info(
        "No outreach is sent from this dashboard. The system uses public business sources or user-provided data, "
        "saves progress, avoids previously researched/exported leads, and keeps messages as drafts for manual review."
    )

    st.subheader("Research Run Setup")
    countries = country_options()
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        country_choice = st.selectbox(
            "Country",
            countries + ["Custom..."],
            index=countries.index("United Arab Emirates") if "United Arab Emirates" in countries else 0,
            key="run_country_choice",
        )
        run_country = st.text_input("Custom country", value="", key="run_custom_country") if country_choice == "Custom..." else country_choice
    with col2:
        run_state = st.text_input("Optional state/region", value="", key="run_state")
    with col3:
        run_cities = city_options(run_country)
        run_city_choice = st.selectbox("Optional city", ["Any"] + run_cities + ["Custom..."], key="run_city_choice")
        run_city = st.text_input("Custom city", value="", key="run_custom_city") if run_city_choice == "Custom..." else ("" if run_city_choice == "Any" else run_city_choice)
    with col4:
        run_area = st.text_input("Optional locality/area", value="", key="run_area")

    col1, col2 = st.columns(2)
    with col1:
        run_niche_choice = st.selectbox("Niche", NICHE_PRESETS + ["Custom..."], key="run_niche_choice")
        run_niche = st.text_input("Custom niche", value="", key="run_custom_niche") if run_niche_choice == "Custom..." else run_niche_choice
    with col2:
        run_target_choice = st.selectbox("Target type", TARGET_TYPE_PRESETS + ["Custom..."], key="run_target_choice")
        run_target_type = st.text_input("Custom target type", value="", key="run_custom_target") if run_target_choice == "Custom..." else run_target_choice

    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        run_target_verified = st.number_input("Target verified leads", min_value=1, max_value=1000, value=100, step=10)
    with col2:
        run_max_queries = st.number_input("Max search queries", min_value=1, max_value=1000, value=300, step=25)
    with col3:
        run_max_items = st.number_input("Max total candidates/pages/items", min_value=1, max_value=10000, value=2000, step=100)
    with col4:
        run_max_runtime = st.number_input("Max runtime minutes", min_value=1, max_value=360, value=180, step=15)
    with col5:
        run_depth = st.selectbox("Research depth", ["deep", "fast"], index=0, key="run_depth")

    col1, col2, col3 = st.columns(3)
    with col1:
        run_high_ticket = st.toggle("High-ticket mode", value=True, key="run_high_ticket")
    with col2:
        run_task_delay = st.number_input("Delay between tasks seconds", min_value=0.0, max_value=60.0, value=5.0, step=1.0)
    with col3:
        run_item_delay = st.number_input("Delay between items seconds", min_value=0.0, max_value=30.0, value=2.0, step=0.5)

    st.caption(
        "Expected behavior: the system will save progress, checkpoint every task/item, avoid duplicate domains, "
        "skip unchanged exported leads, and keep rejected/archived/duplicate records out of main exports."
    )
    render_discovery_source_health("research")
    brave_run_status = render_brave_usage_panel(
        guard,
        run_id=int(st.session_state.get("selected_run_id") or 0) or None,
        key_suffix="run_setup",
    )
    confirm_run = st.checkbox(
        f"This run may take up to {int(run_max_runtime)} minutes. Continue?",
        key="confirm_controlled_run",
    )
    col_plan, col_start = st.columns(2)
    with col_plan:
        if st.button("Create Research Plan", type="primary", key="create_controlled_plan"):
            try:
                run_id = create_research_run(
                    guard.conn,
                    run_name=f"{run_country} {run_niche} research",
                    country=run_country,
                    state_region=run_state.strip() or None,
                    city=run_city.strip() or "",
                    area=run_area.strip() or None,
                    niche=run_niche,
                    target_type=run_target_type,
                    high_ticket_mode=run_high_ticket,
                    research_depth=run_depth,
                    target_verified_leads=int(run_target_verified),
                    max_search_queries=int(run_max_queries),
                    max_pages_total=int(run_max_items),
                    max_runtime_minutes=float(run_max_runtime),
                    max_tasks_per_run=int(run_max_queries),
                    max_items_per_run=int(run_max_items),
                    delay_between_tasks_seconds=float(run_task_delay),
                    delay_between_items_seconds=float(run_item_delay),
                    status="created",
                    notes="Controlled dashboard research plan created. No web research has run yet.",
                )
                result = CountryResearchPlanner().create_queue(
                    guard.conn,
                    country=run_country,
                    state_region=run_state.strip() or None,
                    city=run_city.strip() or None,
                    target_verified_leads=int(run_target_verified),
                    niche=run_niche,
                    high_ticket_mode=run_high_ticket,
                    research_depth=run_depth,
                    run_id=run_id,
                )
                st.session_state["selected_run_id"] = run_id
                st.success(f"Created run {run_id} with {result['tasks_created']} queued search tasks.")
                render_current_run_summary_panel(guard, run_id, "created_run_summary")
                render_where_records_go()
            except Exception as exc:
                st.error(f"Could not create research plan: {exc}")
    with col_start:
        if st.button("Start Run", type="primary", key="start_controlled_run"):
            selected_for_start = int(st.session_state.get("selected_run_id") or 0)
            if not selected_for_start:
                st.error("Create or select a research run first.")
            elif not confirm_run:
                st.error("Confirm the pre-run notice before starting.")
            elif brave_run_status.get("active") and brave_run_status.get("run_start_blocked"):
                st.error("Monthly Brave Search hard stop would be exceeded. Change limits or wait until next billing cycle.")
            else:
                try:
                    with st.spinner("Running controlled public research. Progress is checkpointed after tasks/items."):
                        result = AutonomousResearchRunner(guard).run_autonomous_research(selected_for_start, confirmed=True)
                    st.success(f"Run {selected_for_start} finished with status {result.get('status')}: {result.get('stop_reason') or result.get('reason') or ''}")
                    summary = render_current_run_summary_panel(guard, selected_for_start, "completed_run_summary")
                    confirmation = build_run_saved_confirmation(summary)
                    st.success(
                        f"{confirmation['title']}: Run {confirmation['run_id']} saved. "
                        f"{confirmation['records_saved']} records saved, "
                        f"{confirmation['records_ready_for_review']} ready for review, "
                        f"{confirmation['export_ready_records']} export-ready. "
                        f"Suggested next action: {confirmation['suggested_next_action']}"
                    )
                    render_where_records_go()
                except Exception as exc:
                    st.error(f"Controlled run failed safely: {exc}")

    st.subheader("Run Monitor")
    runs = list_research_runs(guard.conn, include_legacy=False, limit=100)
    if not runs:
        st.info("No research runs yet. Create a research plan first.")
    else:
        default_run_id = int(st.session_state.get("selected_run_id") or runs[0]["run_id"])
        run_options = {f"{run['run_id']} - {run['run_name']} ({run['status']})": int(run["run_id"]) for run in runs}
        default_label = next((label for label, run_id in run_options.items() if run_id == default_run_id), list(run_options.keys())[0])
        selected_run_label = st.selectbox("Selected research run", list(run_options.keys()), index=list(run_options.keys()).index(default_label))
        selected_run_id = run_options[selected_run_label]
        st.session_state["selected_run_id"] = selected_run_id
        selected_run = get_research_run(guard.conn, selected_run_id) or {}
        progress = get_run_progress(guard.conn, selected_run_id)
        render_current_run_summary_panel(guard, selected_run_id, "run_monitor_summary")
        render_where_records_go()
        render_brave_usage_panel(guard, run_id=selected_run_id, key_suffix="run_monitor")
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Run ID", selected_run_id)
        col2.metric("Status", progress.get("run_status") or "")
        col3.metric("Elapsed min", progress.get("elapsed_minutes") or 0)
        col4.metric("Completed tasks", progress.get("tasks_completed") or 0)
        col5.metric("Target progress", f"{progress.get('progress_toward_target') or 0}/{progress.get('target_verified_leads') or 0}")
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Tasks failed", progress.get("tasks_failed") or 0)
        col2.metric("Candidates reviewed", progress.get("items_processed") or selected_run.get("pages_visited") or 0)
        col3.metric("New/updated", (progress.get("new_records_created") or 0) + (progress.get("existing_records_updated") or 0))
        col4.metric("Duplicates skipped", progress.get("duplicates_skipped") or 0)
        col5.metric("Rejected", selected_run.get("rejected_count") or 0)
        st.write(f"**Current task:** {progress.get('current_task') or progress.get('current_task_id') or 'None'}")
        if progress.get("last_error_summary"):
            st.warning(f"Recent issue: {progress['last_error_summary']}")
        col_pause, col_resume, col_stop, col_logs = st.columns(4)
        with col_pause:
            if st.button("Pause", key="pause_run"):
                pause_run(guard.conn, selected_run_id, notes="Paused from dashboard.")
                st.success("Run paused.")
        with col_resume:
            if st.button("Resume", key="resume_run"):
                resume_run(guard.conn, selected_run_id)
                st.success("Run resumed. Click Start Run to continue processing pending tasks.")
        with col_stop:
            if st.button("Stop", key="stop_run"):
                stop_run(guard.conn, selected_run_id, notes="Stopped from dashboard.")
                st.warning("Run stopped.")
        with col_logs:
            if st.button("View Logs", key="view_run_logs"):
                st.session_state["show_run_logs"] = not st.session_state.get("show_run_logs", False)
        if st.session_state.get("show_run_logs"):
            st.dataframe(pd.DataFrame(list_logs(guard.conn, limit=80)), width="stretch", hide_index=True)

        render_run_yield_report(guard, selected_run_id)

        st.subheader("Search Task Queue")
        tasks = list_search_tasks(guard.conn, run_id=selected_run_id, limit=500)
        if tasks:
            task_rows = [
                {
                    "task_id": task.get("task_id"),
                    "state/city": " / ".join(str(task.get(key) or "") for key in ["state_region", "city"] if task.get(key)),
                    "target_type": task.get("target_type"),
                    "query": task.get("final_query"),
                    "status": task.get("status"),
                    "attempts": f"{task.get('attempt_count') or 0}/{task.get('max_attempts') or 0}",
                    "leads_found": task.get("leads_found"),
                    "duplicates": task.get("duplicate_count"),
                    "rejected": task.get("rejected_count"),
                    "quality_score": task.get("quality_score"),
                    "last_error": task.get("last_error"),
                    "priority": task.get("priority"),
                }
                for task in tasks
            ]
            st.dataframe(pd.DataFrame(task_rows), width="stretch", hide_index=True)
            task_options = {f"{task['task_id']} - {task['final_query'][:80]}": task for task in tasks}
            selected_task_label = st.selectbox("Task actions", list(task_options.keys()))
            selected_task = task_options[selected_task_label]
            task_id = int(selected_task["task_id"])
            col_retry, col_skip, col_up, col_down = st.columns(4)
            with col_retry:
                if st.button("Retry Task"):
                    update_search_task(guard.conn, task_id, status="pending", last_error="")
                    st.success("Task set to pending.")
            with col_skip:
                if st.button("Skip Task"):
                    update_search_task(guard.conn, task_id, status="skipped", last_error="Skipped from dashboard.")
                    st.warning("Task skipped.")
            with col_up:
                if st.button("Increase Priority"):
                    update_search_task(guard.conn, task_id, priority=int(selected_task.get("priority") or 50) + 10)
                    st.success("Priority increased.")
            with col_down:
                if st.button("Lower Priority"):
                    update_search_task(guard.conn, task_id, priority=max(0, int(selected_task.get("priority") or 50) - 10))
                    st.info("Priority lowered.")
        else:
            st.info("No search tasks for this run.")

with tab_scheduler:
    guard = get_guard()
    scheduler = ResearchScheduler(guard)
    st.header("Long-Run Scheduler")
    st.info(
        "Scheduler sessions use the existing queue, checkpoint, dedupe, and export memory. "
        "They do not send outreach and do not use private accounts or restricted sources."
    )

    progress = scheduler.progress()
    selected_scheduler_run_id = int(st.session_state.get("selected_run_id") or progress.get("last_run_id") or 0)
    runs = list_research_runs(guard.conn, include_legacy=False, limit=100)
    run_options = {"Auto / last active run": 0}
    run_options.update(
        {
            f"{run['run_id']} - {run['run_name']} ({run['status']})": int(run["run_id"])
            for run in runs
        }
    )
    default_run_label = next(
        (label for label, run_id in run_options.items() if run_id == selected_scheduler_run_id),
        "Auto / last active run",
    )
    selected_scheduler_label = st.selectbox(
        "Session run",
        list(run_options.keys()),
        index=list(run_options.keys()).index(default_run_label),
        key="scheduler_selected_run",
    )
    selected_scheduler_run_id = run_options[selected_scheduler_label] or None

    st.subheader("Scheduler Settings")
    with st.form("scheduler_settings_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            scheduler_enabled = st.toggle(
                "Enable Scheduler",
                value=bool(progress.get("scheduler_enabled")),
            )
            target_record_count = st.number_input(
                "Target record count",
                min_value=1,
                max_value=10000,
                value=int(progress.get("target_record_count") or 100),
                step=25,
            )
            max_runtime_minutes_per_session = st.number_input(
                "Max runtime minutes per session",
                min_value=1,
                max_value=720,
                value=int(progress.get("max_runtime_minutes_per_session") or 180),
                step=15,
            )
        with col2:
            max_tasks_per_session = st.number_input(
                "Max tasks per session",
                min_value=1,
                max_value=2000,
                value=int(progress.get("max_tasks_per_session") or 300),
                step=25,
            )
            max_records_processed_per_session = st.number_input(
                "Max records processed per session",
                min_value=1,
                max_value=20000,
                value=int(progress.get("max_records_processed_per_session") or 2000),
                step=100,
            )
            max_consecutive_failures = st.number_input(
                "Max consecutive failures",
                min_value=1,
                max_value=100,
                value=int(progress.get("max_consecutive_failures") or 10),
                step=1,
            )
        with col3:
            auto_pause_when_target_reached = st.checkbox(
                "Auto-pause when target reached",
                value=bool(progress.get("auto_pause_when_target_reached", True)),
            )
            auto_resume_next_session = st.checkbox(
                "Auto-resume next session",
                value=bool(progress.get("auto_resume_next_session", False)),
            )
            skip_unchanged_records = st.checkbox(
                "Skip unchanged records",
                value=bool(progress.get("skip_unchanged_records", True)),
            )
            skip_previously_exported_records = st.checkbox(
                "Skip previously exported records",
                value=bool(progress.get("skip_previously_exported_records", True)),
            )
        if st.form_submit_button("Save Scheduler Settings"):
            saved = scheduler.save_settings(
                scheduler_enabled=scheduler_enabled,
                target_record_count=int(target_record_count),
                max_runtime_minutes_per_session=float(max_runtime_minutes_per_session),
                max_tasks_per_session=int(max_tasks_per_session),
                max_records_processed_per_session=int(max_records_processed_per_session),
                max_consecutive_failures=int(max_consecutive_failures),
                auto_pause_when_target_reached=auto_pause_when_target_reached,
                auto_resume_next_session=auto_resume_next_session,
                skip_unchanged_records=skip_unchanged_records,
                skip_previously_exported_records=skip_previously_exported_records,
            )
            st.success(f"Scheduler settings saved. Status: {saved.get('status')}")

    st.subheader("Session Progress")
    progress = scheduler.progress()
    run_progress = progress.get("run_progress") or {}
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Scheduler Status", progress.get("status") or "disabled")
    m2.metric("Current Verified", progress.get("current_verified_count") or 0)
    m3.metric("Target Remaining", progress.get("target_remaining") or 0)
    m4.metric("Completed Sessions", progress.get("completed_sessions") or 0)
    m5.metric("Failures", progress.get("failures_count") or 0)
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Queue Tasks Done", run_progress.get("tasks_completed") or 0)
    m2.metric("Queue Tasks Failed", run_progress.get("tasks_failed") or 0)
    m3.metric("Records Processed", progress.get("processed_records_count") or run_progress.get("items_processed") or 0)
    m4.metric("Duplicate Skip Count", progress.get("skipped_duplicates_count") or 0)
    m5.metric("Previously Exported Skip Count", progress.get("skipped_unchanged_count") or 0)

    st.caption(
        "Fresh-only rule is on by default: unchanged previously exported records, duplicate child rows, and completed items are skipped."
    )
    with st.expander("Overnight one-shot scheduling", expanded=False):
        st.write(
            "Use Windows Task Scheduler to launch one bounded scheduler session after hours. "
            "Each launch respects the same runtime, task, item, API budget, checkpoint, dedupe, and fresh-only rules."
        )
        st.code(r"powershell -ExecutionPolicy Bypass -File .\scripts\register_overnight_task.ps1 -At 22:00")
        st.caption("This is not a 24/7 loop. The scheduled script runs one session, saves a yield report, then exits.")
    col_start, col_pause, col_resume, col_stop = st.columns(4)
    with col_start:
        if st.button("Start Session", type="primary"):
            result = scheduler.start_session(selected_run_id=selected_scheduler_run_id, confirmed=True)
            st.success(f"Session status: {result.get('status')}. {result.get('reason') or ''}")
    with col_pause:
        if st.button("Pause Session"):
            state = scheduler.pause_session()
            st.info(f"Scheduler status: {state.get('status')}")
    with col_resume:
        if st.button("Resume Session"):
            result = scheduler.resume_session(confirmed=True)
            st.success(f"Session status: {result.get('status')}.")
    with col_stop:
        if st.button("Stop Session"):
            state = scheduler.stop_session()
            st.warning(f"Scheduler status: {state.get('status')}")

    if progress.get("last_run_id"):
        st.subheader("Queue Progress")
        tasks = list_search_tasks(guard.conn, run_id=int(progress["last_run_id"]), limit=500)
        if tasks:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "task_id": task.get("task_id"),
                            "city": task.get("city"),
                            "target_type": task.get("target_type"),
                            "query": task.get("final_query"),
                            "status": task.get("status"),
                            "attempts": f"{task.get('attempt_count') or 0}/{task.get('max_attempts') or 0}",
                            "leads_found": task.get("leads_found"),
                            "duplicates": task.get("duplicate_count"),
                            "rejected": task.get("rejected_count"),
                            "quality_score": task.get("quality_score"),
                        }
                        for task in tasks
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No queued tasks for the scheduler's current run.")

with tab_leads:
    guard = get_guard()
    st.header("Discovered Leads")
    _lead_run_mode, selected_leads_run_id = render_run_selector(guard, "leads_run_selector")
    render_current_run_summary_panel(guard, selected_leads_run_id, "leads_summary")
    render_where_records_go()
    status_filter = st.selectbox(
        "Filter by status",
        ["all", "new", "researched", "needs_review", "approved", "rejected", "exported"],
    )
    records = get_full_lead_records(guard.conn, None if status_filter == "all" else status_filter)
    records = filter_records_by_run(records, selected_leads_run_id)
    dataframe = records_to_dataframe(records, selected_run_id=selected_leads_run_id)
    st.dataframe(dataframe, width="stretch", hide_index=True)
    with st.expander("Advanced details", expanded=False):
        st.dataframe(records_to_advanced_dataframe(records, selected_run_id=selected_leads_run_id), width="stretch", hide_index=True)

with tab_intelligence:
    guard = get_guard()
    st.header("CEO Account Intelligence")
    records = get_full_lead_records(guard.conn)
    total = len(records)
    tier_1 = [record for record in records if record.get("lead", {}).get("lead_tier") == "Tier 1: Contact immediately"]
    tier_2 = [record for record in records if record.get("lead", {}).get("lead_tier") == "Tier 2: Good lead, review manually"]
    needs_review = [record for record in records if record.get("lead", {}).get("status") == LeadStatus.NEEDS_REVIEW.value]
    rejected = [record for record in records if record.get("lead", {}).get("status") == LeadStatus.REJECTED.value]
    reactivated_hot = [record for record in records if _lead_reactivated_hot(record.get("lead", {}))]

    st.subheader("Research Run Summary")
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Total researched", total)
    m2.metric("Tier 1", len(tier_1))
    m3.metric("Tier 2", len(tier_2))
    m4.metric("Needs review", len(needs_review))
    m5.metric("Rejected", len(rejected))
    m6.metric("🔥 Reactivated", len(reactivated_hot))

    if reactivated_hot:
        st.success(f"🔥 Reactivated: {len(reactivated_hot)} lead(s) have newly observed launch/register-interest content.")

    st.subheader("Tier 1 Leads")
    st.dataframe(records_to_dataframe(tier_1), width="stretch", hide_index=True)

    st.subheader("Needs Manual Review")
    st.dataframe(records_to_dataframe(needs_review), width="stretch", hide_index=True)

    with st.expander("Rejected Leads", expanded=False):
        st.dataframe(records_to_dataframe(rejected), width="stretch", hide_index=True)

    if records:
        options = {
            f"{record.get('lead', {}).get('id')} - {record.get('lead', {}).get('business_name')}": record
            for record in records
        }
        selected = st.selectbox("Open account intelligence", list(options.keys()))
        record = options[selected]
        lead = record.get("lead", {})
        score = record.get("score", {})
        if _lead_reactivated_hot(lead):
            st.markdown("### 🔥 Reactivated Hot")
            st.caption("New launch/register-interest style content appeared since the previous research pass.")

        st.subheader("Account Brief")
        st.write(lead.get("account_brief") or "No account brief generated yet.")
        st.write(f"**Tier:** {lead.get('lead_tier') or 'Not scored'}")
        st.write(f"**ICP Fit:** {lead.get('icp_fit_score') or ''} {lead.get('icp_fit_grade') or ''}")
        st.write(f"**Best Offer Match:** {lead.get('best_offer_match') or ''}")
        st.write(f"**Why This Offer:** {lead.get('why_this_offer') or ''}")
        st.write(f"**Expected Impact:** {lead.get('expected_business_impact') or ''}")

        st.subheader("Sales Strategy")
        st.write(f"**First message:** {lead.get('first_outreach_message') or lead.get('suggested_first_message') or ''}")
        st.write(f"**Follow-up 1:** {lead.get('follow_up_message_1') or ''}")
        st.write(f"**Follow-up 2:** {lead.get('follow_up_message_2') or ''}")
        st.write(f"**Discovery opener:** {lead.get('discovery_call_opener') or ''}")
        questions = lead.get("discovery_questions") or []
        if questions:
            st.write("**Discovery questions:**")
            for question in questions:
                st.write(f"- {question}")
        st.write(f"**Likely objection:** {lead.get('likely_objection') or ''}")
        st.write(f"**Response:** {lead.get('objection_response') or ''}")

        st.subheader("Score Breakdown")
        col1, col2, col3 = st.columns(3)
        col1.metric("Data confidence", lead.get("data_confidence_score") or 0)
        col2.metric("Contact confidence", lead.get("contact_confidence_score") or 0)
        col3.metric("Opportunity confidence", lead.get("sales_opportunity_confidence_score") or 0)
        st.json(score.get("score_breakdown") or {}, expanded=False)
        flags = lead.get("do_not_contact_flags") or []
        if isinstance(flags, str):
            flags = [] if flags.strip() in {"", "[]"} else [flags]
        if flags:
            st.warning("Do-not-contact flags: " + ", ".join(str(flag) for flag in flags))

        st.subheader("Evidence Viewer")
        st.dataframe(pd.DataFrame(record.get("evidence") or []), width="stretch", hide_index=True)
        st.subheader("Trigger Evidence")
        render_meta_ad_check_result(record)
        st.dataframe(pd.DataFrame(record.get("triggers") or []), width="stretch", hide_index=True)
    else:
        st.info("No account intelligence records yet. Run research first.")

    st.subheader("CEO Report Export")
    if st.button("Export CEO Report", type="primary"):
        try:
            exporter = ExportAgent(guard)
            path = exporter.export_ceo_report()
            st.session_state["last_export_path"] = str(path)
            st.success(f"CEO report created: {path}")
        except Exception as exc:
            st.error(f"CEO report export failed: {exc}")

with tab_social:
    guard = get_guard()
    st.header("Social Enrichment")
    records = get_full_lead_records(guard.conn)
    filter_choice = st.selectbox(
        "Filter",
        [
            "all",
            "has company LinkedIn",
            "has Instagram",
            "has decision-maker LinkedIn candidate",
            "needs social review",
            "social verified",
        ],
    )
    if filter_choice == "has company LinkedIn":
        records = [record for record in records if record.get("lead", {}).get("company_linkedin_url")]
    elif filter_choice == "has Instagram":
        records = [record for record in records if record.get("lead", {}).get("company_instagram_url")]
    elif filter_choice == "has decision-maker LinkedIn candidate":
        records = [record for record in records if record.get("lead", {}).get("decision_maker_linkedin_url")]
    elif filter_choice == "needs social review":
        records = [
            record
            for record in records
            if record.get("lead", {}).get("social_enrichment_status") == "found_needs_review"
            or record.get("lead", {}).get("decision_maker_profile_status") == "needs_manual_review"
        ]
    elif filter_choice == "social verified":
        records = [record for record in records if record.get("lead", {}).get("social_enrichment_status") == "found_verified"]

    st.dataframe(records_to_dataframe(records), width="stretch", hide_index=True)
    if records:
        options = {f"{record.get('lead', {}).get('id')} - {record.get('lead', {}).get('business_name')}": record for record in records}
        selected = st.selectbox("Select lead for social review", list(options.keys()))
        record = options[selected]
        lead = record.get("lead", {})
        lead_id = int(lead["id"])
        st.subheader("Verified / Candidate Links")
        social_rows = [
            {"field": "Company LinkedIn", "url": lead.get("company_linkedin_url"), "confidence": lead.get("company_linkedin_confidence")},
            {"field": "Company Instagram", "url": lead.get("company_instagram_url"), "confidence": lead.get("company_instagram_confidence")},
            {"field": "Company Facebook", "url": lead.get("company_facebook_url"), "confidence": lead.get("company_facebook_confidence")},
            {"field": "Company X/Twitter", "url": lead.get("company_x_url"), "confidence": lead.get("company_x_confidence")},
            {"field": "Company YouTube", "url": lead.get("company_youtube_url"), "confidence": lead.get("company_youtube_confidence")},
            {"field": "Decision Maker LinkedIn", "url": lead.get("decision_maker_linkedin_url"), "confidence": lead.get("decision_maker_linkedin_confidence")},
            {"field": "Decision Maker Instagram", "url": lead.get("decision_maker_instagram_url"), "confidence": lead.get("decision_maker_instagram_confidence")},
            {"field": "Leadership Page", "url": lead.get("public_leadership_page_url"), "confidence": ""},
        ]
        st.dataframe(pd.DataFrame([row for row in social_rows if row["url"]]), width="stretch", hide_index=True)
        st.write(f"**Status:** {lead.get('social_enrichment_status') or 'not_started'}")
        st.write(f"**Decision-maker profile status:** {lead.get('decision_maker_profile_status') or 'not_found'}")
        st.write(f"**Evidence/notes:** {lead.get('social_enrichment_notes') or ''}")

        confirmed_social = render_permission(guard, "social_enrichment", f"social_{lead_id}")
        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("Re-run Social Enrichment"):
                if not confirmed_social:
                    st.error("Confirm the social enrichment safety check before running.")
                else:
                    result = SocialEnrichmentAgent(guard).enrich_lead(lead_id, confirmed=True, use_search=True)
                    st.success(f"Social enrichment status: {result.get('social_enrichment_status')}")
        with col2:
            if st.button("Approve Decision Profile"):
                from app.core.database import update_lead_fields

                update_lead_fields(guard.conn, lead_id, {"decision_maker_profile_status": "approved"})
                st.success("Decision-maker profile approved for export.")
        with col3:
            if st.button("Reject Decision Profile"):
                from app.core.database import update_lead_fields

                update_lead_fields(
                    guard.conn,
                    lead_id,
                    {
                        "decision_maker_profile_status": "rejected",
                        "decision_maker_linkedin_url": "",
                        "decision_maker_instagram_url": "",
                    },
                )
                st.warning("Decision-maker profile rejected.")
    else:
        st.info("No leads match this social enrichment filter.")

with tab_review:
    guard = get_guard()
    st.header("Human Review")
    _review_run_mode, selected_review_run_id = render_run_selector(guard, "review_run_selector")
    render_current_run_summary_panel(guard, selected_review_run_id, "review_summary")
    render_where_records_go()
    all_records = filter_records_by_run(get_full_lead_records(guard.conn), selected_review_run_id)
    review_group = st.selectbox(
        "Lead group",
        [
            "All leads",
            "Reactivated Hot",
            "New in this run",
            "Seen before",
            "Updated since export",
            "Already exported",
            "Needs manual review",
            "Ready for manual outreach",
            "Rejected",
            "Archived",
            "Do not export",
        ],
        key="review_group_filter",
    )

    def _lead_matches_review_group(record: dict) -> bool:
        lead = record.get("lead", {})
        if review_group == "All leads":
            return True
        if review_group == "Reactivated Hot":
            return _lead_reactivated_hot(lead)
        if review_group == "New in this run":
            return bool(selected_review_run_id) and int(lead.get("first_seen_run_id") or 0) == selected_review_run_id
        if review_group == "Seen before":
            return bool(selected_review_run_id) and int(lead.get("first_seen_run_id") or 0) != selected_review_run_id
        if review_group == "Updated since export":
            return lead.get("updated_since_last_export") in {True, 1, "1", "true"}
        if review_group == "Already exported":
            return lead.get("export_status") == "exported" or bool(lead.get("last_exported_at"))
        if review_group == "Needs manual review":
            return lead.get("status") == LeadStatus.NEEDS_REVIEW.value
        if review_group == "Ready for manual outreach":
            return (
                lead.get("status") in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}
                and lead.get("lead_tier") in {"Tier 1: Contact immediately", "Tier 2: Good lead, review manually"}
                and lead.get("export_status") not in {"do_not_export", "archived"}
                and lead.get("is_archived") not in {True, 1, "1", "true"}
            )
        if review_group == "Rejected":
            return lead.get("status") == LeadStatus.REJECTED.value
        if review_group == "Archived":
            return lead.get("is_archived") in {True, 1, "1", "true"} or lead.get("export_status") == "archived"
        if review_group == "Do not export":
            return lead.get("export_status") == "do_not_export"
        return True

    filtered_records = sorted(
        [record for record in all_records if _lead_matches_review_group(record)],
        key=lambda record: 0 if _lead_reactivated_hot(record.get("lead", {})) else 1,
    )
    if filtered_records:
        st.dataframe(records_to_dataframe(filtered_records, selected_run_id=selected_review_run_id), width="stretch", hide_index=True)
        with st.expander("Advanced details", expanded=False):
            st.dataframe(records_to_advanced_dataframe(filtered_records, selected_run_id=selected_review_run_id), width="stretch", hide_index=True)
    leads = [record.get("lead", {}) for record in filtered_records]
    if not leads:
        st.info("No leads match this review group.")
    else:
        lead_options = {
            f"{lead['id']} - {lead.get('clean_company_name') or lead.get('business_name')}": int(lead["id"])
            for lead in leads
            if lead.get("id")
        }
        selected_label = st.selectbox("Select lead", list(lead_options.keys()))
        lead_id = lead_options[selected_label]
        records = get_full_lead_records(guard.conn, lead_ids=[lead_id])
        if records:
            record = records[0]
            st.json(record, expanded=False)
            with st.expander("Evidence and source notes", expanded=False):
                evidence = record.get("evidence") or []
                if evidence:
                    st.dataframe(pd.DataFrame(evidence), width="stretch", hide_index=True)
                else:
                    st.caption("No structured evidence records are stored for this lead yet.")
                lead_meta = record.get("lead", {})
                st.write(f"**Source URLs:** {lead_meta.get('source_urls') or lead_meta.get('source_url') or ''}")
                st.write(f"**Validation notes:** {lead_meta.get('validation_notes') or ''}")
                st.write(f"**Export quality:** {lead_meta.get('export_quality_status') or ''} {lead_meta.get('export_quality_notes') or ''}")

        st.subheader("Edit Lead")
        lead = get_lead(guard.conn, lead_id) or {}
        with st.form("edit_lead_form"):
            col1, col2 = st.columns(2)
            with col1:
                business_name = st.text_input("Business Name", lead.get("business_name") or "")
                category = st.text_input("Category", lead.get("category") or "")
                website = st.text_input("Website", lead.get("website") or "")
                city = st.text_input("City", lead.get("city") or "")
            with col2:
                area = st.text_input("Area", lead.get("area") or "")
                public_email = st.text_input("Public Email", lead.get("public_email") or "")
                public_phone = st.text_input("Public Phone", lead.get("public_phone") or "")
                whatsapp_link = st.text_input("WhatsApp", lead.get("whatsapp_link") or "")
                decision_maker_name = st.text_input("Decision Maker Name", lead.get("decision_maker_name") or "")
                decision_maker_title = st.text_input("Decision Maker Title", lead.get("decision_maker_title") or "")
                decision_maker_public_email = st.text_input(
                    "Public Decision-Maker Email",
                    lead.get("decision_maker_public_email") or "",
                )
                decision_maker_public_phone = st.text_input(
                    "Public Decision-Maker Phone",
                    lead.get("decision_maker_public_phone") or "",
                )
            notes = st.text_area("Notes", lead.get("notes") or "")
            save_edit = st.form_submit_button("Save Edits")
        if save_edit:
            reviewer = HumanReviewAgent(guard)
            reviewer.edit(
                lead_id,
                {
                    "business_name": business_name,
                    "category": category,
                    "website": website,
                    "city": city,
                    "area": area,
                    "public_email": public_email,
                    "public_phone": public_phone,
                    "whatsapp_link": whatsapp_link,
                    "decision_maker_name": decision_maker_name,
                    "decision_maker_title": decision_maker_title,
                    "decision_maker_public_email": decision_maker_public_email,
                    "decision_maker_public_phone": decision_maker_public_phone,
                    "notes": notes,
                },
                notes="Lead edited in dashboard.",
            )
            st.success("Lead updated.")

        st.subheader("Review Decision")
        review_notes = st.text_input("Review notes / rejection reason")
        col1, col2, col3, col4, col5, col6, col7 = st.columns(7)
        reviewer = HumanReviewAgent(guard)
        with col1:
            if st.button("Approve", type="primary"):
                reviewer.approve(lead_id, review_notes)
                st.success("Lead approved.")
        with col2:
            if st.button("Reject"):
                reviewer.reject(lead_id, review_notes)
                st.warning("Lead rejected.")
        with col3:
            if st.button("Needs More Research"):
                reviewer.needs_more_research(lead_id, review_notes)
                st.info("Lead marked for more research.")
        with col4:
            confirm_audit = render_permission(guard, "public_website", f"review_{lead_id}")
            if st.button("Re-run Audit"):
                if not confirm_audit:
                    st.error("Confirm the public website safety check before re-running the audit.")
                else:
                    WebsiteAuditAgent(guard).audit_lead(lead_id, confirmed=True)
                    st.success("Audit re-run completed.")
        with col5:
            confirm_decision = render_permission(guard, "decision_maker_research", f"decision_{lead_id}")
            if st.button("Research Decision Maker"):
                if not confirm_decision:
                    st.error("Confirm the decision-maker safety check before researching.")
                else:
                    result = DecisionMakerAgent(guard).research_lead(lead_id, confirmed=True)
                    st.success(f"Decision-maker research status: {result.get('status')}")
        with col6:
            if st.button("Archive"):
                update_lead_fields(
                    guard.conn,
                    lead_id,
                    {"is_archived": True, "export_status": "archived", "notes": review_notes or "Archived from dashboard."},
                )
                st.warning("Lead archived.")
        with col7:
            if st.button("Do Not Export"):
                update_lead_fields(
                    guard.conn,
                    lead_id,
                    {"export_status": "do_not_export", "notes": review_notes or "Marked do_not_export from dashboard."},
                )
                st.info("Lead marked do_not_export.")

        confirm_social_review = render_permission(guard, "social_enrichment", f"review_social_{lead_id}")
        confirm_public_review = render_permission(guard, "public_website", f"review_enrichment_audit_{lead_id}")
        if st.button("Re-run Enrichment / Review", key=f"rerun_enrichment_review_{lead_id}"):
            if not confirm_social_review or not confirm_public_review:
                st.error("Confirm both public social and public website safety checks before re-running enrichment.")
            else:
                SocialEnrichmentAgent(guard).enrich_lead(lead_id, confirmed=True, use_search=False)
                WebsiteAuditAgent(guard).audit_lead(lead_id, confirmed=True)
                st.success("Public enrichment and website review re-run completed.")

        st.subheader("Bulk Approval")
        candidate_ids = [int(lead["id"]) for lead in list_leads(guard.conn) if lead["status"] in {"researched", "needs_review", "new"}]
        bulk_ids = st.multiselect("Lead IDs to approve", candidate_ids)
        if st.button("Bulk Approve Selected"):
            for selected_id in bulk_ids:
                reviewer.approve(selected_id, "Bulk approved in dashboard.")
            st.success(f"Approved {len(bulk_ids)} leads.")

with tab_exports:
    guard = get_guard()
    st.header("Fresh Lead Exports")
    st.info(
        "Main exports are run-scoped and idempotent. Rejected, archived, duplicate, weak, and unchanged old leads "
        "are excluded unless you explicitly choose a re-export scope."
    )
    _export_run_mode, selected_export_run_id = render_run_selector(guard, "export_run_selector")
    render_current_run_summary_panel(guard, selected_export_run_id, "export_summary")
    render_where_records_go()

    scope_labels = {label: scope for scope, label in EXPORT_SCOPE_LABELS.items()}
    selected_scope_label = st.selectbox(
        "Export option",
        list(scope_labels.keys()),
        index=list(scope_labels.keys()).index(EXPORT_SCOPE_LABELS["current_run_only"]),
    )
    export_scope = scope_labels[selected_scope_label]
    st.info(EXPORT_SCOPE_EXPLANATIONS[export_scope])
    st.caption(
        "Old records included: "
        + ("Yes" if export_scope_includes_old_records(export_scope) else "No")
        + " | Already exported unchanged records included: "
        + ("Yes" if export_scope_includes_previously_exported(export_scope, False) else "No")
    )
    allow_reexport = False
    selected_export_ids: list[int] = []
    if export_scope == "selected_leads_only":
        selectable_records = get_full_lead_records(guard.conn)
        selected_export_ids = st.multiselect(
            "Selected lead IDs",
            [int(record.get("lead", {}).get("id")) for record in selectable_records if record.get("lead", {}).get("id")],
            key="selected_export_lead_ids",
        )
        allow_reexport = st.checkbox("Allow re-export of selected unchanged leads", value=False)
    elif export_scope == "all_approved_reexport":
        st.warning("This includes previously exported leads again. Use only when you intentionally want a full re-export.")
        allow_reexport = st.checkbox("I understand this will re-export old approved leads", value=False)
    st.caption(
        "Old records included after confirmation: "
        + ("Yes" if export_scope_includes_old_records(export_scope) else "No")
        + " | Already exported unchanged records included after confirmation: "
        + ("Yes" if export_scope_includes_previously_exported(export_scope, allow_reexport) else "No")
    )

    try:
        if export_scope == "current_run_only" and selected_export_run_id is None:
            raise ValueError("Choose Latest Run or a Specific Run ID for 'Export this run only'.")
        candidate_records = candidate_records_for_export_scope(
            guard.conn,
            export_scope=export_scope,
            selected_run_id=selected_export_run_id or None,
            selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
        )
        preview_records = get_leads_for_export(
            guard.conn,
            export_scope=export_scope,
            selected_run_id=selected_export_run_id or None,
            selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
            allow_reexport=allow_reexport,
        )
        preview_summary = build_export_preview_summary(candidate_records, preview_records, selected_export_run_id or None)
    except PermissionError as exc:
        preview_records = []
        preview_summary = {}
        st.warning(str(exc))
    except Exception as exc:
        preview_records = []
        preview_summary = {}
        st.error(f"Could not build export preview: {exc}")

    st.subheader("Export Preview")
    if preview_summary:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Selected Run ID", preview_summary.get("selected_run_id") or "None")
        col2.metric("Total records selected", preview_summary.get("total_records_selected", 0))
        col3.metric("New records", preview_summary.get("new_records", 0))
        col4.metric("Existing reused records", preview_summary.get("existing_reused_records", 0))
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Updated records", preview_summary.get("updated_records", 0))
        col2.metric("Already exported skipped", preview_summary.get("already_exported_records_skipped", 0))
        col3.metric("Rejected skipped", preview_summary.get("rejected_records_skipped", 0))
        col4.metric("Duplicate/blocked skipped", (preview_summary.get("duplicate_child_rows_skipped", 0) + preview_summary.get("archived_do_not_export_skipped", 0)))
    if preview_records:
        st.dataframe(records_to_dataframe(preview_records, selected_run_id=selected_export_run_id or None), width="stretch", hide_index=True)
        with st.expander("Advanced details", expanded=False):
            st.dataframe(records_to_advanced_dataframe(preview_records, selected_run_id=selected_export_run_id or None), width="stretch", hide_index=True)
    else:
        st.info("No qualified fresh leads match this export scope yet.")

    export_disabled = not preview_records or (export_scope == "all_approved_reexport" and not allow_reexport)
    exporter = ExportAgent(guard)
    st.subheader("Generate Export")
    st.caption("Clean human-use export only: no debug fields, raw scores, uncertain decision-maker data, or rejected records.")
    export_type = st.selectbox(
        "Export type",
        [
            "Sales Action CSV",
            "Sales Action DOCX",
            "Simple Sales CSV",
            "Simple Sales DOCX",
            "Internal Research CSV",
            "CEO Report DOCX",
        ],
    )
    if st.button("Generate Export", type="primary", disabled=export_disabled):
        try:
            if export_type == "Sales Action CSV":
                path = exporter.export_sales_action(
                    "csv",
                    export_scope=export_scope,
                    selected_run_id=selected_export_run_id or None,
                    selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
                    allow_reexport=allow_reexport,
                )
            elif export_type == "Sales Action DOCX":
                path = exporter.export_sales_action(
                    "docx",
                    export_scope=export_scope,
                    selected_run_id=selected_export_run_id or None,
                    selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
                    allow_reexport=allow_reexport,
                )
            elif export_type == "Simple Sales CSV":
                path = exporter.export_simple_sales(
                    "csv",
                    export_scope=export_scope,
                    selected_run_id=selected_export_run_id or None,
                    selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
                    allow_reexport=allow_reexport,
                )
            elif export_type == "Simple Sales DOCX":
                path = exporter.export_simple_sales(
                    "docx",
                    export_scope=export_scope,
                    selected_run_id=selected_export_run_id or None,
                    selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
                    allow_reexport=allow_reexport,
                )
            elif export_type == "Internal Research CSV":
                path = exporter.export_internal_research(
                    export_scope=export_scope,
                    selected_run_id=selected_export_run_id or None,
                    selected_lead_ids=selected_export_ids if export_scope == "selected_leads_only" else None,
                    allow_reexport=allow_reexport,
                )
            else:
                path = exporter.export_ceo_report(selected_run_id=selected_export_run_id or None)
            st.session_state["last_export_path"] = str(path)
            st.success(f"Export generated: {path.name}")
        except Exception as exc:
            st.error(f"Export failed: {exc}")

    if exporter.last_export_summary:
        st.caption(
            "Export summary: "
            f"{exporter.last_export_summary.get('exported', 0)} exported, "
            f"{exporter.last_export_summary.get('skipped_quality_failed', 0)} skipped by quality gates."
        )

    last_export_path = st.session_state.get("last_export_path")
    if last_export_path:
        export_path = Path(last_export_path)
        if export_path.exists() and export_path.stat().st_size > 0:
            mime_by_suffix = {
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".csv": "text/csv",
                ".json": "application/json",
                ".md": "text/markdown",
            }
            st.download_button(
                "Download Lead Document",
                data=export_path.read_bytes(),
                file_name=export_path.name,
                mime=mime_by_suffix.get(export_path.suffix.lower(), "application/octet-stream"),
                type="primary",
            )
            st.caption(f"File size: {export_path.stat().st_size} bytes")
        else:
            st.error("Export file is missing or empty. Create the export again.")

    st.subheader("Export History")
    st.dataframe(pd.DataFrame(list_exports(guard.conn)), width="stretch", hide_index=True)

with tab_memory:
    guard = get_guard()
    st.header("Memory")
    st.caption(
        "Visibility into researched domains, query/task history, exports, duplicate merges, skipped records, "
        "cooldowns, archive state, and do_not_export state. This page does not start research or send outreach."
    )

    _memory_run_mode, selected_memory_run_id = render_run_selector(guard, "memory_run_selector")
    render_current_run_summary_panel(guard, selected_memory_run_id, "memory_summary")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        memory_run_id = "" if selected_memory_run_id is None else str(selected_memory_run_id)
        st.text_input("Filter by run_id", value=memory_run_id or "All runs", disabled=True, key="memory_run_filter_display")
    with col2:
        memory_country = st.text_input("Filter by country", value="", key="memory_country_filter")
    with col3:
        memory_city = st.text_input("Filter by city", value="", key="memory_city_filter")
    with col4:
        memory_status = st.text_input("Filter by status", value="", key="memory_status_filter")
    col1, col2, col3 = st.columns(3)
    with col1:
        memory_exported = st.selectbox("Export state", ["all", "exported", "not_exported"], key="memory_export_filter")
    with col2:
        memory_duplicate = st.selectbox("Duplicate/merged", ["all", "merged_only", "non_duplicates"], key="memory_duplicate_filter")
    with col3:
        memory_cooldown = st.selectbox("Cooldown", ["all", "on_cooldown", "no_cooldown", "permanent_skip"], key="memory_cooldown_filter")

    memory_filters = {
        "run_id": memory_run_id,
        "country": memory_country.strip(),
        "city": memory_city.strip(),
        "status": memory_status.strip(),
        "exported": memory_exported,
        "duplicate": memory_duplicate,
        "cooldown": memory_cooldown,
    }
    snapshot = get_memory_snapshot(guard.conn, memory_filters)

    def show_memory_table(title: str, rows: list[dict], columns: list[str]) -> None:
        st.subheader(title)
        display_rows = [{column: row.get(column, "") for column in columns} for row in rows]
        if display_rows:
            st.dataframe(pd.DataFrame(display_rows), width="stretch", hide_index=True)
        else:
            st.info(f"No {title.lower()} records match the selected filters.")

    show_memory_table(
        "Researched Domains",
        snapshot["researched_domains"],
        [
            "domain",
            "first_seen_run_id",
            "last_seen_run_id",
            "last_visited_at",
            "total_visits",
            "last_status",
            "source_type",
            "lead_id",
            "rejection_reason",
            "cooldown_until",
            "cooldown_reason",
            "notes",
        ],
    )

    show_memory_table(
        "Search/Task History",
        snapshot["search_task_history"],
        [
            "task/query label",
            "country",
            "state/region",
            "city",
            "target type",
            "run_id",
            "status",
            "quality_score",
            "useful records found",
            "duplicate count",
            "rejected count",
            "failure count",
            "cooldown_until",
        ],
    )

    show_memory_table(
        "Export History",
        snapshot["export_history"],
        [
            "export_id",
            "run_id",
            "export_scope",
            "file_path",
            "total_exported",
            "includes_previously_exported",
            "created_at",
        ],
    )

    show_memory_table(
        "Duplicate Merge History",
        snapshot["duplicate_merge_history"],
        [
            "canonical_lead_id",
            "merged_from",
            "clean company name",
            "domain",
            "merge notes",
            "quality recalculated at",
            "current status",
        ],
    )

    show_memory_table(
        "Skipped Records",
        snapshot["skipped_records"],
        [
            "item key/domain/company",
            "run_id",
            "skip reason",
            "status",
            "timestamp",
        ],
    )

    st.subheader("Memory Actions")
    col1, col2, col3 = st.columns(3)
    with col1:
        cooldown_options = {}
        cooldown_rows = {}
        for row in snapshot["researched_domains"]:
            if row.get("cooldown_until"):
                label = f"Domain: {row['domain']}"
                cooldown_options[label] = ("domain", row["domain"])
                cooldown_rows[label] = row
        for row in snapshot["search_task_history"]:
            if row.get("cooldown_until"):
                label = f"{row.get('_history_type', 'item').title()}: {str(row.get('task/query label') or '')[:80]}"
                cooldown_options[label] = (row.get("_history_type"), row.get("_history_id"))
                cooldown_rows[label] = row
        if cooldown_options:
            cooldown_label = st.selectbox("Clear cooldown", list(cooldown_options.keys()), key="memory_clear_cooldown")
            memory_type, identifier = cooldown_options[cooldown_label]
            if memory_type == "domain":
                reusable_lead = get_reusable_existing_lead_for_domain(guard.conn, str(identifier))
                if reusable_lead:
                    st.caption("Existing record reused is available for this cooldown domain.")
                    if st.button("View Existing Lead"):
                        records = get_full_lead_records(guard.conn, lead_ids=[int(reusable_lead["canonical_lead_id"])])
                        st.json(records[0] if records else reusable_lead, expanded=False)
                else:
                    st.caption("No reusable canonical lead is available for this cooldown domain.")
            if st.button("Clear Selected Cooldown"):
                clear_memory_cooldown(guard.conn, memory_type, identifier)
                st.success("Cooldown cleared.")
            force_recheck_confirmed = st.checkbox(
                "Confirm force recheck domain; this may use additional search/API and processing budget.",
                key="memory_force_recheck_confirm",
                disabled=memory_type != "domain",
            )
            if st.button("Force Recheck Domain", disabled=memory_type != "domain" or not force_recheck_confirmed):
                clear_memory_cooldown(guard.conn, "domain", identifier)
                st.warning("Cooldown cleared. The next run can recheck this domain and may use additional budget.")
        else:
            st.caption("No cooldown records match the filters.")

    action_leads = [
        lead
        for lead in list_leads(guard.conn)
        if not memory_run_id
        or str(lead.get("first_seen_run_id") or "") == str(memory_run_id)
        or str(lead.get("last_seen_run_id") or "") == str(memory_run_id)
        or str(lead.get("current_run_id") or "") == str(memory_run_id)
    ]
    lead_options = {
        f"{lead['id']} - {lead.get('clean_company_name') or lead.get('business_name')}": int(lead["id"])
        for lead in action_leads
        if lead.get("id")
    }
    with col2:
        if lead_options:
            action_label = st.selectbox("View/manage lead", list(lead_options.keys()), key="memory_action_lead")
            action_lead_id = lead_options[action_label]
            if st.button("View Canonical Lead"):
                records = get_full_lead_records(guard.conn, lead_ids=[action_lead_id])
                st.json(records[0] if records else get_lead(guard.conn, action_lead_id), expanded=False)
            archive_cols = st.columns(2)
            with archive_cols[0]:
                if st.button("Archive Record"):
                    set_lead_archive_status(guard.conn, action_lead_id, True)
                    st.warning("Record archived.")
            with archive_cols[1]:
                if st.button("Unarchive Record"):
                    set_lead_archive_status(guard.conn, action_lead_id, False)
                    st.success("Record unarchived.")
        else:
            st.caption("No lead records match the selected run filter.")
    with col3:
        if lead_options:
            do_not_export_label = st.selectbox("Export flag lead", list(lead_options.keys()), key="memory_export_flag_lead")
            do_not_export_lead_id = lead_options[do_not_export_label]
            if st.button("Mark Do Not Export"):
                set_lead_do_not_export_status(guard.conn, do_not_export_lead_id, True)
                st.info("Record marked do_not_export.")
            confirm_remove_dne = st.checkbox("Confirm remove do_not_export", key="memory_remove_dne_confirm")
            if st.button("Remove Do Not Export", disabled=not confirm_remove_dne):
                set_lead_do_not_export_status(guard.conn, do_not_export_lead_id, False)
                st.success("do_not_export removed.")

with tab_logs:
    guard = get_guard()
    st.header("System Logs")
    st.caption("Every source decision, block, audit, score, review, and export is logged locally.")
    st.dataframe(pd.DataFrame(list_logs(guard.conn, limit=300)), width="stretch", hide_index=True)

with tab_settings:
    st.header("Connector Settings")
    connectors = load_connectors()
    with st.form("connector_settings"):
        updated = {}
        for name, connector in connectors.items():
            st.subheader(connector.display_name)
            enabled = st.checkbox("Enabled", value=connector.enabled, key=f"enabled_{name}")
            rate_limit = st.number_input(
                "Rate limit seconds",
                min_value=0.0,
                max_value=60.0,
                value=float(connector.rate_limit_seconds),
                step=0.5,
                key=f"rate_{name}",
            )
            st.caption(connector.compliance_notes)
            if connector.reason_disabled:
                st.warning(connector.reason_disabled)
            connector.enabled = enabled
            connector.rate_limit_seconds = rate_limit
            updated[name] = connector
        if st.form_submit_button("Save Connector Settings"):
            save_connectors(updated)
            st.success("Connector settings saved.")
