from __future__ import annotations

import pytest
from pathlib import Path


def test_streamlit_app_imports_with_testing_harness():
    st_testing = pytest.importorskip("streamlit.testing.v1")
    app_test = st_testing.AppTest.from_file("app/ui/streamlit_app.py")
    app_test.run(timeout=30)

    assert not app_test.exception
    assert app_test.title[0].value == "Sales Research Agent System"


def test_operator_dashboard_uses_plain_navigation_and_actions():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    for label in ["Dashboard", "Find Leads", "Review Leads", "Draft Builder", "Export", "Runs", "Memory", "Settings"]:
        assert label in source
    assert "Run System Check" in source
    assert "Export this run only" in source
    assert "Advanced details" in source


def test_find_leads_country_city_controls_rerender_without_form_batching():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "operator_find_leads_form" not in source
    assert 'key="find_country"' in source
    assert 'key="find_city"' in source
    assert "find_city_country" in source


def test_find_and_review_flow_shows_current_run_results_and_refreshes_queue():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "Results from this run" in source
    assert 'st.session_state["current_run_id"] = run_id' in source
    assert 'st.session_state["find_show_results_run_id"] = run_id' in source
    assert "No more new leads to review." in source
    assert "Approved / Ready to Export" in source
    assert "st.rerun()" in source
    assert "Go to Review These Leads" in source
    assert "Export This Run" in source


def test_operator_flow_uses_fastapi_control_layer():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "api_create_run(" in source
    assert "api_create_run_plan(" in source
    assert "api_start_run(" in source
    assert "api_run_job_progress(" in source
    assert "api_run_results(" in source
    assert "api_review_queue(" in source
    assert "api_review_action(" in source
    assert "api_export_preview(" in source
    assert "api_generate_export(" in source
    assert "api_run_yield_report(" in source


def test_phase7_background_progress_ui_is_present():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "started in the background" in source
    assert "render_live_progress_poll" in source
    assert "Live progress polling is on" in source
    assert "Background job:" in source


def test_run_completion_feedback_is_visible_and_plain_english():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "def render_run_completion_panel" in source
    assert "Latest Run Outcome" in source
    assert "Run Outcome" in source
    assert "Run Complete" in source
    assert "Records Saved" in source
    assert "Ready / Review" in source
    assert "Rejected" in source
    assert "Brave Requests" in source
    assert "Brave Cost" in source
    assert "Recommended next action:" in source
    assert "Records saved locally under Run ID" in source
    assert "Why this run worked or failed" in source
    assert "notify_run_completion" in source
    assert "st.toast" in source


def test_phase8_run_end_summary_and_local_notification_are_present():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "maybe_show_run_end_summary" in source
    assert "Run Finished - What Happened" in source
    assert "send_local_run_notification" in source
    assert "Usable leads:" in source
    assert "Dismiss summary" in source
    assert "Export this run" in source


def test_find_leads_does_not_auto_show_old_latest_run_results():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "No active search on this page yet" in source
    assert "View latest saved run results" in source
    assert "results_run_id = st.session_state.get(\"find_show_results_run_id\")" in source
    assert "or _latest_run_id(guard)" not in source


def test_find_leads_can_show_recent_running_partial_results():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "_latest_recent_running_run_with_records" in source
    assert "Showing saved partial results as they arrive." in source
    assert "max_runtime + max(5, max_runtime * 0.5)" in source


def test_streamlit_app_does_not_display_search_api_key_status():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "API key configured" not in source
    assert "Search API key" not in source
    assert "masked_api_key" not in source


def test_phase5_review_speed_controls_are_present():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "Batch approve ready records" in source
    assert "Approve Selected Ready Leads" in source
    assert "I reviewed these records and want to approve the selected ready leads." in source
    assert "render_copy_message_button" in source
    assert "navigator.clipboard.writeText" in source
    assert "Copy Message" in source


def test_phase15_operator_speed_controls_are_present():
    source = Path("app/ui/streamlit_app.py").read_text(encoding="utf-8")

    assert "Lead Tier Heatmap" in source
    assert "render_tier_heatmap" in source
    assert "eligible_batch_approval_records" in source
    assert "Review hotkeys" in source
    assert "Enable keyboard-style review buttons" in source
    assert "disabled=not hotkeys_enabled" in source
    assert "render_draft_builder_page" in source
    assert "Approved Tier 1 Drafts" in source
    assert "No emails, DMs, WhatsApp messages, forms, connection requests, or comments are sent by this app." in source
