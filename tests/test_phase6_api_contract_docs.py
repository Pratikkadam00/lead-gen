from __future__ import annotations

from pathlib import Path


def test_phase6_frontend_api_contract_is_documented():
    readme = Path("README.md").read_text(encoding="utf-8")

    assert "## Frontend API Contract" in readme
    assert "## Future React/Next Migration Checklist" in readme
    for endpoint in [
        "GET` | `/system/check`",
        "GET` | `/brave/status?run_id={id}`",
        "POST` | `/runs`",
        "POST` | `/runs/{run_id}/plan`",
        "POST` | `/runs/{run_id}/start`",
        "GET` | `/runs/{run_id}/job/progress`",
        "GET` | `/runs/{run_id}/results?result_filter=all`",
        "GET` | `/review/queue?run_id={id}&scope=current_run`",
        "POST` | `/leads/{lead_id}/review-action`",
        "POST` | `/exports/preview`",
        "POST` | `/exports/generate`",
        "POST` | `/memory`",
    ]:
        assert endpoint in readme


def test_phase6_docs_capture_current_frontend_limits():
    readme = Path("README.md").read_text(encoding="utf-8")

    assert "/runs/{run_id}/start` now returns immediately" in readme
    assert "Poll `/runs/{run_id}/job/progress`" in readme
    assert "There is no authentication because this is a local single-user app." in readme
    assert "File paths returned by exports are local machine paths" in readme
    assert "Default exports to `current_run_only`" in readme
    assert "Keep all outreach as manual draft/copy behavior only." in readme
