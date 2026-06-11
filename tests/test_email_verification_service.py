from __future__ import annotations

import asyncio
import sqlite3
from types import SimpleNamespace

from app.core.database import get_lead, init_db
from app.services.email_verification_service import (
    EmailVerificationResult,
    EmailVerificationService,
    plain_email_status,
    record_contact_email_verification,
    apply_email_verification_to_contact,
)
from app.services.export_service import SALES_ACTION_COLUMNS, build_sales_action_rows
from app.services.run_visibility_service import build_export_preview_summary
from tests.backend_test_utils import insert_lead, make_run


def test_valid_email_with_mx_returns_unverifiable_when_smtp_disabled(monkeypatch):
    service = EmailVerificationService(enabled=False)
    monkeypatch.setattr(service, "_resolve_mx", lambda domain: asyncio.sleep(0, result="mx.example.com"))

    result = asyncio.run(service.verify("sales@example.com"))

    assert result.status == "unverifiable"
    assert result.mx_host == "mx.example.com"
    assert "deliverability not confirmed" in result.notes.lower()


def test_invalid_email_returns_invalid_syntax():
    service = EmailVerificationService(enabled=False)

    result = asyncio.run(service.verify("not-an-email"))

    assert result.status == "invalid_syntax"


def test_domain_without_mx_returns_no_mx(monkeypatch):
    service = EmailVerificationService(enabled=False)
    monkeypatch.setattr(service, "_resolve_mx", lambda domain: asyncio.sleep(0, result=None))

    result = asyncio.run(service.verify("sales@nomx.example"))

    assert result.status == "no_mx"


def test_timeout_returns_unverifiable_without_crash(monkeypatch):
    service = EmailVerificationService(enabled=True, timeout_seconds=1)
    monkeypatch.setattr("app.services.email_verification_service.aiosmtplib", object())
    monkeypatch.setattr(service, "_resolve_mx", lambda domain: asyncio.sleep(0, result="mx.example.com"))

    async def slow_check(email, mx_host):
        await asyncio.sleep(2)
        return EmailVerificationResult(email=email, status="deliverable", mx_host=mx_host)

    monkeypatch.setattr(service, "_smtp_check", slow_check)

    result = asyncio.run(service.verify("sales@example.com"))

    assert result.status == "unverifiable"
    assert "deliverability not confirmed" in result.notes.lower()


def test_smtp_refusal_returns_unverifiable_without_crash(monkeypatch):
    service = EmailVerificationService(enabled=True, timeout_seconds=1)
    monkeypatch.setattr("app.services.email_verification_service.aiosmtplib", object())
    monkeypatch.setattr(service, "_resolve_mx", lambda domain: asyncio.sleep(0, result="mx.example.com"))

    async def refused(email, mx_host):
        raise OSError("connection refused")

    monkeypatch.setattr(service, "_smtp_check", refused)

    result = asyncio.run(service.verify("sales@example.com"))

    assert result.status == "unverifiable"
    assert "deliverability not confirmed" in result.notes.lower()


def test_catchall_result_is_risky(monkeypatch):
    service = EmailVerificationService(enabled=True, timeout_seconds=1)
    monkeypatch.setattr("app.services.email_verification_service.aiosmtplib", object())
    monkeypatch.setattr(service, "_resolve_mx", lambda domain: asyncio.sleep(0, result="mx.example.com"))

    async def catchall(email, mx_host):
        return EmailVerificationResult(
            email=email,
            status="risky_catchall",
            mx_host=mx_host,
            smtp_response_code=250,
            checked_at="2026-05-16T00:00:00+00:00",
            notes="Domain appears to accept random addresses too.",
        )

    monkeypatch.setattr(service, "_smtp_check", catchall)

    result = asyncio.run(service.verify("sales@example.com"))

    assert result.status == "risky_catchall"


def test_sales_action_demotes_bad_email_to_next_best_contact():
    rows = build_sales_action_rows(
        [
            {
                "lead": {
                    "id": 1,
                    "business_name": "Aurum Heights",
                    "clean_company_name": "Aurum Heights",
                    "official_website": "https://aurumheights.example",
                    "country": "United Arab Emirates",
                    "city": "Dubai",
                    "business_category": "real estate",
                    "target_type": "developer",
                    "business_entity_type": "Real estate developer",
                    "target_match_status": "Exact fit",
                    "validation_status": "verified",
                    "public_email": "bad@aurumheights.example",
                    "email_verification_status": "undeliverable",
                    "email_confidence_score": 95,
                    "whatsapp_url": "https://wa.me/971555555555",
                    "best_contact_path": "bad@aurumheights.example",
                    "best_contact_path_type": "email",
                    "best_contact_path_quality": "strong",
                    "official_website_confidence_score": 90,
                    "real_estate_relevance_score": 90,
                    "location_match": True,
                    "not_aggregator_only": True,
                }
            }
        ]
    )

    assert rows[0]["Contact Method"] == "WhatsApp"
    assert rows[0]["Contact Details"] == "https://wa.me/971555555555"
    assert rows[0]["Email Status"] == "Not Checked"


