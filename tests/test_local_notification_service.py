from __future__ import annotations

import builtins

from app.services.local_notification_service import (
    build_run_completion_notice,
    sanitize_operator_notice,
    send_local_run_notification,
)


def test_notification_service_is_safe_when_sound_dependency_missing(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "winsound":
            raise ImportError("winsound unavailable")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    result = send_local_run_notification(101, {"recommended_next_action": "Review useful records."}, play_sound=True)

    assert result["ok"] is True
    assert result["method"] == "none"
    assert result["notice"]["message"] == "Review useful records."


def test_run_completion_notice_removes_technical_debug_wording():
    notice = build_run_completion_notice(
        102,
        {"recommended_next_action": "Traceback: raw error from provider"},
        status="completed",
    )

    assert "Traceback" not in notice["message"]
    assert "raw error" not in notice["message"].lower()
    assert notice["message"] == "Run finished. Review the saved records and run summary before exporting."


def test_operator_notice_sanitizer_keeps_plain_english():
    assert sanitize_operator_notice("Review leads and export this run only.") == "Review leads and export this run only."
