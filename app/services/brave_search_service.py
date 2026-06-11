from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from app.core import config as app_config
from app.core import database as app_database
from app.core.logger import log_activity, utc_now


def _config_value(name: str, default: Any) -> Any:
    return getattr(app_config, name, default)


DEFAULT_BRAVE_SEARCH_ENABLED = bool(_config_value("BRAVE_SEARCH_ENABLED", False))
DEFAULT_BRAVE_SEARCH_ENDPOINT = str(
    _config_value("BRAVE_SEARCH_ENDPOINT", "https://api.search.brave.com/res/v1/web/search")
)
DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_RUN = int(_config_value("BRAVE_SEARCH_MAX_REQUESTS_PER_RUN", 50))
DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_DAY = int(_config_value("BRAVE_SEARCH_MAX_REQUESTS_PER_DAY", 100))
DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_TASK = int(_config_value("BRAVE_SEARCH_MAX_REQUESTS_PER_TASK", 1))
DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD = int(_config_value("BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD", 2))
DEFAULT_BRAVE_SEARCH_MONTHLY_BUDGET_USD = float(_config_value("BRAVE_SEARCH_MONTHLY_BUDGET_USD", 25.0))
DEFAULT_BRAVE_SEARCH_COST_PER_REQUEST = float(_config_value("BRAVE_SEARCH_COST_PER_REQUEST", 0.005))
DEFAULT_BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT = int(_config_value("BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT", 5000))
DEFAULT_BRAVE_SEARCH_MONTHLY_SOFT_LIMIT = int(_config_value("BRAVE_SEARCH_MONTHLY_SOFT_LIMIT", 4000))
DEFAULT_BRAVE_SEARCH_MONTHLY_HARD_STOP = int(_config_value("BRAVE_SEARCH_MONTHLY_HARD_STOP", 5000))
DEFAULT_BRAVE_SEARCH_DELAY_SECONDS = float(_config_value("BRAVE_SEARCH_DELAY_SECONDS", 1.2))
DEFAULT_BRAVE_SEARCH_TIMEOUT_SECONDS = float(_config_value("BRAVE_SEARCH_TIMEOUT_SECONDS", 20.0))
DEFAULT_BRAVE_SEARCH_RESULTS_PER_QUERY = int(_config_value("BRAVE_SEARCH_RESULTS_PER_QUERY", 10))
DEFAULT_BRAVE_SEARCH_COUNTRY = str(_config_value("BRAVE_SEARCH_COUNTRY", "") or "").strip()
DEFAULT_BRAVE_SEARCH_LANGUAGE = str(_config_value("BRAVE_SEARCH_LANGUAGE", "en") or "en").strip() or "en"
DEFAULT_BRAVE_SEARCH_SAFESEARCH = (
    str(_config_value("BRAVE_SEARCH_SAFESEARCH", "moderate") or "moderate").strip() or "moderate"
)


