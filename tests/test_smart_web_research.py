from __future__ import annotations

import app.main as main_module
from app.connectors.smart_web_search_connector import SearchResult, SmartWebSearchConnector
from fastapi.testclient import TestClient


def test_smart_query_builder_targets_city_and_segment():
    connector = SmartWebSearchConnector()

    queries = connector.build_queries("Mumbai", "luxury real estate developers")

    assert queries
    assert all("Mumbai" in query for query in queries)
    assert any("official website" in query for query in queries)


def test_smart_query_builder_supports_dubai_uae_market():
    connector = SmartWebSearchConnector()

    queries = connector.build_queries(
        "Dubai",
        "luxury real estate developers",
        country="United Arab Emirates",
    )

    assert queries
    assert all("Dubai" in query for query in queries)
    assert any("UAE" in query for query in queries)


def test_unsupported_brave_country_codes_are_not_sent():
    connector = SmartWebSearchConnector()

    assert connector._market_config("Singapore")["brave_country"] is None
    assert connector._market_config("Qatar")["brave_country"] is None


def test_portal_seed_query_builder_targets_supported_markets():
    connector = SmartWebSearchConnector()

    uae_queries = connector.build_portal_seed_queries(
        "Dubai",
        "premium real estate brokerage",
        country="United Arab Emirates",
    )
    india_queries = connector.build_portal_seed_queries(
        "Pune",
        "real estate developer",
        country="India",
    )
    unknown_queries = connector.build_portal_seed_queries(
        "London",
        "estate agency",
        country="United Kingdom",
    )

    assert any("site:propertyfinder.ae" in query or "site:bayut.com" in query for query in uae_queries)
    assert any("site:99acres.com" in query or "site:housing.com" in query for query in india_queries)
    assert unknown_queries == []


def test_smart_result_filter_rejects_directories_and_keeps_official_sites():
    connector = SmartWebSearchConnector()
    results = [
        SearchResult(
            title="Aurum Heights Developers - Luxury Real Estate",
            url="https://aurumheights.example/projects",
            snippet="Premium residences and new launch projects.",
            query="luxury real estate developers Mumbai official website",
        ),
        SearchResult(
            title="Aurum Heights on Magicbricks",
            url="https://www.magicbricks.com/aurum-heights",
            snippet="Directory listing.",
            query="luxury real estate developers Mumbai official website",
        ),
        SearchResult(
            title="Instagram profile",
            url="https://instagram.com/aurumheights",
            snippet="Social page.",
            query="luxury real estate developers Mumbai official website",
        ),
    ]

    candidates = connector.results_to_candidates(
        results,
        city="Mumbai",
        category="luxury real estate developers",
        max_candidates=10,
    )

    assert len(candidates) == 1
    assert candidates[0].website == "https://aurumheights.example"
    assert candidates[0].source_name == "smart_web_research"


def test_smart_result_filter_rejects_dubai_listing_directories():
    connector = SmartWebSearchConnector()
    results = [
        SearchResult(
            title="Luxury Real Estate Developer Dubai | Official Website",
            url="https://exampleluxury.ae/projects",
            snippet="Luxury residences developer in Dubai.",
            query="luxury real estate developers Dubai UAE official website",
        ),
        SearchResult(
            title="Dubai properties on Bayut",
            url="https://www.bayut.com/for-sale/property/dubai/",
            snippet="Listing directory.",
            query="luxury real estate developers Dubai UAE official website",
        ),
    ]

    candidates = connector.results_to_candidates(
        results,
        city="Dubai",
        country="United Arab Emirates",
        category="luxury real estate developers",
        max_candidates=10,
    )

    assert len(candidates) == 1
    assert candidates[0].website == "https://exampleluxury.ae"
    assert candidates[0].location == "United Arab Emirates"


def test_smart_result_business_name_uses_domain_brand_when_title_is_seo_phrase():
    connector = SmartWebSearchConnector()

    assert connector._business_name_from_result("Buy Property In UAE | Official Website", "leaddevelopment.ae") == "Lead Development"
    assert connector._business_name_from_result("Top New York Real Estate Agents", "nobleblackandpartners.com") == "Noble Black & Partners"


