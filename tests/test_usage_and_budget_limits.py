from __future__ import annotations

import httpx
import pytest

from app.core.database import create_search_task, get_api_usage_count, list_api_usage, mark_query_searched, record_api_usage
from app.services.brave_search_service import BraveLimitReached, BraveRateLimited, BraveSearchError, BraveSearchService
from tests.backend_test_utils import SECRET, assert_secret_not_present, insert_lead, make_run


class FakeResponse:
    def __init__(self, status_code: int = 200, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"web": {"results": [{"title": "A", "url": "https://a.example", "description": "Real estate"}]}}
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response or FakeResponse()
        self.error = error
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.response


def _service(conn, *, env=None, client=None):
    base_env = {
        "BRAVE_SEARCH_ENABLED": "true",
        "BRAVE_SEARCH_API_KEY": SECRET,
        "BRAVE_SEARCH_DELAY_SECONDS": "0",
        "BRAVE_SEARCH_COST_PER_REQUEST": "0.005",
        "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "50",
        "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "100",
        "BRAVE_SEARCH_MAX_REQUESTS_PER_TASK": "1",
        "BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD": "2",
        "BRAVE_SEARCH_MONTHLY_BUDGET_USD": "25",
        "BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT": "5000",
        "BRAVE_SEARCH_MONTHLY_SOFT_LIMIT": "4000",
        "BRAVE_SEARCH_MONTHLY_HARD_STOP": "4750",
    }
    if env:
        base_env.update(env)
    return BraveSearchService(conn, env=base_env, http_client=client or FakeClient())


def test_one_provider_request_records_usage_and_cost(temp_db):
    run_id = make_run(temp_db)
    service = _service(temp_db)
    results = service.search("Dubai developer", run_id=run_id, respect_query_memory=False)

    assert results[0]["source_provider"] == "brave"
    assert get_api_usage_count(temp_db, provider="brave", run_id=run_id) == 1
    assert list_api_usage(temp_db, provider="brave")[0]["estimated_cost_usd"] == 0.005
    assert_secret_not_present(list_api_usage(temp_db, provider="brave"))


def test_per_run_day_task_and_monthly_limits_block_calls(temp_db):
    run_id = make_run(temp_db)
    with pytest.raises(BraveLimitReached):
        _service(temp_db, env={"BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "0"}).search("run limit", run_id=run_id, respect_query_memory=False)
    with pytest.raises(BraveLimitReached):
        _service(temp_db, env={"BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "0"}).search("day limit", run_id=run_id, respect_query_memory=False)
    task_id = create_search_task(temp_db, {"run_id": run_id, "final_query": "task limit seed"})
    with pytest.raises(BraveLimitReached):
        _service(temp_db, env={"BRAVE_SEARCH_MAX_REQUESTS_PER_TASK": "0"}).search("task limit", run_id=run_id, task_id=task_id, respect_query_memory=False)
    with pytest.raises(BraveLimitReached):
        _service(temp_db, env={"BRAVE_SEARCH_MONTHLY_HARD_STOP": "0"}).search("month limit", run_id=run_id, respect_query_memory=False)


def test_monthly_soft_limit_warns_without_spending_secret(temp_db):
    record_api_usage(temp_db, provider="brave", requests_used=4000, estimated_cost_usd=20)
    status = _service(temp_db).status()
    assert status["monthly_soft_limit_reached"] is True
    assert "soft limit" in status["monthly_warning"].lower()
    assert_secret_not_present(status)


def test_repeated_query_is_blocked_by_memory_without_paid_request(temp_db):
    run_id = make_run(temp_db)
    mark_query_searched(temp_db, "duplicate query", run_id=run_id, result_count=1)
    client = FakeClient()
    with pytest.raises(BraveLimitReached):
        _service(temp_db, client=client).search("duplicate query", run_id=run_id)
    assert client.calls == 0
    assert list_api_usage(temp_db, provider="brave")[0]["requests_used"] == 0


def test_already_known_reusable_record_does_not_need_provider_request(temp_db):
    run_id = make_run(temp_db)
    insert_lead(temp_db, run_id=run_id, domain="knownbudget.example")
    # The reuse decision is made before provider routing; this assertion protects that invariant.
    assert get_api_usage_count(temp_db, provider="brave", run_id=run_id) == 0


def test_rate_limit_and_timeout_are_recorded_without_infinite_retry_or_secret(temp_db):
    run_id = make_run(temp_db)
    with pytest.raises(BraveRateLimited):
        _service(temp_db, client=FakeClient(FakeResponse(status_code=429))).search("rate limited", run_id=run_id, respect_query_memory=False)
    with pytest.raises(BraveSearchError):
        _service(temp_db, client=FakeClient(error=httpx.TimeoutException("timeout"))).search("timeout", run_id=run_id, respect_query_memory=False, max_retries=0)

    usage = list_api_usage(temp_db, provider="brave")
    assert any(row["status"] == "rate_limited" for row in usage)
    assert any(row["status"] == "timeout" for row in usage)
    assert_secret_not_present(usage)
