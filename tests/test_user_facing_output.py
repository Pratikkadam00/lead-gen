from __future__ import annotations

from app.services.export_service import SALES_ACTION_COLUMNS, build_sales_action_rows, contains_technical_failure_text
from tests.backend_test_utils import SECRET, assert_secret_not_present, insert_lead, make_run


TECHNICAL_FIELD_NAMES = {
    "validation_status",
    "contact_path_quality",
    "email_confidence",
    "phone_confidence",
    "export_quality_status",
    "processing_completion_status",
    "raw score",
    "traceback",
    "captcha",
    "cooldown",
}


def test_default_sales_action_rows_use_plain_english_columns(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="plainoutput.example")
    from app.core.database import get_full_lead_records

    rows = build_sales_action_rows(get_full_lead_records(temp_db, lead_ids=[lead_id]))
    assert list(rows[0].keys()) == SALES_ACTION_COLUMNS
    rendered = " ".join(rows[0].values()).lower()
    assert not any(term in rendered for term in TECHNICAL_FIELD_NAMES)
    assert_secret_not_present(rows)


def test_rejected_records_are_excluded_from_sales_action_rows(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="rejectoutput.example", status="rejected", rejection_type="system_rejected")
    from app.core.database import get_full_lead_records

    assert build_sales_action_rows(get_full_lead_records(temp_db, lead_ids=[lead_id])) == []


def test_suggested_message_sanitizes_internal_failure_text(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(
        temp_db,
        run_id=run_id,
        domain="messageclean.example",
        suggested_first_message=f"captcha traceback {SECRET}",
        first_outreach_message=f"captcha traceback {SECRET}",
    )
    from app.core.database import get_full_lead_records

    row = build_sales_action_rows(get_full_lead_records(temp_db, lead_ids=[lead_id]))[0]
    assert not contains_technical_failure_text(row["Suggested First Message"])
    assert SECRET not in row["Suggested First Message"]


def test_technical_text_detector_ignores_safe_urls_with_underscores():
    assert not contains_technical_failure_text("https://www.instagram.com/ghaderi_realty_dubai/")
    assert not contains_technical_failure_text("https://example.com/team/member_name")
    assert contains_technical_failure_text("validation_status failed")
