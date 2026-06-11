from __future__ import annotations

import sqlite3

import pytest

from app.services.brave_search_service import BraveConfigurationError, BraveSearchError, BraveSearchService
from app.services.export_service import ExportService, SALES_ACTION_COLUMNS
from tests.backend_test_utils import SECRET
from tests.test_usage_and_budget_limits import FakeClient, FakeResponse


def test_missing_provider_key_returns_clear_non_secret_error(temp_db):
    service = BraveSearchService(temp_db, env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": ""})
    with pytest.raises(BraveConfigurationError) as exc:
        service.search("Dubai developer", respect_query_memory=False)
    assert "missing" in str(exc.value).lower()
    assert SECRET not in str(exc.value)


def test_invalid_provider_response_fails_safely(temp_db):
    service = BraveSearchService(
        temp_db,
        env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": SECRET, "BRAVE_SEARCH_DELAY_SECONDS": "0"},
        http_client=FakeClient(FakeResponse(status_code=200, payload=ValueError("bad json"))),
    )
    with pytest.raises(BraveSearchError) as exc:
        service.search("Dubai developer", respect_query_memory=False, max_retries=0)
    assert "invalid" in str(exc.value).lower()
    assert SECRET not in str(exc.value)


def test_export_write_error_is_clear(monkeypatch, tmp_path):
    service = ExportService(tmp_path)

    def fail_open(*args, **kwargs):
        raise OSError("folder is not writable")

    monkeypatch.setattr(type(tmp_path / "x.csv"), "open", fail_open, raising=False)
    with pytest.raises(OSError) as exc:
        service.to_csv_with_columns([{"Company": "A"}], "x.csv", ["Company"])
    assert "writable" in str(exc.value).lower()


def test_database_unavailable_error_is_not_secret_bearing():
    conn = sqlite3.connect(":memory:")
    conn.close()
    with pytest.raises(sqlite3.ProgrammingError) as exc:
        conn.execute("SELECT 1")
    assert SECRET not in str(exc.value)


def test_malformed_candidate_like_empty_query_fails_plainly(temp_db):
    service = BraveSearchService(temp_db, env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": SECRET})
    with pytest.raises(BraveSearchError) as exc:
        service.search("", respect_query_memory=False)
    assert "query is empty" in str(exc.value).lower()
