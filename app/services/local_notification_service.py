from __future__ import annotations

from typing import Any, Dict


FORBIDDEN_USER_NOTICE_TERMS = {
    "traceback",
    "importerror",
    "module not found",
    "modulenotfounderror",
    "captcha",
    "bot block",
    "blocked by security",
    "bypass",
    "scraped",
    "scraping",
    "raw error",
    "stack trace",
    "api key",
    "authorization",
}


def sanitize_operator_notice(message: str, fallback: str = "Run finished. Review the saved records and run summary before exporting.") -> str:
    text = str(message or "").strip()
    if not text:
        return fallback
    lowered = text.lower()
    if any(term in lowered for term in FORBIDDEN_USER_NOTICE_TERMS):
        return fallback
    return text


def build_run_completion_notice(run_id: int, report: Dict[str, Any] | None = None, status: str = "completed") -> Dict[str, str]:
    report = report or {}
    status = str(status or "completed")
    recommended = sanitize_operator_notice(str(report.get("recommended_next_action") or ""))
    if status == "paused":
        title = f"Run {run_id} paused"
        message = "Run paused safely. Review saved partial results or resume when ready."
    elif status in {"failed", "failure_limit_reached"}:
        title = f"Run {run_id} needs attention"
        message = "Run stopped with issues. Saved progress is available for review."
    elif status == "stopped_by_user":
        title = f"Run {run_id} stopped"
        message = "Run stopped safely. Review the saved records before exporting."
    else:
        title = f"Run {run_id} complete"
        message = recommended or "Run complete. Review useful records, then export this run only."
    return {
        "title": sanitize_operator_notice(title, fallback=f"Run {run_id} finished"),
        "message": sanitize_operator_notice(message),
    }


def send_local_run_notification(
    run_id: int,
    report: Dict[str, Any] | None = None,
    *,
    status: str = "completed",
    play_sound: bool = True,
) -> Dict[str, Any]:
    """Best-effort local-only completion notice.

    This does not send email, DMs, WhatsApp, forms, or network alerts. On Windows
    it can play a short local system sound; elsewhere it safely becomes a no-op.
    """

    notice = build_run_completion_notice(run_id, report, status=status)
    result: Dict[str, Any] = {
        "ok": True,
        "method": "none",
        "notice": notice,
        "error": "",
    }
    if not play_sound:
        return result
    try:
        import winsound  # type: ignore

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
        result["method"] = "windows_sound"
    except Exception as exc:
        result["method"] = "none"
        result["error"] = str(exc)
    return result
