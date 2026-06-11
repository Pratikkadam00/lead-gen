from __future__ import annotations

import asyncio

from app.agents.meta_ad_check_agent import MetaAdCheckAgent
from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.core.logger import utc_now
from app.services.scoring_service import ScoringService


class FakeGuard:
    def __init__(self, conn):
        self.conn = conn
        self.checked_urls = []

    def assert_source_allowed(self, connector_name: str, confirmed: bool = True):
        return True

    def assert_public_page_allowed(self, url: str, confirmed: bool = True) -> str:
        self.checked_urls.append(url)
        return url


def test_meta_ad_check_active_cards_found(temp_db):
    guard = FakeGuard(temp_db)
    agent = MetaAdCheckAgent(guard)

    async def fake_count(_url: str) -> int:
        return 3

    agent._visible_ad_card_count = fake_count

    result = asyncio.run(agent.check_active_ads("Emaar Properties", "AE", domain_or_url="https://emaar.com"))

    assert result["active_ads_found"] is True
    assert result["ad_count_estimate"] == "1-5"


def test_meta_ad_check_no_cards_found(temp_db):
    guard = FakeGuard(temp_db)
    agent = MetaAdCheckAgent(guard)

    async def fake_count(_url: str) -> int:
        return 0

    agent._visible_ad_card_count = fake_count

    result = asyncio.run(agent.check_active_ads("Quiet Developer", "AE", domain_or_url="https://quiet.example"))

    assert result["active_ads_found"] is False
    assert result["ad_count_estimate"] == "0"


def test_meta_ad_check_timeout_returns_false_without_raising(temp_db):
    guard = FakeGuard(temp_db)
    agent = MetaAdCheckAgent(guard)

    async def fake_timeout(_url: str) -> int:
        raise TimeoutError("page timed out")

    agent._visible_ad_card_count = fake_timeout

    result = asyncio.run(agent.check_active_ads("Slow Developer", "AE", domain_or_url="https://slow.example"))

    assert result["active_ads_found"] is False
    assert result["ad_count_estimate"] == "unknown"


def test_meta_ad_check_url_encodes_company_and_country(temp_db):
    agent = MetaAdCheckAgent(FakeGuard(temp_db))

    url = agent.build_check_url("Meraas Luxury Homes", "AE")

    assert "q=Meraas+Luxury+Homes" in url
    assert "country=AE" in url
    assert "active_status=active" in url


def test_meta_ad_check_uses_30_day_domain_cooldown(temp_db):
    guard = FakeGuard(temp_db)
    agent = MetaAdCheckAgent(guard)
    agent._store_domain_result("emaar.com", True, utc_now())

    async def should_not_be_called(_url: str) -> int:
        raise AssertionError("Playwright check should be skipped during cooldown")

    agent._visible_ad_card_count = should_not_be_called

    result = asyncio.run(agent.check_active_ads("Emaar Properties", "AE", domain_or_url="https://emaar.com"))

    assert result["active_ads_found"] is True
    assert result["ad_count_estimate"] == "cached"
    assert result["cached"] is True
    assert guard.checked_urls == []


def test_account_intelligence_meta_check_uses_domain_fallback_for_placeholder_name(temp_db):
    agent = AccountIntelligenceAgent(FakeGuard(temp_db))

    name = agent._meta_company_name(
        {
            "clean_company_name": "Example Corporation",
            "company_name": "Example Corporation",
            "business_name": "Example Corporation",
            "official_website": "https://opr.ae",
        },
        "https://opr.ae",
    )

    assert name == "OPR"


def test_account_intelligence_meta_check_skips_generic_name_without_website(temp_db):
    agent = AccountIntelligenceAgent(FakeGuard(temp_db))

    name = agent._meta_company_name({"clean_company_name": "Real Estate"}, "")

    assert name == ""


def test_scoring_service_adds_named_meta_ads_trigger_bonus():
    lead = {
        "business_name": "Emaar Properties",
        "category": "luxury real estate developer",
        "website": "https://emaar.com",
        "official_website": "https://emaar.com",
        "official_website_confidence_score": 90,
        "real_estate_relevance_score": 90,
        "location_match": True,
        "city": "Dubai",
        "public_email": "sales@emaar.com",
        "email_confidence_score": 90,
        "email_contact_intent": "sales_contact",
        "best_contact_path": "sales@emaar.com",
        "best_contact_path_quality": "strong",
        "has_contact_path": True,
        "not_duplicate": True,
        "validation_status": "verified",
        "notes": "currently_running_meta_ads",
    }

    result = ScoringService().score(lead, audit={"load_status": "completed", "has_projects": True})

    assert result.score_breakdown["currently_running_meta_ads"] == 10
