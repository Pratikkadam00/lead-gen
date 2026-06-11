from __future__ import annotations

import os
from typing import Any, Dict, Iterable


def _truthy(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _configured(value: Any) -> bool:
    return bool(str(value or "").strip())


def get_discovery_source_health(
    *,
    mode: str = "research",
    env: Dict[str, Any] | None = None,
    approved_providers: Iterable[str] | None = None,
) -> Dict[str, Any]:
    """Describe currently available discovery sources without starting collection."""

    env = env if env is not None else os.environ
    mode = (mode or "research").strip().lower()
    if mode in {"manual", "manual_only", "csv", "manual_csv"}:
        return {
            "available_sources": ["manual input / CSV"],
            "active_source": "manual input / CSV",
            "has_search_api_key": False,
            "estimated_discovery_quality": "depends_on_input",
            "warning_message": "Discovery depends on uploaded/user-provided records.",
            "recommended_action": "Upload a clean CSV or paste verified business records with official websites when possible.",
        }

    bing_configured = _configured(env.get("BING_SEARCH_API_KEY"))
    brave_enabled = _truthy(env.get("BRAVE_SEARCH_ENABLED"), default=False)
    brave_configured = brave_enabled and _configured(env.get("BRAVE_SEARCH_API_KEY"))
    google_cse_enabled = _truthy(env.get("GOOGLE_CSE_ENABLED"), default=False)
    google_cse_configured = (
        google_cse_enabled
        and _configured(env.get("GOOGLE_CSE_API_KEY"))
        and _configured(env.get("GOOGLE_CSE_ENGINE_ID"))
    )
    duckduckgo_enabled = _truthy(env.get("ENABLE_PUBLIC_SEARCH_FALLBACK"), default=True)
    extra_providers = [provider for provider in (approved_providers or []) if str(provider).strip()]

    available_sources = ["manual input / CSV", "verified fallback seeds"]
    if duckduckgo_enabled:
        available_sources.append("DuckDuckGo fallback")
    if bing_configured:
        available_sources.append("Bing API")
    if google_cse_configured:
        available_sources.append("Google Custom Search API")
    if brave_configured:
        available_sources.append("Brave API")
    for provider in extra_providers:
        if provider not in available_sources:
            available_sources.append(str(provider))

    has_search_api_key = bool(bing_configured or brave_configured or google_cse_configured or extra_providers)
    if brave_configured:
        active_source = "Brave API"
    elif google_cse_configured:
        active_source = "Google Custom Search API"
    elif bing_configured:
        active_source = "Bing API"
    elif duckduckgo_enabled:
        active_source = "DuckDuckGo fallback"
    elif "verified fallback seeds" in available_sources:
        active_source = "verified fallback seeds"
    else:
        active_source = "manual input / CSV"

    if has_search_api_key:
        quality = "high"
        warning = "Search API configured. Discovery should be more reliable, but quality still depends on source availability and filters."
        recommended = "Run a small controlled plan first, then review candidate quality and export fresh qualified leads only."
    elif duckduckgo_enabled:
        quality = "medium"
        warning = "Discovery may be limited for arbitrary countries/cities because no search API is configured."
        recommended = "For reliable country/city discovery, configure Bing or Brave API; otherwise use verified seeds or manual CSV for important runs."
    else:
        quality = "low"
        warning = "Discovery may be limited for arbitrary countries/cities because no search API is configured."
        recommended = "Enable the public fallback or configure Bing/Brave API; manual CSV and verified fallback seeds remain available."

    return {
        "available_sources": available_sources,
        "active_source": active_source,
        "has_search_api_key": has_search_api_key,
        "estimated_discovery_quality": quality,
        "warning_message": warning,
        "recommended_action": recommended,
    }
