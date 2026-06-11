from __future__ import annotations

import asyncio

from app.agents.portal_seed_agent import PortalSeedAgent
from app.core.database import create_research_run, mark_domain_visited
from app.services.lead_yield_report_service import generate_lead_yield_report
from app.services.memory_service import list_researched_domains


PORTAL_HTML = """
<html>
  <body>
    <article class="developer-card">
      <a href="/en/developers/emaar-properties"><h2>Emaar Properties</h2></a>
      <a href="https://www.emaar.com/">Official Website</a>
    </article>
    <div class="builder company-card">
      <h3>Nakheel</h3>
      <a href="/developers/nakheel">View profile</a>
      <a href="https://www.nakheel.com/">Website</a>
    </div>
    <section class="agency-card">
      <h3>Meraas</h3>
      <a href="/developers/meraas">Developer profile</a>
      <a href="https://www.meraas.com/">Website</a>
    </section>
  </body>
</html>
"""


class FakeGuard:
    def __init__(self, conn):
        self.conn = conn
        self.checked_urls = []

    def assert_public_page_allowed(self, url: str, confirmed: bool = True) -> str:
        self.checked_urls.append(url)
        return url


def test_portal_seed_agent_extracts_three_developers_with_source_type(temp_db):
    guard = FakeGuard(temp_db)
    agent = PortalSeedAgent(guard)

    async def fake_render(_url: str) -> str:
        return PORTAL_HTML

    agent._render_portal_html = fake_render

    records = asyncio.run(agent.fetch_portal_companies("United Arab Emirates", "Dubai", max_results=10))

    assert len(records) == 3
    assert {record["company_name"] for record in records} == {"Emaar Properties", "Nakheel", "Meraas"}
    assert {record["source_type"] for record in records} == {"portal_seed"}
    assert all(record["source_portal_url"].startswith("https://www.propertyfinder.ae") for record in records)
    assert "https://www.emaar.com/" in guard.checked_urls


def test_portal_seed_agent_unsupported_country_returns_empty(temp_db):
    guard = FakeGuard(temp_db)
    agent = PortalSeedAgent(guard)

    records = asyncio.run(agent.fetch_portal_companies("Brazil", "Sao Paulo"))

    assert records == []


def test_portal_seed_agent_keeps_company_without_official_url(temp_db):
    guard = FakeGuard(temp_db)
    agent = PortalSeedAgent(guard)

    async def fake_render(_url: str) -> str:
        return """
        <div class="developer-card">
          <h3>Example Future Homes</h3>
          <a href="/developers/example-future-homes">Profile</a>
        </div>
        """

    agent._render_portal_html = fake_render

    records = asyncio.run(agent.fetch_portal_companies("UAE", "Dubai"))

    assert records
    assert records[0]["company_name"] == "Example Future Homes"
    assert records[0]["official_website_url"] is None
    assert records[0]["source_type"] == "portal_seed"


def test_propertyfinder_dev_list_extracts_developer_profile_links(temp_db):
    guard = FakeGuard(temp_db)
    agent = PortalSeedAgent(guard)
    html = """
    <a href="/en/new-projects/dev-lp/emaar-properties-100">Emaar Properties</a>
    <a href="/en/new-projects/dev-lp/sobha-realty-200">Sobha Realty</a>
    <a href="/en/new-projects/dev-list/uae/">Top Real Estate Developers in UAE</a>
    """

    records = agent._extract_companies(
        html,
        "https://www.propertyfinder.ae/en/new-projects/dev-list/uae/",
        "United Arab Emirates",
        "Dubai",
    )

    assert [record["company_name"] for record in records] == ["Emaar Properties", "Sobha Realty"]
    assert all("/new-projects/dev-lp/" in record["source_portal_url"] for record in records)


def test_magicbricks_builder_page_extracts_builder_profile_links(temp_db):
    guard = FakeGuard(temp_db)
    agent = PortalSeedAgent(guard)
    html = """
    <a href="https://www.magicbricks.com/owners-properties">Owner Properties</a>
    <a href="https://www.magicbricks.com/Lodha-Developers-Limited-buid-4d423534303136">Lodha Developers Limited</a>
    <a href="https://www.magicbricks.com/Godrej-Properties-buid-4d423530313633">Godrej Properties</a>
    <a href="https://www.magicbricks.com/builders-in-Mumbai">Magicbricks</a>
    """

    records = agent._extract_companies(
        html,
        "https://www.magicbricks.com/builders-in-Mumbai",
        "India",
        "Mumbai",
    )

    assert [record["company_name"] for record in records] == ["Lodha Developers Limited", "Godrej Properties"]
    assert all("-buid-" in record["source_portal_url"] for record in records)


def test_domain_memory_persists_portal_seed_source_type(temp_db):
    run_id = create_research_run(temp_db, "Portal seed run", country="United Arab Emirates", city="Dubai")

    mark_domain_visited(temp_db, "https://www.emaar.com/", run_id=run_id, source_type="portal_seed")

    rows = list_researched_domains(temp_db, {"run_id": run_id})
    assert rows[0]["domain"] == "emaar.com"
    assert rows[0]["source_type"] == "portal_seed"


def test_yield_report_counts_portal_seed_domains(temp_db):
    run_id = create_research_run(temp_db, "Portal seed yield", country="United Arab Emirates", city="Dubai")
    mark_domain_visited(temp_db, "https://www.emaar.com/", run_id=run_id, source_type="portal_seed")
    mark_domain_visited(temp_db, "https://www.example.com/", run_id=run_id, source_type="search")

    report = generate_lead_yield_report(temp_db, run_id)

    assert report["portal_seed_count"] == 1
