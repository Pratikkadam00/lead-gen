from __future__ import annotations

import httpx

from app.connectors.smart_web_search_connector import SearchResult, SmartWebSearchConnector
from app.core.database import (
    create_research_run,
    create_search_task,
    get_api_usage_summary,
    get_connection,
    get_full_lead_records,
    init_db,
    list_api_usage,
    mark_query_searched,
)
from app.services.brave_search_service import BraveLimitReached
from app.services.discovery_health_service import get_discovery_source_health
from app.services.google_cse_search_service import (
    GoogleCSELimitReached,
    GoogleCSESearchService,
    mask_google_cse_key,
)


class FakeGoogleResponse:
    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {
            "items": [
                {
                    "title": "Aurum Dubai Developer Official Site",
                    "link": "https://aurum-dubai.example/contact",
                    "snippet": "Luxury real estate developer in Dubai with inquiry form.",
                }
            ]
        }
        self.text = "fake google response"

    def json(self):
        return self._payload


class FakeGoogleClient:
    def __init__(self, *, status_code: int = 200, timeout: bool = False):
        self.status_code = status_code
        self.timeout = timeout
        self.calls = 0
        self.last_params = {}

    def get(self, _endpoint, *, params=None, headers=None):
        self.calls += 1
        self.last_params = dict(params or {})
        assert "key" in self.last_params
        assert headers and "Authorization" not in headers
        if self.timeout:
            raise httpx.TimeoutException("timeout")
        return FakeGoogleResponse(status_code=self.status_code)


def _google_env(**overrides):
    env = {
        "GOOGLE_CSE_ENABLED": "true",
        "GOOGLE_CSE_API_KEY": "google-test-key-1234",
        "GOOGLE_CSE_ENGINE_ID": "search-engine-id",
        "GOOGLE_CSE_MAX_REQUESTS_PER_RUN": "2",
        "GOOGLE_CSE_MAX_REQUESTS_PER_DAY": "3",
        "GOOGLE_CSE_MAX_REQUESTS_PER_TASK": "1",
        "GOOGLE_CSE_RESULTS_PER_QUERY": "5",
        "GOOGLE_CSE_COST_PER_REQUEST": "0.005",
        "GOOGLE_CSE_DELAY_SECONDS": "0",
    }
    env.update(overrides)
    return env


def test_google_cse_missing_key_disables_cleanly(tmp_path):
    conn = get_connection(tmp_path / "google_missing.db")
    init_db(conn)

    service = GoogleCSESearchService(
        conn,
        env={"GOOGLE_CSE_ENABLED": "true", "GOOGLE_CSE_API_KEY": "", "GOOGLE_CSE_ENGINE_ID": ""},
    )
    status = service.status()

    assert service.is_enabled() is False
    assert status["provider_configured"] is False
    assert status["engine_configured"] is False
    assert mask_google_cse_key("google-test-key-1234") == "google_cse_********1234"
    conn.close()


def test_google_cse_search_records_usage_and_returns_candidates_only(tmp_path):
    conn = get_connection(tmp_path / "google_usage.db")
    init_db(conn)
    run_id = create_research_run(conn, run_name="google usage run", status="created")
    task_id = create_search_task(
        conn,
        {
            "run_id": run_id,
            "country": "United Arab Emirates",
            "city": "Dubai",
            "niche": "real estate",
            "target_type": "developer",
            "query_template": "google query",
            "final_query": "google query",
            "status": "pending",
        },
    )
    fake_client = FakeGoogleClient()
    lead_count_before = len(get_full_lead_records(conn))

    results = GoogleCSESearchService(conn, env=_google_env(), http_client=fake_client).search(
        "Dubai real estate developer official website",
        run_id=run_id,
        task_id=task_id,
        count=5,
        country="AE",
    )

    usage = get_api_usage_summary(conn, provider="google_cse", run_id=run_id)
    rows = list_api_usage(conn, provider="google_cse", run_id=run_id)

    assert fake_client.calls == 1
    assert fake_client.last_params["cx"] == "search-engine-id"
    assert results[0]["source_provider"] == "google_cse"
    assert usage["requests_used_in_run"] == 1
    assert round(usage["estimated_cost_in_run"], 3) == 0.005
    assert len(get_full_lead_records(conn)) == lead_count_before
    assert all("google-test-key" not in str(row) for row in rows)
    conn.close()


