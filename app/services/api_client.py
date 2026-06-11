from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from app.core.config import BACKEND_URL


DEFAULT_TIMEOUT_SECONDS = 30.0
RUN_START_TIMEOUT_SECONDS = 30.0


def backend_health(base_url: str = BACKEND_URL, timeout_seconds: float = 2.0) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/health"
    try:
        response = httpx.get(url, timeout=timeout_seconds)
        response.raise_for_status()
        payload = response.json()
        return {"ok": True, "url": base_url, "payload": payload, "error": ""}
    except Exception as exc:
        return {"ok": False, "url": base_url, "payload": {}, "error": str(exc)}


def _api_request(
    method: str,
    path: str,
    *,
    base_url: str = BACKEND_URL,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    json: Dict[str, Any] | None = None,
    params: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/" + path.lstrip("/")
    try:
        response = httpx.request(method, url, json=json, params=params, timeout=timeout_seconds)
        response.raise_for_status()
        payload = response.json() if response.content else {}
        return {"ok": True, "url": url, "payload": payload, "error": "", "status_code": response.status_code}
    except Exception as exc:
        detail = str(exc)
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                detail = exc.response.json().get("detail", str(exc))
            except Exception:
                detail = exc.response.text or str(exc)
        return {"ok": False, "url": url, "payload": {}, "error": detail, "status_code": getattr(getattr(exc, "response", None), "status_code", None)}


def api_system_check() -> Dict[str, Any]:
    return _api_request("GET", "/system/check")


def api_brave_status(run_id: int | None = None) -> Dict[str, Any]:
    params = {"run_id": run_id} if run_id is not None else None
    return _api_request("GET", "/brave/status", params=params)


def api_brave_estimate(run_id: int | None = None) -> Dict[str, Any]:
    params = {"run_id": run_id} if run_id is not None else None
    return _api_request("GET", "/brave/estimate", params=params)


def api_list_runs(*, include_legacy: bool = False, limit: int = 100) -> Dict[str, Any]:
    return _api_request("GET", "/runs", params={"include_legacy": include_legacy, "limit": limit})


def api_create_run(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _api_request("POST", "/runs", json=payload)


def api_create_run_plan(run_id: int, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
    return _api_request("POST", f"/runs/{int(run_id)}/plan", json=payload or {})


def api_start_run(run_id: int, *, confirmed: bool = True) -> Dict[str, Any]:
    return _api_request(
        "POST",
        f"/runs/{int(run_id)}/start",
        json={"confirmed": confirmed},
        timeout_seconds=RUN_START_TIMEOUT_SECONDS,
    )


def api_pause_run(run_id: int) -> Dict[str, Any]:
    return _api_request("POST", f"/runs/{int(run_id)}/pause")


def api_resume_run(run_id: int) -> Dict[str, Any]:
    return _api_request("POST", f"/runs/{int(run_id)}/resume")


def api_stop_run(run_id: int) -> Dict[str, Any]:
    return _api_request("POST", f"/runs/{int(run_id)}/stop")


def api_run_job(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/job")


def api_run_job_progress(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/job/progress")


def api_cancel_run_job(run_id: int) -> Dict[str, Any]:
    return _api_request("POST", f"/runs/{int(run_id)}/job/cancel")


def api_run_detail(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}")


def api_run_progress(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/progress")


def api_run_summary(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/summary")


def api_run_results(run_id: int, *, result_filter: str = "all") -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/results", params={"result_filter": result_filter})


def api_run_yield_report(run_id: int) -> Dict[str, Any]:
    return _api_request("GET", f"/runs/{int(run_id)}/yield-report")


def api_review_queue(run_id: int | None = None, *, scope: str = "current_run") -> Dict[str, Any]:
    params: Dict[str, Any] = {"scope": scope}
    if run_id is not None:
        params["run_id"] = int(run_id)
    return _api_request("GET", "/review/queue", params=params)


def api_review_action(lead_id: int, action: str, notes: str = "") -> Dict[str, Any]:
    return _api_request("POST", f"/leads/{int(lead_id)}/review-action", json={"action": action, "notes": notes})


def api_export_preview(
    *,
    export_scope: str,
    selected_run_id: int | None = None,
    selected_lead_ids: Optional[List[int]] = None,
    allow_reexport: bool = False,
) -> Dict[str, Any]:
    return _api_request(
        "POST",
        "/exports/preview",
        json={
            "export_scope": export_scope,
            "selected_run_id": selected_run_id,
            "selected_lead_ids": selected_lead_ids,
            "allow_reexport": allow_reexport,
        },
    )


def api_generate_export(
    *,
    export_type: str,
    export_scope: str,
    selected_run_id: int | None = None,
    selected_lead_ids: Optional[List[int]] = None,
    allow_reexport: bool = False,
    filename: str | None = None,
) -> Dict[str, Any]:
    return _api_request(
        "POST",
        "/exports/generate",
        json={
            "export_type": export_type,
            "export_scope": export_scope,
            "selected_run_id": selected_run_id,
            "selected_lead_ids": selected_lead_ids,
            "allow_reexport": allow_reexport,
            "filename": filename,
        },
        timeout_seconds=120.0,
    )


def api_memory_snapshot(filters: Dict[str, Any] | None = None) -> Dict[str, Any]:
    return _api_request("POST", "/memory", json=filters or {})


def api_clear_cooldown(memory_type: str, identifier: str | int) -> Dict[str, Any]:
    return _api_request("POST", "/memory/cooldown/clear", json={"memory_type": memory_type, "identifier": identifier})
