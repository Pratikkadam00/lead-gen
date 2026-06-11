from __future__ import annotations

from pathlib import Path

from app.services.brave_search_service import BraveSearchService, BraveSearchSettings, mask_brave_api_key
from tests.backend_test_utils import SECRET, assert_secret_not_present


def test_environment_config_loads_and_missing_provider_key_is_safe(temp_db):
    service = BraveSearchService(temp_db, env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": ""})
    status = service.status()

    assert status["brave_enabled"] is True
    assert status["provider_configured"] is False
    assert status["active"] is False
    assert "missing" in status["monthly_warning"].lower()


def test_configured_provider_key_is_detected_and_masked_without_leak(temp_db):
    service = BraveSearchService(
        temp_db,
        env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": SECRET, "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "7"},
    )

    assert service.is_configured() is True
    assert service.masked_api_key() == "brave_********3456"
    assert service.status()["per_run_limit"] == 7
    assert_secret_not_present(service.status())
    assert SECRET not in service.masked_api_key()


def test_env_example_uses_placeholders_and_gitignore_protects_env():
    root = Path(__file__).resolve().parents[1]
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")

    assert "BRAVE_SEARCH_API_KEY=" in env_example
    assert SECRET not in env_example
    assert any(line.strip() == ".env" for line in gitignore.splitlines())


def test_budget_limits_load_and_invalid_values_fall_back_safely():
    settings = BraveSearchSettings.from_env(
        {
            "BRAVE_SEARCH_API_KEY": SECRET,
            "BRAVE_SEARCH_ENABLED": "true",
            "BRAVE_SEARCH_MONTHLY_BUDGET_USD": "25",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_DAY": "not-a-number",
            "BRAVE_SEARCH_MAX_REQUESTS_PER_RUN": "50",
        }
    )

    assert settings.monthly_budget_usd == 25
    assert settings.max_requests_per_run == 50
    assert isinstance(settings.max_requests_per_day, int)


def test_status_payload_does_not_expose_key_field_or_secret(temp_db):
    service = BraveSearchService(temp_db, env={"BRAVE_SEARCH_ENABLED": "true", "BRAVE_SEARCH_API_KEY": SECRET})
    status = service.status()

    assert "api_key" not in status
    assert "masked_api_key" not in status
    assert_secret_not_present(status)
    assert mask_brave_api_key(SECRET).endswith("3456")
