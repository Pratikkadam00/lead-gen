from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx

from app.core import config as app_config
from app.core.logger import log_activity, utc_now
from app.services.brave_search_service import (
    _get_api_usage_count,
    _get_api_usage_summary,
    _record_api_usage,
    _should_skip_query,
)


def _config_value(name: str, default: Any) -> Any:
    return getattr(app_config, name, default)


DEFAULT_GOOGLE_CSE_ENABLED = bool(_config_value("GOOGLE_CSE_ENABLED", False))
DEFAULT_GOOGLE_CSE_ENDPOINT = str(_config_value("GOOGLE_CSE_ENDPOINT", "https://www.googleapis.com/customsearch/v1"))
DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_RUN = int(_config_value("GOOGLE_CSE_MAX_REQUESTS_PER_RUN", 25))
DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_DAY = int(_config_value("GOOGLE_CSE_MAX_REQUESTS_PER_DAY", 50))
DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_TASK = int(_config_value("GOOGLE_CSE_MAX_REQUESTS_PER_TASK", 1))
DEFAULT_GOOGLE_CSE_DELAY_SECONDS = float(_config_value("GOOGLE_CSE_DELAY_SECONDS", 1.2))
DEFAULT_GOOGLE_CSE_TIMEOUT_SECONDS = float(_config_value("GOOGLE_CSE_TIMEOUT_SECONDS", 20.0))
DEFAULT_GOOGLE_CSE_RESULTS_PER_QUERY = int(_config_value("GOOGLE_CSE_RESULTS_PER_QUERY", 10))
DEFAULT_GOOGLE_CSE_LANGUAGE = str(_config_value("GOOGLE_CSE_LANGUAGE", "lang_en") or "lang_en").strip() or "lang_en"
DEFAULT_GOOGLE_CSE_SAFE = str(_config_value("GOOGLE_CSE_SAFE", "active") or "active").strip() or "active"
DEFAULT_GOOGLE_CSE_COST_PER_REQUEST = float(_config_value("GOOGLE_CSE_COST_PER_REQUEST", 0.005))


class GoogleCSESearchError(RuntimeError):
    """Base error for metered Google Custom Search calls."""


class GoogleCSEConfigurationError(GoogleCSESearchError):
    """Raised when Google CSE is enabled but missing key or engine id."""


class GoogleCSELimitReached(GoogleCSESearchError):
    """Raised before making a paid request when a configured budget is reached."""


class GoogleCSERateLimited(GoogleCSESearchError):
    """Raised when Google CSE returns a rate-limit response."""


