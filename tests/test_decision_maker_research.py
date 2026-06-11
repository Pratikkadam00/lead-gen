from __future__ import annotations

import app.main as main_module
from app.core.database import get_connection, get_lead, init_db, insert_or_update_lead, list_evidence_records, save_decision_maker
from app.models.decision_maker import DecisionMakerResult
from app.models.lead import LeadCreate
from app.services.decision_maker_service import DecisionMakerResearchService
from fastapi.testclient import TestClient


def test_decision_maker_parser_extracts_public_founder_info(temp_db):
    service = DecisionMakerResearchService.__new__(DecisionMakerResearchService)
    html = """
    <html><body>
      <h1>Leadership</h1>
      <p>Hussain Sajwani Founder and Chairman</p>
      <p>Email: sales@example.ae</p>
      <p>Phone: +971 4 123 4567</p>
    </body></html>
    """

    result = service._parse_page("https://example.ae/leadership", html)

    assert result.status == "found"
    assert result.name == "Hussain Sajwani"
    assert result.title in {"Founder", "Chairman"}
    assert result.public_email == "sales@example.ae"
    assert result.public_phone == "+971 4 123 4567"


def test_save_decision_maker_updates_lead_columns(temp_db):
    lead_id, _ = insert_or_update_lead(
        temp_db,
        LeadCreate(business_name="Example Developer", website="https://example.ae"),
    )

    save_decision_maker(
        temp_db,
        lead_id,
        DecisionMakerResult(
            status="found",
            name="Jane Founder",
            title="Founder",
            source_url="https://example.ae/about",
            confidence=90,
            public_email="founder@example.ae",
            public_phone="+971 4 123 4567",
            notes="Public official page.",
        ),
    )

    lead = get_lead(temp_db, lead_id)

    assert lead["decision_maker_name"] == "Jane Founder"
    assert lead["decision_maker_title"] == "Founder"
    assert lead["decision_maker_public_email"] == "founder@example.ae"
    assert lead["decision_maker_status"] == "found"
    assert lead["primary_decision_maker_name"] == "Jane Founder"
    assert lead["primary_decision_maker_confidence"] == "high"


def test_decision_maker_endpoint_requires_confirmation(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        response = client.post("/leads/1/decision-maker", params={"confirmed": False})

    assert response.status_code == 400
    assert "confirmation" in response.json()["detail"].lower()


def test_decision_maker_endpoint_runs_agent_when_confirmed(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    class FakeDecisionMakerAgent:
        def __init__(self, _guard):
            pass

        def research_lead(self, lead_id: int, confirmed: bool):
            return {"lead_id": lead_id, "status": "found", "name": "Jane Founder"}

    monkeypatch.setattr(main_module, "get_connection", connection_factory)
    monkeypatch.setattr(main_module, "DecisionMakerAgent", FakeDecisionMakerAgent)

    with TestClient(main_module.app) as client:
        response = client.post("/leads/22/decision-maker", params={"confirmed": True})

    assert response.status_code == 200
    assert response.json()["name"] == "Jane Founder"


def test_low_confidence_candidate_is_saved_for_review_not_primary(temp_db):
    lead_id, _ = insert_or_update_lead(
        temp_db,
        LeadCreate(business_name="Review Developer", website="https://review.example"),
    )

    save_decision_maker(
        temp_db,
        lead_id,
        DecisionMakerResult(
            status="contact_only",
            source_url="https://review.example/news",
            confidence=60,
            evidence_snippet="Priya Shah, Marketing Director",
            additional_decision_makers=[
                {
                    "name": "Priya Shah",
                    "title": "Marketing Director",
                    "source_url": "https://review.example/news",
                    "confidence": "medium",
                }
            ],
        ),
    )

    lead = get_lead(temp_db, lead_id)
    evidence = list_evidence_records(temp_db, lead_id)

    assert not lead["primary_decision_maker_name"]
    assert "Priya Shah" in lead["additional_decision_makers_json"]
    assert any(row["evidence_type"] == "decision_maker_press_news" for row in evidence)


def test_approve_primary_decision_maker_endpoint_updates_primary(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"
    seed_conn = get_connection(db_path)
    init_db(seed_conn)
    lead_id, _ = insert_or_update_lead(
        seed_conn,
        LeadCreate(business_name="Approve DM Developer", website="https://approvedm.example"),
    )
    seed_conn.close()

    def connection_factory():
        conn = get_connection(db_path)
        init_db(conn)
        return conn

    monkeypatch.setattr(main_module, "get_connection", connection_factory)

    with TestClient(main_module.app) as client:
        response = client.post(
            f"/leads/{lead_id}/decision-maker/approve-primary",
            json={
                "name": "Asha Mehta",
                "title": "CEO",
                "source_url": "https://approvedm.example/press",
                "confidence": "medium",
            },
        )

    assert response.status_code == 200
    lead = response.json()["lead"]
    assert lead["primary_decision_maker_name"] == "Asha Mehta"
    assert lead["decision_maker_title"] == "CEO"