def test_portal_result_visible_official_website_becomes_candidate_only():
    connector = SmartWebSearchConnector()
    results = [
        SearchResult(
            title="Aurum Heights Developers on Property Finder",
            url="https://www.propertyfinder.ae/en/broker/aurum-heights-developers-123",
            snippet="Luxury real estate developer in Dubai. Official website: https://www.aurumheights.ae",
            provider="brave_api_metered",
            query='site:propertyfinder.ae "Dubai" real estate developer official website',
        )
    ]

    candidates = connector.results_to_candidates(
        results,
        city="Dubai",
        country="United Arab Emirates",
        category="real estate developer",
        max_candidates=10,
    )

    assert len(candidates) == 1
    assert candidates[0].website == "https://www.aurumheights.ae"
    assert candidates[0].source_url == "https://www.propertyfinder.ae/en/broker/aurum-heights-developers-123"
    assert candidates[0].raw_data["portal_seed"] is True
    assert candidates[0].raw_data["portal_page_exportable"] is False
    assert candidates[0].raw_data["requires_official_website_verification"] is True


def test_portal_result_without_visible_official_website_is_not_candidate():
    connector = SmartWebSearchConnector()
    results = [
        SearchResult(
            title="Bayut agency listing",
            url="https://www.bayut.com/companies/example-real-estate-123",
            snippet="Real estate agency profile with listings in Dubai.",
            provider="brave_api_metered",
            query='site:bayut.com "Dubai" premium brokerage contact',
        )
    ]

    candidates = connector.results_to_candidates(
        results,
        city="Dubai",
        country="United Arab Emirates",
        category="premium brokerage",
        max_candidates=10,
    )

    assert candidates == []


def test_portal_url_is_never_treated_as_official_site():
    connector = SmartWebSearchConnector()

    assert connector._official_site_url("https://www.bayut.com/companies/example-real-estate-123") is None
    assert connector._official_site_url("https://www.propertyfinder.ae/en/broker/example-123") is None


def test_seed_fallback_returns_verified_dubai_official_sources():
    connector = SmartWebSearchConnector()

    candidates = connector.seed_candidates(
        city="Dubai",
        country="United Arab Emirates",
        category="luxury real estate developers",
        max_candidates=5,
    )

    assert len(candidates) >= 3
    assert all(candidate.website.startswith("https://") for candidate in candidates)
    assert all(candidate.source_name == "smart_web_research" for candidate in candidates)
    assert candidates[0].raw_data["provider"] == "verified_seed_fallback"



def test_smart_research_endpoint_requires_confirmation(tmp_path, monkeypatch):
    from app.core.database import get_connection, init_db

    db_path = tmp_path / "api_test.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        response = client.post(
            "/research/smart-web",
            json={"city": "Mumbai", "segment": "luxury real estate developers", "confirmed": False},
        )

    assert response.status_code == 400
    assert "confirmation" in response.json()["detail"].lower()


def test_smart_research_endpoint_runs_agent_when_confirmed(tmp_path, monkeypatch):
    from app.core.database import get_connection, init_db

    db_path = tmp_path / "api_test.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    class FakeSmartResearchAgent:
        def __init__(self, _guard):
            pass

        def run(self, **_kwargs):
            return {"candidate_count": 2, "saved_count": 1, "lead_ids": [1], "duplicates": []}

    monkeypatch.setattr(main_module, "get_connection", connection_factory)
    monkeypatch.setattr(main_module, "SmartResearchAgent", FakeSmartResearchAgent)

    with TestClient(main_module.app) as client:
        response = client.post(
            "/research/smart-web",
            json={
                "city": "Mumbai",
                "country": "India",
                "segment": "luxury real estate developers",
                "max_leads": 5,
                "confirmed": True,
            },
        )

    assert response.status_code == 200
    assert response.json()["saved_count"] == 1