@dataclass(frozen=True)
class GoogleCSESearchSettings:
    enabled: bool = DEFAULT_GOOGLE_CSE_ENABLED
    api_key: str = ""
    engine_id: str = ""
    endpoint: str = DEFAULT_GOOGLE_CSE_ENDPOINT
    max_requests_per_run: int = DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_RUN
    max_requests_per_day: int = DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_DAY
    max_requests_per_task: int = DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_TASK
    delay_seconds: float = DEFAULT_GOOGLE_CSE_DELAY_SECONDS
    timeout_seconds: float = DEFAULT_GOOGLE_CSE_TIMEOUT_SECONDS
    results_per_query: int = DEFAULT_GOOGLE_CSE_RESULTS_PER_QUERY
    language: str = DEFAULT_GOOGLE_CSE_LANGUAGE
    safe: str = DEFAULT_GOOGLE_CSE_SAFE
    cost_per_request: float = DEFAULT_GOOGLE_CSE_COST_PER_REQUEST

    @classmethod
    def from_env(cls, env: Dict[str, Any] | None = None) -> "GoogleCSESearchSettings":
        env = env if env is not None else os.environ

        def env_bool(name: str, default: bool) -> bool:
            value = env.get(name)
            if value is None:
                return default
            return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}

        def env_int(name: str, default: int) -> int:
            try:
                return int(str(env.get(name, default)).strip())
            except (TypeError, ValueError):
                return default

        def env_float(name: str, default: float) -> float:
            try:
                return float(str(env.get(name, default)).strip())
            except (TypeError, ValueError):
                return default

        return cls(
            enabled=env_bool("GOOGLE_CSE_ENABLED", DEFAULT_GOOGLE_CSE_ENABLED),
            api_key=str(env.get("GOOGLE_CSE_API_KEY", "") or "").strip(),
            engine_id=str(env.get("GOOGLE_CSE_ENGINE_ID", "") or "").strip(),
            endpoint=str(env.get("GOOGLE_CSE_ENDPOINT", DEFAULT_GOOGLE_CSE_ENDPOINT) or DEFAULT_GOOGLE_CSE_ENDPOINT).strip(),
            max_requests_per_run=env_int("GOOGLE_CSE_MAX_REQUESTS_PER_RUN", DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_RUN),
            max_requests_per_day=env_int("GOOGLE_CSE_MAX_REQUESTS_PER_DAY", DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_DAY),
            max_requests_per_task=env_int("GOOGLE_CSE_MAX_REQUESTS_PER_TASK", DEFAULT_GOOGLE_CSE_MAX_REQUESTS_PER_TASK),
            delay_seconds=env_float("GOOGLE_CSE_DELAY_SECONDS", DEFAULT_GOOGLE_CSE_DELAY_SECONDS),
            timeout_seconds=env_float("GOOGLE_CSE_TIMEOUT_SECONDS", DEFAULT_GOOGLE_CSE_TIMEOUT_SECONDS),
            results_per_query=env_int("GOOGLE_CSE_RESULTS_PER_QUERY", DEFAULT_GOOGLE_CSE_RESULTS_PER_QUERY),
            language=str(env.get("GOOGLE_CSE_LANGUAGE", DEFAULT_GOOGLE_CSE_LANGUAGE) or "lang_en").strip() or "lang_en",
            safe=str(env.get("GOOGLE_CSE_SAFE", DEFAULT_GOOGLE_CSE_SAFE) or "active").strip() or "active",
            cost_per_request=env_float("GOOGLE_CSE_COST_PER_REQUEST", DEFAULT_GOOGLE_CSE_COST_PER_REQUEST),
        )


def mask_google_cse_key(api_key: str | None) -> str:
    key = str(api_key or "").strip()
    if not key:
        return ""
    suffix = key[-4:] if len(key) >= 4 else key
    return f"google_cse_********{suffix}"


