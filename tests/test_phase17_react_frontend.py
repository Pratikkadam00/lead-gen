from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main_module


FRONTEND = Path("frontend")


def read(path: str) -> str:
    return (FRONTEND / path).read_text(encoding="utf-8")


def read_src() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in (FRONTEND / "src").rglob("*.js*"))


def test_phase17_react_frontend_files_exist():
    for path in [
        "package.json",
        "index.html",
        "src/api.js",
        "src/main.jsx",
        "src/styles.css",
        "src/pages/Dashboard.jsx",
        "src/pages/FindLeads.jsx",
        "src/pages/Review.jsx",
        "src/pages/Pipeline.jsx",
        "src/pages/Export.jsx",
        "src/pages/Runs.jsx",
        "src/pages/Memory.jsx",
        "src/pages/Settings.jsx",
        "src/pages/HealthReport.jsx",
        "src/components/ui.jsx",
        "src/hooks/useToast.js",
        "src/hooks/useKeyboardShortcuts.js",
        "tests/e2e.mjs",
    ]:
        assert (FRONTEND / path).exists(), path


def test_phase17_react_package_has_expected_scripts():
    package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))

    assert package["scripts"]["dev"].startswith("vite")
    assert package["scripts"]["build"] == "vite build"
    assert package["scripts"]["test:e2e"] == "node tests/e2e.mjs"
    assert "react" in package["dependencies"]
    assert "vite" in package["dependencies"]


def test_phase17_react_uses_fastapi_contract_endpoints():
    api_source = read("src/api.js")

    for endpoint in [
        "/system/check",
        "/health/full-report",
        "/brave/status",
        "/runs",
        "/runs/${runId}/plan",
        "/runs/${runId}/start",
        "/runs/${runId}/job/progress",
        "/runs/${runId}/results",
        "/runs/${runId}/yield-report",
        "/review/queue",
        "/leads/${leadId}/review-action",
        "/leads/${leadId}/decision-maker/approve-primary",
        "/outreach/pipeline",
        "/leads/${leadId}/outreach/log-contact",
        "/exports/preview",
        "/exports/generate",
        "/memory",
    ]:
        assert endpoint in api_source


def test_phase17_pages_are_present_and_streamlit_is_not_replaced():
    app_source = read_src()
    readme = Path("README.md").read_text(encoding="utf-8")

    for page in ["Dashboard", "Find Leads", "Review Leads", "Pipeline", "Export", "Runs", "Memory", "Settings", "Health Report"]:
        assert page in app_source
    assert "Streamlit remains available" in readme
    assert "React dashboard preview" in readme


def test_phase17_defaults_to_current_run_only_and_blocks_old_leakage():
    app_source = read_src()
    e2e_source = read("tests/e2e.mjs")

    assert 'useState("current_run_only")' in app_source
    assert "Export this run only" in app_source
    assert "Old records are not shown here unless you explicitly open a run." in app_source
    assert "Old Estates" in e2e_source
    assert "Old lead leaked before a run was selected" in e2e_source


def test_phase17_sales_table_uses_plain_english_columns_only():
    app_source = read_src()

    for column in [
        "Company",
        "Website",
        "Location",
        "Business Type",
        "Contact Method",
        "Contact Details",
        "Why This Is A Good Lead",
        "What To Check Before Contacting",
        "Best Next Action",
        "Lead Usefulness",
        "Last Checked",
    ]:
        assert column in app_source

    technical_terms = [
        "validation_status",
        "contact_path_quality",
        "email_confidence",
        "phone_confidence",
        "export_quality_status",
        "processing_completion_status",
        "score JSON",
    ]
    for term in technical_terms:
        assert term not in app_source


def test_phase17_find_leads_has_large_country_city_catalog_and_dependent_flow():
    app_source = read_src()

    assert "MARKET_OPTIONS" in app_source
    for country in ["United Arab Emirates", "India", "United States", "United Kingdom", "Canada", "Australia", "Singapore", "Qatar", "Saudi Arabia", "France", "Germany"]:
        assert country in app_source
    for city in ["Dubai", "Mumbai", "Pune", "New York City", "San Francisco", "London", "Toronto", "Sydney", "Doha", "Riyadh"]:
        assert city in app_source
    assert "function cityOptionsFor(country)" in app_source
    assert "function defaultCityFor(country)" in app_source
    assert "handleCountryChange(event.target.value)" in app_source
    assert "City / Area" in app_source
    assert "setCity(defaultCityFor(nextCountry))" in app_source
    assert app_source.count(":[") + app_source.count(": [") >= 25


def test_phase17_no_api_key_or_outreach_controls_in_react_ui():
    combined = "\n".join(
        [
            read_src(),
            read("src/api.js"),
        ]
    )
    e2e_source = read("tests/e2e.mjs")

    assert "API key configured" not in combined
    assert "masked_api_key" not in combined
    assert "brave_********1234" not in combined
    assert "API key status or masked key leaked into React UI." in e2e_source
    for phrase in ["Send Email", "Send WhatsApp", "Auto outreach", "Submit form automatically"]:
        assert phrase not in combined
    assert "No outreach is sent by this app." in combined


def test_phase17_e2e_covers_required_workflow():
    e2e_source = read("tests/e2e.mjs")

    for phrase in [
        "React dashboard E2E smoke passed.",
        "Start Lead Run",
        "Mock Estates",
        "No more new leads to review.",
        "Export this run only",
        "Technical field leaked",
        "Automatic outreach action leaked",
    ]:
        assert phrase in e2e_source


def test_phase17_start_script_exists():
    script = Path("scripts/start_react_frontend.ps1").read_text(encoding="utf-8")

    assert "VITE_API_BASE_URL" in script
    assert "npm.cmd" in script
    assert "react_frontend.pid" in script
    assert '[string]$Mode = "preview"' in script


def test_dashboard_recent_activity_does_not_show_global_contacted_history():
    dashboard = read("src/pages/Dashboard.jsx")

    assert "recently_contacted" not in dashboard
    assert "Latest review work from the active run. Manual contact history lives in Pipeline." in dashboard
    assert "No active-run review activity yet." in dashboard
    assert "Recently Contacted" in read("src/pages/Pipeline.jsx")


def test_dashboard_ui_uses_roomier_polished_layout():
    dashboard = read("src/pages/Dashboard.jsx")
    css = read("src/styles.css")

    assert 'main className="dashboardPage"' in dashboard
    assert "dashboardPrimaryCard" in dashboard
    assert "dashboardSideCard" in dashboard
    assert "activityCard" in dashboard
    assert "width: min(100%, 1560px)" in css
    assert "grid-template-columns: minmax(0, 1.28fr) minmax(360px, 0.72fr)" in css
    assert "min-height: 154px" in css


def test_dashboard_heatmap_does_not_render_cramped_zero_segments():
    dashboard = read("src/pages/Dashboard.jsx")
    css = read("src/styles.css")

    assert "rawTotalTier > 0" in dashboard
    assert "heatmapEmpty" in dashboard
    assert "readyCount > 0" in dashboard
    assert "reviewCount > 0" in dashboard
    assert "rejectedCount > 0" in dashboard
    assert ".heatmapEmpty" in css
    assert "min-width: 112px" in css


def test_phase17_fastapi_allows_local_react_origin():
    with TestClient(main_module.app) as client:
        response = client.get("/health", headers={"Origin": "http://127.0.0.1:5173"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