def test_google_cse_query_memory_and_task_limit_do_not_spend_requests(tmp_path):
    conn = get_connection(tmp_path / "google_limits.db")
    init_db(conn)
    run_id = create_research_run(conn, run_name="google memory run", status="created")
    task_id = create_search_task(
        conn,
        {
            "run_id": run_id,
            "query_template": "google memory query",
            "final_query": "google memory query",
            "status": "pending",
        },
    )
    service = GoogleCSESearchService(conn, env=_google_env(), http_client=FakeGoogleClient())
    service.search("first google query", run_id=run_id, task_id=task_id)

    try:
        service.search("second google query same task", run_id=run_id, task_id=task_id)
        assert False, "Expected per-task Google CSE limit"
    except GoogleCSELimitReached:
        pass
    latest = list_api_usage(conn, provider="google_cse", run_id=run_id, limit=1)[0]
    assert latest["status"] == "task_limit_reached"
    assert latest["requests_used"] == 0

    memory_run_id = create_research_run(conn, run_name="google repeated query run", status="created")
    mark_query_searched(conn, "already searched google query", run_id=memory_run_id, result_count=1)
    memory_client = FakeGoogleClient()
    try:
        GoogleCSESearchService(
            conn,
            env=_google_env(GOOGLE_CSE_MAX_REQUESTS_PER_RUN="100", GOOGLE_CSE_MAX_REQUESTS_PER_DAY="100"),
            http_client=memory_client,
        ).search("already searched google query", run_id=memory_run_id)
        assert False, "Expected query memory to skip repeated Google CSE query"
    except GoogleCSELimitReached:
        pass
    assert memory_client.calls == 0
    conn.close()


def test_search_connector_uses_brave_primary_and_google_fallback(monkeypatch, tmp_path):
    conn = get_connection(tmp_path / "provider_route.db")
    init_db(conn)
    connector = SmartWebSearchConnector(conn)
    monkeypatch.setenv("BRAVE_SEARCH_ENABLED", "true")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "brave-key")
    monkeypatch.setenv("GOOGLE_CSE_ENABLED", "true")
    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "google-key")
    monkeypatch.setenv("GOOGLE_CSE_ENGINE_ID", "engine")

    def fake_brave(_self, query, limit, country, **_kwargs):
        return [SearchResult(title="Brave Result", url="https://brave.example", provider="brave_api_metered", query=query)]

    def google_should_not_run(*_args, **_kwargs):
        raise AssertionError("Google CSE should not run while Brave succeeds.")

    monkeypatch.setattr(SmartWebSearchConnector, "_search_brave", fake_brave)
    monkeypatch.setattr(SmartWebSearchConnector, "_search_google_cse", google_should_not_run)
    primary = connector.search("Dubai developer", country="United Arab Emirates")
    assert primary[0].provider == "brave_api_metered"

    def brave_limit(_self, *_args, **_kwargs):
        raise BraveLimitReached("Brave run limit reached.")

    def fake_google(_self, query, limit, country, **_kwargs):
        return [SearchResult(title="Google Result", url="https://google.example", provider="google_cse_api_metered", query=query)]

    monkeypatch.setattr(SmartWebSearchConnector, "_search_brave", brave_limit)
    monkeypatch.setattr(SmartWebSearchConnector, "_search_google_cse", fake_google)
    fallback = connector.search("Dubai developer", country="United Arab Emirates")
    assert fallback[0].provider == "google_cse_api_metered"
    conn.close()


def test_google_cse_health_reports_configured_api():
    health = get_discovery_source_health(
        env={
            "ENABLE_PUBLIC_SEARCH_FALLBACK": "true",
            "BRAVE_SEARCH_ENABLED": "false",
            "BRAVE_SEARCH_API_KEY": "",
            "GOOGLE_CSE_ENABLED": "true",
            "GOOGLE_CSE_API_KEY": "google-key",
            "GOOGLE_CSE_ENGINE_ID": "engine",
        }
    )

    assert health["active_source"] == "Google Custom Search API"
    assert health["has_search_api_key"] is True
    assert health["estimated_discovery_quality"] == "high"