class GoogleCSESearchService:
    provider = "google_cse"

    def __init__(self, conn: Any, *, env: Dict[str, Any] | None = None, http_client: Any | None = None) -> None:
        self.conn = conn
        self.settings = GoogleCSESearchSettings.from_env(env)
        self._http_client = http_client

    def is_configured(self) -> bool:
        return bool(self.settings.api_key and self.settings.engine_id)

    def is_enabled(self) -> bool:
        return bool(self.settings.enabled and self.is_configured())

    def masked_api_key(self) -> str:
        return mask_google_cse_key(self.settings.api_key)

    def status(self, run_id: int | None = None) -> Dict[str, Any]:
        summary = _get_api_usage_summary(self.conn, provider=self.provider, run_id=run_id)
        estimate = self.pre_run_cost_estimate(run_id=run_id)
        return {
            **summary,
            "google_cse_enabled": bool(self.settings.enabled),
            "provider_configured": self.is_configured(),
            "engine_configured": bool(self.settings.engine_id),
            "active": self.is_enabled(),
            "per_run_limit": self.settings.max_requests_per_run,
            "per_day_limit": self.settings.max_requests_per_day,
            "per_task_limit": self.settings.max_requests_per_task,
            "estimated_max_cost_this_run": estimate["estimated_max_cost"],
            "max_requests_allowed_this_run": estimate["max_requests_allowed_this_run"],
            "remaining_daily_request_allowance": estimate["remaining_daily_request_allowance"],
            "warning": estimate["warning"],
        }

    def pre_run_cost_estimate(self, run_id: int | None = None) -> Dict[str, Any]:
        summary = _get_api_usage_summary(self.conn, provider=self.provider, run_id=run_id)
        remaining_daily = max(0, int(self.settings.max_requests_per_day) - int(summary["requests_used_today"]))
        run_used = int(summary["requests_used_in_run"]) if run_id is not None else 0
        remaining_run = max(0, int(self.settings.max_requests_per_run) - run_used)
        max_allowed = min(remaining_daily, remaining_run) if self.is_enabled() else 0
        warning = ""
        if not self.is_enabled():
            warning = "Google Custom Search is disabled or missing API key/search engine id."
        elif remaining_daily <= 0:
            warning = "Google Custom Search daily request limit reached."
        elif remaining_run <= 0:
            warning = "Google Custom Search per-run request limit reached."
        return {
            "provider": self.provider,
            "google_cse_enabled": bool(self.settings.enabled),
            "provider_configured": self.is_configured(),
            "current_configured_provider": "Google Custom Search API" if self.is_enabled() else "not configured",
            "configured_run_limit": int(self.settings.max_requests_per_run),
            "configured_daily_limit": int(self.settings.max_requests_per_day),
            "requests_used_in_run": run_used,
            "requests_used_today": int(summary["requests_used_today"]),
            "remaining_daily_request_allowance": remaining_daily,
            "max_requests_allowed_this_run": max_allowed,
            "estimated_max_cost": round(max_allowed * float(self.settings.cost_per_request), 4),
            "warning": warning,
        }

    def search(
        self,
        query: str,
        *,
        run_id: int | None = None,
        task_id: int | None = None,
        request_type: str = "discovery",
        count: int | None = None,
        country: str | None = None,
        respect_query_memory: bool = True,
        max_retries: int = 1,
    ) -> List[Dict[str, Any]]:
        query = " ".join(str(query or "").split())
        if not self.settings.enabled:
            raise GoogleCSEConfigurationError("Google Custom Search is disabled.")
        if not self.settings.api_key or not self.settings.engine_id:
            raise GoogleCSEConfigurationError("Google Custom Search API key or search engine id is missing.")
        if not query:
            raise GoogleCSESearchError("Google Custom Search query is empty.")
        if respect_query_memory and run_id is not None:
            skip, reason = _should_skip_query(self.conn, query, run_id=run_id)
            if skip:
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=request_type,
                    status="query_skipped_memory",
                    message=reason,
                )
                raise GoogleCSELimitReached(reason)

        attempts = max(1, int(max_retries or 0) + 1)
        last_error: Exception | None = None
        for attempt in range(attempts):
            self._check_limits(run_id=run_id, task_id=task_id, query=query, request_type=request_type)
            if self.settings.delay_seconds > 0:
                time.sleep(float(self.settings.delay_seconds))
            try:
                return self._call_google_cse(query=query, run_id=run_id, task_id=task_id, request_type=request_type, count=count, country=country)
            except GoogleCSERateLimited:
                raise
            except GoogleCSESearchError as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                time.sleep(min(2.0, max(0.25, self.settings.delay_seconds)))
        raise last_error or GoogleCSESearchError("Google Custom Search failed.")

    def _check_limits(self, *, run_id: int | None, task_id: int | None, query: str, request_type: str) -> None:
        today_since = f"{datetime.now(timezone.utc).date().isoformat()}T00:00:00"
        day_used = _get_api_usage_count(self.conn, provider=self.provider, since=today_since)
        if day_used >= int(self.settings.max_requests_per_day):
            self._record_blocked_usage(
                run_id=run_id,
                task_id=task_id,
                query=query,
                request_type=request_type,
                status="daily_limit_reached",
                message="Google Custom Search daily request limit reached.",
            )
            raise GoogleCSELimitReached("Google Custom Search daily request limit reached.")
        if run_id is not None:
            run_used = _get_api_usage_count(self.conn, provider=self.provider, run_id=run_id)
            if run_used >= int(self.settings.max_requests_per_run):
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=request_type,
                    status="run_limit_reached",
                    message="Google Custom Search per-run request limit reached.",
                )
                raise GoogleCSELimitReached("Google Custom Search per-run request limit reached.")
        if task_id is not None:
            task_used = _get_api_usage_count(self.conn, provider=self.provider, task_id=task_id)
            if task_used >= int(self.settings.max_requests_per_task):
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=request_type,
                    status="task_limit_reached",
                    message="Google Custom Search per-task request limit reached.",
                )
                raise GoogleCSELimitReached("Google Custom Search per-task request limit reached.")

    def _call_google_cse(
        self,
        *,
        query: str,
        run_id: int | None,
        task_id: int | None,
        request_type: str,
        count: int | None,
        country: str | None,
    ) -> List[Dict[str, Any]]:
        requested_count = int(count or self.settings.results_per_query or 10)
        params: Dict[str, Any] = {
            "q": query,
            "key": self.settings.api_key,
            "cx": self.settings.engine_id,
            "num": max(1, min(requested_count, int(self.settings.results_per_query or 10), 10)),
            "safe": self.settings.safe,
            "lr": self.settings.language,
        }
        country_value = (country or "").strip()
        if len(country_value) == 2:
            params["gl"] = country_value.lower()
        headers = {"Accept": "application/json"}
        try:
            if self._http_client is not None:
                response = self._http_client.get(self.settings.endpoint, params=params, headers=headers)
            else:
                with httpx.Client(timeout=float(self.settings.timeout_seconds)) as client:
                    response = client.get(self.settings.endpoint, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "timeout", None, "Google Custom Search request timed out.")
            raise GoogleCSESearchError("Google Custom Search request timed out.") from exc
        except httpx.HTTPError as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "error", None, "Google Custom Search request failed.")
            raise GoogleCSESearchError("Google Custom Search request failed.") from exc

        http_status = int(getattr(response, "status_code", 0) or 0)
        if http_status == 429:
            self._record_paid_usage(run_id, task_id, query, request_type, "rate_limited", http_status, "Google Custom Search rate limit reached.")
            raise GoogleCSERateLimited("Google Custom Search rate limit reached.")
        if http_status < 200 or http_status >= 300:
            self._record_paid_usage(run_id, task_id, query, request_type, "error", http_status, f"Google Custom Search returned HTTP {http_status}.")
            raise GoogleCSESearchError(f"Google Custom Search returned HTTP {http_status}.")
        try:
            payload = response.json()
        except ValueError as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "error", http_status, "Invalid Google Custom Search JSON response.")
            raise GoogleCSESearchError("Invalid Google Custom Search JSON response.") from exc

        searched_at = utc_now()
        normalized: List[Dict[str, Any]] = []
        seen_urls: set[str] = set()
        for idx, item in enumerate(payload.get("items", []) if isinstance(payload, dict) else [], start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("link") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            normalized.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "url": url,
                    "snippet": str(item.get("snippet") or "").strip(),
                    "source_provider": self.provider,
                    "query": query,
                    "rank": idx,
                    "searched_at": searched_at,
                }
            )
        self._record_paid_usage(run_id, task_id, query, request_type, "success", http_status, "", result_count=len(normalized))
        return normalized

    def _record_paid_usage(
        self,
        run_id: int | None,
        task_id: int | None,
        query: str,
        request_type: str,
        status: str,
        http_status: int | None,
        error_message: str,
        *,
        result_count: int | None = None,
    ) -> None:
        _record_api_usage(
            self.conn,
            provider=self.provider,
            run_id=run_id,
            task_id=task_id,
            query=query,
            request_type=request_type,
            requests_used=1,
            estimated_cost_usd=float(self.settings.cost_per_request),
            status=status,
            http_status=http_status,
            error_message=error_message,
        )
        log_activity(
            self.conn,
            "google_cse_request",
            f"Google Custom Search request status: {status}.",
            source="google_cse_search",
            metadata={
                "run_id": run_id,
                "task_id": task_id,
                "query": query,
                "request_count": 1,
                "estimated_cost_usd": float(self.settings.cost_per_request),
                "status": status,
                "http_status": http_status,
                "result_count": result_count,
            },
        )

    def _record_blocked_usage(
        self,
        *,
        run_id: int | None,
        task_id: int | None,
        query: str,
        request_type: str,
        status: str,
        message: str,
    ) -> None:
        _record_api_usage(
            self.conn,
            provider=self.provider,
            run_id=run_id,
            task_id=task_id,
            query=query,
            request_type=request_type,
            requests_used=0,
            estimated_cost_usd=0.0,
            status=status,
            error_message=message,
        )
        log_activity(
            self.conn,
            "google_cse_blocked",
            message,
            source="google_cse_search",
            metadata={"run_id": run_id, "task_id": task_id, "query": query, "status": status},
        )