def test_sales_action_excludes_confirmed_bad_email_without_fallback():
    rows = build_sales_action_rows(
        [
            {
                "lead": {
                    "id": 1,
                    "business_name": "Bad Email Only",
                    "clean_company_name": "Bad Email Only",
                    "official_website": "https://bademailonly.example",
                    "country": "United Arab Emirates",
                    "city": "Dubai",
                    "business_category": "real estate",
                    "target_type": "developer",
                    "business_entity_type": "Real estate developer",
                    "target_match_status": "Exact fit",
                    "validation_status": "verified",
                    "public_email": "dead@bademailonly.example",
                    "email_verification_status": "undeliverable",
                    "email_confidence_score": 95,
                    "email_contact_intent": "sales_contact",
                    "best_contact_path": "dead@bademailonly.example",
                    "best_contact_path_type": "email",
                    "best_contact_path_quality": "strong",
                    "official_website_confidence_score": 90,
                    "real_estate_relevance_score": 90,
                    "lead_capture_gap": "No visible appointment booking.",
                }
            }
        ]
    )

    assert rows == []


def test_confirmed_bad_email_is_removed_from_contact_object():
    contact = SimpleNamespace(
        public_email="bad@example.com",
        email_confidence_score=95,
        email_contact_intent="sales_contact",
        email_status="found",
    )

    apply_email_verification_to_contact(
        contact,
        EmailVerificationResult(
            email="bad@example.com",
            status="undeliverable",
            checked_at="2026-05-17T00:00:00+00:00",
            notes="Mailbox rejected.",
        ),
    )

    assert contact.public_email is None
    assert contact.email_confidence_score == 0
    assert contact.email_contact_intent == "weak_contact"
    assert contact.email_status == "undeliverable"


def test_confirmed_bad_email_is_cleared_from_existing_lead_on_db_init(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="bad-email-cleanup.example",
        name="Bad Email Cleanup",
        public_email="dead@bad-email-cleanup.example",
        email_verification_status="no_mx",
        email_confidence_score=95,
        email_contact_intent="sales_contact",
    )

    init_db(temp_db)
    lead = get_lead(temp_db, lead_id)

    assert lead["public_email"] == ""
    assert lead["email_confidence_score"] == 0
    assert lead["email_contact_intent"] == "weak_contact"
    assert lead["email_status"] == "no_mx"


def test_existing_malformed_whatsapp_is_cleaned_on_db_init(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="dirty-whatsapp.example",
        name="Dirty WhatsApp",
        whatsapp_url="https://wa.me/971524474422",
        best_contact_path="https://wa.me/971524474422",
        best_contact_path_type="whatsapp",
        contact_path="https://wa.me/971524474422",
        contact_path_type="whatsapp",
    )
    dirty = (
        "https://wa.me/971524474422?text=Hi%20There,%20How%20can%20I%20buy,%20sell,%20"
        "a%20residence%20in%20Dubai?%20Thank%20you!%20 https://dirty-whatsapp.example"
    )
    temp_db.execute(
        """
        UPDATE leads
        SET whatsapp_url = ?, whatsapp_link = ?, best_contact_path = ?, contact_path = ?
        WHERE id = ?
        """,
        (dirty, dirty, dirty, dirty, lead_id),
    )
    temp_db.commit()

    init_db(temp_db)
    lead = get_lead(temp_db, lead_id)

    assert lead["whatsapp_url"] == "https://wa.me/971524474422"
    assert lead["whatsapp_link"] == "https://wa.me/971524474422"
    assert lead["best_contact_path"] == "https://wa.me/971524474422"
    assert lead["contact_path"] == "https://wa.me/971524474422"


def test_sales_action_columns_include_email_status():
    assert "Email Status" in SALES_ACTION_COLUMNS