def _ensure_api_usage_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS api_usage (
            usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            run_id INTEGER,
            task_id INTEGER,
            query TEXT,
            request_type TEXT,
            requests_used INTEGER DEFAULT 0,
            estimated_cost_usd REAL DEFAULT 0,
            status TEXT,
            http_status INTEGER,
            error_message TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_provider_created ON api_usage(provider, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_run_task ON api_usage(provider, run_id, task_id)")
    conn.commit()


def _record_api_usage(
    conn: Any,
    *,
    provider: str,
    run_id: int | None = None,
    task_id: int | None = None,
    query: str | None = None,
    request_type: str = "web_search",
    requests_used: int = 1,
    estimated_cost_usd: float = 0.0,
    status: str = "success",
    http_status: int | None = None,
    error_message: str | None = None,
) -> int:
    helper = getattr(app_database, "record_api_usage", None)
    if callable(helper):
        return int(
            helper(
                conn,
                provider=provider,
                run_id=run_id,
                task_id=task_id,
                query=query,
                request_type=request_type,
                requests_used=requests_used,
                estimated_cost_usd=estimated_cost_usd,
                status=status,
                http_status=http_status,
                error_message=error_message,
            )
        )
    _ensure_api_usage_table(conn)
    cursor = conn.execute(
        """
        INSERT INTO api_usage(
            provider, run_id, task_id, query, request_type, requests_used,
            estimated_cost_usd, status, http_status, error_message, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            provider,
            run_id,
            task_id,
            query or "",
            request_type,
            int(requests_used or 0),
            float(estimated_cost_usd or 0.0),
            status,
            http_status,
            (error_message or "")[:500],
            utc_now(),
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def _get_api_usage_count(
    conn: Any,
    *,
    provider: str,
    run_id: int | None = None,
    task_id: int | None = None,
    request_type: str | None = None,
    since: str | None = None,
) -> int:
    helper = getattr(app_database, "get_api_usage_count", None)
    if callable(helper):
        return int(
            helper(
                conn,
                provider=provider,
                run_id=run_id,
                task_id=task_id,
                request_type=request_type,
                since=since,
            )
        )
    _ensure_api_usage_table(conn)
    clauses = ["provider = ?"]
    params: List[Any] = [provider]
    if run_id is not None:
        clauses.append("run_id = ?")
        params.append(run_id)
    if task_id is not None:
        clauses.append("task_id = ?")
        params.append(task_id)
    if request_type is not None:
        clauses.append("request_type = ?")
        params.append(request_type)
    if since is not None:
        clauses.append("created_at >= ?")
        params.append(since)
    row = conn.execute(
        f"SELECT COALESCE(SUM(requests_used), 0) AS total FROM api_usage WHERE {' AND '.join(clauses)}",
        tuple(params),
    ).fetchone()
    return int(row["total"] or 0) if row else 0


def _get_api_usage_summary(conn: Any, *, provider: str = "brave", run_id: int | None = None) -> Dict[str, Any]:
    helper = getattr(app_database, "get_api_usage_summary", None)
    if callable(helper):
        return dict(helper(conn, provider=provider, run_id=run_id))
    _ensure_api_usage_table(conn)
    today_since = f"{datetime.now(timezone.utc).date().isoformat()}T00:00:00"
    today = conn.execute(
        """
        SELECT COALESCE(SUM(requests_used), 0) AS requests,
               COALESCE(SUM(estimated_cost_usd), 0) AS cost
        FROM api_usage
        WHERE provider = ? AND created_at >= ?
        """,
        (provider, today_since),
    ).fetchone()
    run_row = None
    if run_id is not None:
        run_row = conn.execute(
            """
            SELECT COALESCE(SUM(requests_used), 0) AS requests,
                   COALESCE(SUM(estimated_cost_usd), 0) AS cost
            FROM api_usage
            WHERE provider = ? AND run_id = ?
            """,
            (provider, run_id),
        ).fetchone()
    last = conn.execute(
        """
        SELECT status, http_status, error_message, created_at
        FROM api_usage
        WHERE provider = ?
        ORDER BY created_at DESC, usage_id DESC
        LIMIT 1
        """,
        (provider,),
    ).fetchone()
    return {
        "provider": provider,
        "requests_used_today": int(today["requests"] or 0) if today else 0,
        "estimated_cost_today": float(today["cost"] or 0.0) if today else 0.0,
        "requests_used_in_run": int(run_row["requests"] or 0) if run_row else 0,
        "estimated_cost_in_run": float(run_row["cost"] or 0.0) if run_row else 0.0,
        "last_api_status": last["status"] if last else "",
        "last_http_status": last["http_status"] if last else None,
        "last_api_error": last["error_message"] if last else "",
        "last_api_at": last["created_at"] if last else "",
    }


def _should_skip_query(conn: Any, raw_query: str, run_id: int | None = None) -> tuple[bool, str]:
    helper = getattr(app_database, "should_skip_query", None)
    if callable(helper):
        return helper(conn, raw_query, run_id=run_id)
    return False, "Query memory helper unavailable in cached database module."


class BraveSearchError(RuntimeError):
    """Base error for metered Brave Search calls."""


class BraveConfigurationError(BraveSearchError):
    """Raised when Brave is enabled but not configured."""


class BraveLimitReached(BraveSearchError):
    """Raised before making a paid request when a configured budget is reached."""


class BraveRateLimited(BraveSearchError):
    """Raised when Brave returns a 429 response."""


@dataclass(frozen=True)
class BraveSearchSettings:
    enabled: bool = DEFAULT_BRAVE_SEARCH_ENABLED
    api_key: str = ""
    endpoint: str = DEFAULT_BRAVE_SEARCH_ENDPOINT
    max_requests_per_run: int = DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_RUN
    max_requests_per_day: int = DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_DAY
    max_requests_per_task: int = DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_TASK
    max_requests_per_lead: int = DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD
    monthly_budget_usd: float = DEFAULT_BRAVE_SEARCH_MONTHLY_BUDGET_USD
    monthly_request_limit: int = DEFAULT_BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT
    monthly_soft_limit: int = DEFAULT_BRAVE_SEARCH_MONTHLY_SOFT_LIMIT
    monthly_hard_stop: int = DEFAULT_BRAVE_SEARCH_MONTHLY_HARD_STOP
    delay_seconds: float = DEFAULT_BRAVE_SEARCH_DELAY_SECONDS
    timeout_seconds: float = DEFAULT_BRAVE_SEARCH_TIMEOUT_SECONDS
    results_per_query: int = DEFAULT_BRAVE_SEARCH_RESULTS_PER_QUERY
    country: str = DEFAULT_BRAVE_SEARCH_COUNTRY
    language: str = DEFAULT_BRAVE_SEARCH_LANGUAGE
    safesearch: str = DEFAULT_BRAVE_SEARCH_SAFESEARCH
    cost_per_request: float = DEFAULT_BRAVE_SEARCH_COST_PER_REQUEST

    @classmethod
    def from_env(cls, env: Dict[str, Any] | None = None) -> "BraveSearchSettings":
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
            enabled=env_bool("BRAVE_SEARCH_ENABLED", DEFAULT_BRAVE_SEARCH_ENABLED),
            api_key=str(env.get("BRAVE_SEARCH_API_KEY", "") or "").strip(),
            endpoint=str(
                env.get("BRAVE_SEARCH_ENDPOINT", DEFAULT_BRAVE_SEARCH_ENDPOINT)
                or DEFAULT_BRAVE_SEARCH_ENDPOINT
            ).strip(),
            max_requests_per_run=env_int(
                "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN", DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_RUN
            ),
            max_requests_per_day=env_int(
                "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY", DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_DAY
            ),
            max_requests_per_task=env_int(
                "BRAVE_SEARCH_MAX_REQUESTS_PER_TASK", DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_TASK
            ),
            max_requests_per_lead=env_int(
                "BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD", DEFAULT_BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD
            ),
            monthly_budget_usd=env_float(
                "BRAVE_SEARCH_MONTHLY_BUDGET_USD", DEFAULT_BRAVE_SEARCH_MONTHLY_BUDGET_USD
            ),
            monthly_request_limit=env_int(
                "BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT", DEFAULT_BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT
            ),
            monthly_soft_limit=env_int("BRAVE_SEARCH_MONTHLY_SOFT_LIMIT", DEFAULT_BRAVE_SEARCH_MONTHLY_SOFT_LIMIT),
            monthly_hard_stop=env_int("BRAVE_SEARCH_MONTHLY_HARD_STOP", DEFAULT_BRAVE_SEARCH_MONTHLY_HARD_STOP),
            delay_seconds=env_float("BRAVE_SEARCH_DELAY_SECONDS", DEFAULT_BRAVE_SEARCH_DELAY_SECONDS),
            timeout_seconds=env_float("BRAVE_SEARCH_TIMEOUT_SECONDS", DEFAULT_BRAVE_SEARCH_TIMEOUT_SECONDS),
            results_per_query=env_int("BRAVE_SEARCH_RESULTS_PER_QUERY", DEFAULT_BRAVE_SEARCH_RESULTS_PER_QUERY),
            country=str(env.get("BRAVE_SEARCH_COUNTRY", DEFAULT_BRAVE_SEARCH_COUNTRY) or "").strip(),
            language=str(env.get("BRAVE_SEARCH_LANGUAGE", DEFAULT_BRAVE_SEARCH_LANGUAGE) or "en").strip() or "en",
            safesearch=str(
                env.get("BRAVE_SEARCH_SAFESEARCH", DEFAULT_BRAVE_SEARCH_SAFESEARCH) or "moderate"
            ).strip()
            or "moderate",
            cost_per_request=env_float("BRAVE_SEARCH_COST_PER_REQUEST", DEFAULT_BRAVE_SEARCH_COST_PER_REQUEST),
        )


def mask_brave_api_key(api_key: str | None) -> str:
    key = str(api_key or "").strip()
    if not key:
        return ""
    suffix = key[-4:] if len(key) >= 4 else key
    return f"brave_********{suffix}"


class BraveSearchService:
    provider = "brave"

    def __init__(
        self,
        conn: Any,
        *,
        env: Dict[str, Any] | None = None,
        http_client: Any | None = None,
    ) -> None:
        self.conn = conn
        self.settings = BraveSearchSettings.from_env(env)
        self._http_client = http_client

    def is_configured(self) -> bool:
        return bool(self.settings.api_key)

    def is_enabled(self) -> bool:
        return bool(self.settings.enabled and self.is_configured())

    def masked_api_key(self) -> str:
        return mask_brave_api_key(self.settings.api_key)

    def status(self, run_id: int | None = None) -> Dict[str, Any]:
        summary = _get_api_usage_summary(self.conn, provider=self.provider, run_id=run_id)
        estimate = self.pre_run_cost_estimate(run_id=run_id)
        return {
            **summary,
            "brave_enabled": bool(self.settings.enabled),
            "provider_configured": self.is_configured(),
            "active": self.is_enabled(),
            "per_run_limit": self.settings.max_requests_per_run,
            "per_day_limit": self.settings.max_requests_per_day,
            "per_task_limit": self.settings.max_requests_per_task,
            "per_lead_limit": self.settings.max_requests_per_lead,
            "monthly_budget_usd": self.settings.monthly_budget_usd,
            "monthly_budget_request_limit": estimate["monthly_budget_request_limit"],
            "monthly_request_limit": self.settings.monthly_request_limit,
            "monthly_soft_limit": self.settings.monthly_soft_limit,
            "monthly_hard_stop": self.settings.monthly_hard_stop,
            "requests_used_this_month": estimate["requests_used_this_month"],
            "estimated_cost_this_month": estimate["estimated_cost_this_month"],
            "remaining_monthly_requests": estimate["remaining_monthly_requests"],
            "remaining_monthly_budget_usd": estimate["remaining_monthly_budget_usd"],
            "monthly_soft_limit_reached": estimate["monthly_soft_limit_reached"],
            "monthly_hard_stop_reached": estimate["monthly_hard_stop_reached"],
            "projected_monthly_requests": estimate["projected_monthly_requests"],
            "projected_monthly_cost": estimate["projected_monthly_cost"],
            "projected_soft_limit_exceeded": estimate["projected_soft_limit_exceeded"],
            "projected_hard_stop_exceeded": estimate["projected_hard_stop_exceeded"],
            "run_start_blocked": estimate["run_start_blocked"],
            "monthly_warning": estimate["monthly_warning"],
            "max_requests_allowed_this_run": estimate["max_requests_allowed_this_run"],
            "estimated_max_cost_this_run": estimate["estimated_max_cost"],
            "remaining_daily_request_allowance": estimate["remaining_daily_request_allowance"],
        }

    def pre_run_cost_estimate(self, run_id: int | None = None) -> Dict[str, Any]:
        summary = _get_api_usage_summary(self.conn, provider=self.provider, run_id=run_id)
        remaining_daily = max(0, self.settings.max_requests_per_day - int(summary["requests_used_today"]))
        month_used = self._requests_used_this_month()
        cost_per_request = max(float(self.settings.cost_per_request), 0.000001)
        budget_request_limit = int(float(self.settings.monthly_budget_usd) / cost_per_request)
        monthly_hard_remaining = max(0, int(self.settings.monthly_hard_stop) - month_used)
        monthly_limit_remaining = max(0, int(self.settings.monthly_request_limit) - month_used)
        monthly_budget_request_remaining = max(0, budget_request_limit - month_used)
        monthly_budget_remaining = max(0.0, float(self.settings.monthly_budget_usd) - month_used * cost_per_request)
        max_run = max(0, self.settings.max_requests_per_run)
        run_used = int(summary["requests_used_in_run"]) if run_id is not None else 0
        remaining_run = max(0, max_run - run_used)
        max_allowed = (
            min(
                remaining_run,
                remaining_daily,
                monthly_hard_remaining,
                monthly_limit_remaining,
                monthly_budget_request_remaining,
            )
            if self.is_enabled()
            else 0
        )
        estimated_max_cost = round(max_allowed * cost_per_request, 4)
        projected_monthly_requests = month_used + max_allowed
        projected_monthly_cost = round(projected_monthly_requests * cost_per_request, 4)
        monthly_soft_limit_reached = month_used >= int(self.settings.monthly_soft_limit)
        monthly_hard_stop_reached = (
            month_used >= int(self.settings.monthly_hard_stop)
            or month_used >= int(self.settings.monthly_request_limit)
            or (month_used * cost_per_request) >= float(self.settings.monthly_budget_usd)
        )
        projected_soft_limit_exceeded = projected_monthly_requests >= int(self.settings.monthly_soft_limit)
        projected_hard_stop_exceeded = (
            projected_monthly_requests >= int(self.settings.monthly_hard_stop)
            or projected_monthly_requests >= int(self.settings.monthly_request_limit)
            or projected_monthly_cost >= float(self.settings.monthly_budget_usd)
        )
        monthly_warning = ""
        if monthly_hard_stop_reached:
            monthly_warning = "Monthly Brave Search hard stop reached. Increase limit or wait until next billing cycle."
        elif projected_hard_stop_exceeded:
            monthly_warning = "This run would exceed the monthly Brave Search hard stop. Change limits before starting."
        elif monthly_soft_limit_reached or projected_soft_limit_exceeded:
            monthly_warning = "Monthly Brave Search soft limit reached or would be reached by this run. Confirm before continuing."
        elif not self.is_enabled():
            monthly_warning = "Brave Search is disabled or the API key is missing. Existing fallback discovery will be used."
        return {
            "provider": self.provider,
            "brave_enabled": bool(self.settings.enabled),
            "provider_configured": self.is_configured(),
            "current_configured_provider": "Brave Search API" if self.is_enabled() else "fallback/manual discovery",
            "max_requests_allowed_this_run": max_allowed,
            "configured_run_limit": max_run,
            "configured_daily_limit": self.settings.max_requests_per_day,
            "requests_used_in_run": run_used,
            "requests_used_today": int(summary["requests_used_today"]),
            "remaining_daily_request_allowance": remaining_daily,
            "monthly_budget_usd": float(self.settings.monthly_budget_usd),
            "monthly_budget_request_limit": budget_request_limit,
            "monthly_request_limit": int(self.settings.monthly_request_limit),
            "monthly_soft_limit": int(self.settings.monthly_soft_limit),
            "monthly_hard_stop": int(self.settings.monthly_hard_stop),
            "requests_used_this_month": month_used,
            "estimated_cost_this_month": round(month_used * cost_per_request, 4),
            "remaining_monthly_requests": min(
                monthly_hard_remaining,
                monthly_limit_remaining,
                monthly_budget_request_remaining,
            ),
            "remaining_monthly_budget_usd": round(monthly_budget_remaining, 4),
            "estimated_max_cost": estimated_max_cost,
            "projected_monthly_requests": projected_monthly_requests,
            "projected_monthly_cost": projected_monthly_cost,
            "monthly_soft_limit_reached": monthly_soft_limit_reached,
            "monthly_hard_stop_reached": monthly_hard_stop_reached,
            "projected_soft_limit_exceeded": projected_soft_limit_exceeded,
            "projected_hard_stop_exceeded": projected_hard_stop_exceeded,
            "run_start_blocked": monthly_hard_stop_reached or projected_hard_stop_exceeded,
            "monthly_warning": monthly_warning,
            "warning": monthly_warning,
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
        language: str | None = None,
        safesearch: str | None = None,
        task_limit_override: int | None = None,
        lead_id: int | None = None,
        respect_query_memory: bool = True,
        max_retries: int = 1,
    ) -> List[Dict[str, Any]]:
        query = " ".join(str(query or "").split())
        if not self.settings.enabled:
            raise BraveConfigurationError("Brave Search is disabled.")
        if not self.settings.api_key:
            raise BraveConfigurationError("Brave Search API key is missing.")
        if not query:
            raise BraveSearchError("Brave Search query is empty.")
        if lead_id is not None and ":lead:" not in request_type:
            request_type = f"{request_type}:lead:{lead_id}"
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
                raise BraveLimitReached(reason)

        attempts = max(1, int(max_retries or 0) + 1)
        last_error: Exception | None = None
        for attempt in range(attempts):
            self._check_limits(
                run_id=run_id,
                task_id=task_id,
                lead_id=lead_id,
                query=query,
                request_type=request_type,
                task_limit_override=task_limit_override,
            )
            if self.settings.delay_seconds > 0:
                time.sleep(float(self.settings.delay_seconds))
            try:
                return self._call_brave(
                    query=query,
                    run_id=run_id,
                    task_id=task_id,
                    request_type=request_type,
                    count=count,
                    country=country,
                    language=language,
                    safesearch=safesearch,
                )
            except BraveRateLimited:
                raise
            except BraveSearchError as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                time.sleep(min(2.0, max(0.25, self.settings.delay_seconds)))
        raise last_error or BraveSearchError("Brave Search failed.")

    def _month_start(self) -> str:
        now = datetime.now(timezone.utc)
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()

    def _requests_used_this_month(self) -> int:
        return _get_api_usage_count(self.conn, provider=self.provider, since=self._month_start())

    def _check_limits(
        self,
        *,
        run_id: int | None,
        task_id: int | None,
        lead_id: int | None,
        query: str,
        request_type: str,
        task_limit_override: int | None = None,
    ) -> None:
        month_used = self._requests_used_this_month()
        cost_per_request = max(float(self.settings.cost_per_request), 0.000001)
        monthly_spend = month_used * cost_per_request
        if month_used >= int(self.settings.monthly_hard_stop) or monthly_spend >= float(self.settings.monthly_budget_usd):
            message = "Monthly Brave Search hard stop reached. Increase limit or wait until next billing cycle."
            self._record_blocked_usage(
                run_id=run_id,
                task_id=task_id,
                query=query,
                request_type=request_type,
                status="monthly_hard_stop_reached",
                message=message,
            )
            raise BraveLimitReached(message)
        if month_used >= int(self.settings.monthly_request_limit):
            self._record_blocked_usage(
                run_id=run_id,
                task_id=task_id,
                query=query,
                request_type=request_type,
                status="monthly_limit_reached",
                message="Brave monthly request limit reached.",
            )
            raise BraveLimitReached("Brave monthly request limit reached.")
        today_since = f"{datetime.now(timezone.utc).date().isoformat()}T00:00:00"
        day_used = _get_api_usage_count(self.conn, provider=self.provider, since=today_since)
        if day_used >= int(self.settings.max_requests_per_day):
            self._record_blocked_usage(
                run_id=run_id,
                task_id=task_id,
                query=query,
                request_type=request_type,
                status="daily_limit_reached",
                message="Brave daily request limit reached.",
            )
            raise BraveLimitReached("Brave daily request limit reached.")
        if run_id is not None:
            run_used = _get_api_usage_count(self.conn, provider=self.provider, run_id=run_id)
            if run_used >= int(self.settings.max_requests_per_run):
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=request_type,
                    status="run_limit_reached",
                    message="Brave per-run request limit reached.",
                )
                raise BraveLimitReached("Brave per-run request limit reached.")
        if task_id is not None:
            task_limit = int(task_limit_override or self.settings.max_requests_per_task)
            task_used = _get_api_usage_count(self.conn, provider=self.provider, task_id=task_id)
            if task_used >= task_limit:
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=request_type,
                    status="task_limit_reached",
                    message="Brave per-task request limit reached.",
                )
                raise BraveLimitReached("Brave per-task request limit reached.")
        if lead_id is not None:
            # Lead-scoped calls are recorded through task_id when available; this cap is enforced
            # through request_type text so it stays additive without adding a new schema column.
            lead_used = _get_api_usage_count(
                self.conn,
                provider=self.provider,
                run_id=run_id,
                request_type=request_type,
            )
            if lead_used >= int(self.settings.max_requests_per_lead):
                self._record_blocked_usage(
                    run_id=run_id,
                    task_id=task_id,
                    query=query,
                    request_type=f"{request_type}:lead:{lead_id}",
                    status="lead_limit_reached",
                    message="Brave per-lead request limit reached.",
                )
                raise BraveLimitReached("Brave per-lead request limit reached.")

    def _call_brave(
        self,
        *,
        query: str,
        run_id: int | None,
        task_id: int | None,
        request_type: str,
        count: int | None,
        country: str | None,
        language: str | None,
        safesearch: str | None,
    ) -> List[Dict[str, Any]]:
        requested_count = int(count or self.settings.results_per_query or 10)
        params: Dict[str, Any] = {
            "q": query,
            "count": max(1, min(requested_count, int(self.settings.results_per_query or 10), 20)),
            "search_lang": language or self.settings.language,
            "safesearch": safesearch or self.settings.safesearch,
        }
        country_value = (country or self.settings.country or "").strip()
        if country_value and len(country_value) == 2:
            params["country"] = country_value.upper()
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.settings.api_key,
        }
        try:
            if self._http_client is not None:
                response = self._http_client.get(self.settings.endpoint, params=params, headers=headers)
            else:
                with httpx.Client(timeout=float(self.settings.timeout_seconds)) as client:
                    response = client.get(self.settings.endpoint, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "timeout", None, "Brave request timed out.")
            raise BraveSearchError("Brave request timed out.") from exc
        except httpx.HTTPError as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "error", None, "Brave request failed.")
            raise BraveSearchError("Brave request failed.") from exc

        http_status = int(getattr(response, "status_code", 0) or 0)
        if http_status == 429:
            self._record_paid_usage(
                run_id,
                task_id,
                query,
                request_type,
                "rate_limited",
                http_status,
                "Brave rate limit reached.",
            )
            raise BraveRateLimited("Brave rate limit reached.")
        if http_status < 200 or http_status >= 300:
            response_detail = ""
            try:
                response_detail = str(response.text or "")[:240]
            except Exception:
                response_detail = ""
            message = f"Brave returned HTTP {http_status}."
            if response_detail:
                message = f"{message} {response_detail}"
            self._record_paid_usage(
                run_id,
                task_id,
                query,
                request_type,
                "error",
                http_status,
                message,
            )
            raise BraveSearchError(message)

        try:
            payload = response.json()
        except ValueError as exc:
            self._record_paid_usage(run_id, task_id, query, request_type, "error", http_status, "Invalid Brave JSON response.")
            raise BraveSearchError("Invalid Brave JSON response.") from exc

        raw_results = payload.get("web", {}).get("results", []) if isinstance(payload, dict) else []
        searched_at = utc_now()
        normalized: List[Dict[str, Any]] = []
        seen_urls: set[str] = set()
        for idx, item in enumerate(raw_results, start=1):
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            normalized.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "url": url,
                    "snippet": str(item.get("description") or item.get("snippet") or "").strip(),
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
            "brave_search_request",
            f"Brave Search request status: {status}.",
            source="brave_search",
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
            "brave_search_blocked",
            message,
            source="brave_search",
            metadata={"run_id": run_id, "task_id": task_id, "query": query, "status": status},
        )


def brave_cooldown_timestamp(hours: int = 1) -> str:
    return (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=hours)).isoformat()