def test_cached_email_verification_reuses_recent_result(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_db(conn)
    service = EmailVerificationService(enabled=True)
    cached = EmailVerificationResult(
        email="sales@example.com",
        status="deliverable",
        mx_host="mx.example.com",
        smtp_response_code=250,
        checked_at="2026-05-16T00:00:00+00:00",
        notes="Cached deliverable result.",
    )
    service.record_result(conn, 1, cached)

    async def fail_if_called(domain):
        raise AssertionError("MX lookup should not run when cached result exists.")

    monkeypatch.setattr(service, "_resolve_mx", fail_if_called)

    result = asyncio.run(service.verify("sales@example.com", conn=conn, lead_id=1))

    assert result.status == "deliverable"
    assert result.mx_host == "mx.example.com"


def test_export_preview_counts_deliverable_emails():
    record = {
        "lead": {
            "id": 1,
            "email_verification_status": "deliverable",
            "first_seen_run_id": 22,
            "current_run_id": 22,
        }
    }

    preview = build_export_preview_summary([record], [record], 22)

    assert preview["deliverable_email_records"] == 1


def test_record_contact_verifies_email_when_status_is_not_checked(monkeypatch, temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="verify-on-save.example",
        email="sales@verify-on-save.example",
        email_verification_status="not_checked",
    )

    def fake_verify_sync(self, email, *, conn=None, lead_id=None, force=False):
        return EmailVerificationResult(
            email=email,
            status="unverifiable",
            mx_host="mx.verify-on-save.example",
            checked_at="2026-05-16T00:00:00+00:00",
            notes="Domain valid, accepts mail - deliverability not confirmed from this network.",
        )

    monkeypatch.setattr(EmailVerificationService, "verify_sync", fake_verify_sync)
    contact = SimpleNamespace(
        public_email="sales@verify-on-save.example",
        email_verification_status="not_checked",
        email_source_url="https://verify-on-save.example/contact",
        best_contact_source_url="https://verify-on-save.example/contact",
    )

    record_contact_email_verification(temp_db, lead_id, contact)

    lead = get_lead(temp_db, lead_id)
    evidence = temp_db.execute(
        "SELECT value FROM lead_evidence WHERE lead_id = ? AND field_name = 'email_verification'",
        (lead_id,),
    ).fetchall()
    assert lead["email_verification_status"] == "unverifiable"
    assert lead["email_verification_mx_host"] == "mx.verify-on-save.example"
    assert contact.email_verification_status == "unverifiable"
    assert evidence


def test_record_contact_timeout_does_not_stay_not_checked(monkeypatch, temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="timeout-on-save.example",
        email="sales@timeout-on-save.example",
        email_verification_status="not_checked",
    )

    def fake_verify_sync(self, email, *, conn=None, lead_id=None, force=False):
        return EmailVerificationResult(
            email=email,
            status="timeout",
            mx_host="mx.timeout-on-save.example",
            checked_at="2026-05-16T00:00:00+00:00",
            notes="SMTP verification timed out.",
        )

    monkeypatch.setattr(EmailVerificationService, "verify_sync", fake_verify_sync)
    contact = SimpleNamespace(public_email="sales@timeout-on-save.example", email_verification_status="not_checked")

    record_contact_email_verification(temp_db, lead_id, contact)

    assert get_lead(temp_db, lead_id)["email_verification_status"] == "unverifiable"
    assert plain_email_status("timeout") == "Unverifiable"
    assert plain_email_status("error") == "Unverifiable"


def test_not_checked_sales_label_only_for_records_without_email():
    assert plain_email_status("not_checked") == "Unknown - not verified"
    rows = build_sales_action_rows(
        [
            {
                "lead": {
                    "id": 1,
                    "business_name": "Form Only Estates",
                    "clean_company_name": "Form Only Estates",
                    "official_website": "https://formonly.example",
                    "country": "United Arab Emirates",
                    "city": "Dubai",
                    "business_category": "real estate",
                    "target_type": "developer",
                    "business_entity_type": "Real estate developer",
                    "target_match_status": "Exact fit",
                    "validation_status": "verified",
                    "contact_form_url": "https://formonly.example/contact",
                    "best_contact_path": "https://formonly.example/contact",
                    "best_contact_path_type": "contact_form",
                    "best_contact_path_quality": "strong",
                    "official_website_confidence_score": 90,
                    "real_estate_relevance_score": 90,
                    "location_match": True,
                    "not_aggregator_only": True,
                    "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
                }
            }
        ]
    )
    assert rows[0]["Email Status"] == "Not Checked"


def test_sales_action_shows_explicit_email_reason_when_email_exists_but_unconfirmed():
    rows = build_sales_action_rows(
        [
            {
                "lead": {
                    "id": 1,
                    "business_name": "Timeout Email Estates",
                    "clean_company_name": "Timeout Email Estates",
                    "official_website": "https://timeoutemail.example",
                    "country": "United Arab Emirates",
                    "city": "Dubai",
                    "business_category": "real estate",
                    "target_type": "developer",
                    "business_entity_type": "Real estate developer",
                    "target_match_status": "Exact fit",
                    "validation_status": "verified",
                    "public_email": "sales@timeoutemail.example",
                    "email_verification_status": "timeout",
                    "email_confidence_score": 95,
                    "best_contact_path": "sales@timeoutemail.example",
                    "best_contact_path_type": "email",
                    "best_contact_path_quality": "strong",
                    "official_website_confidence_score": 90,
                    "real_estate_relevance_score": 90,
                    "location_match": True,
                    "not_aggregator_only": True,
                    "lead_capture_gap": "No appointment booking is visible on the public inquiry journey.",
                }
            }
        ]
    )

    assert rows[0]["Email Status"] == "Unverifiable"
    assert rows[0]["Lead Usefulness"] == "Ready to contact"
    assert "deliverability not confirmed" in rows[0]["What To Check Before Contacting"].lower()
