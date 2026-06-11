from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.database import get_lead, get_leads_for_export, update_lead_fields
from app.services.outreach_tracker_service import OutreachTrackerService
from tests.backend_test_utils import insert_lead, make_run


def test_log_contact_sets_status_timestamps_and_increments_count(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="outreachcontact.example")

    lead = OutreachTrackerService(temp_db).log_contact(lead_id, "email", "Initial pitch logged manually.")

    assert lead["contact_status"] == "contacted"
    assert lead["first_contacted_at"]
    assert lead["last_contacted_at"]
    assert lead["contact_channel_used"] == "email"
    assert lead["outreach_count"] == 1
    assert "Initial pitch logged manually." in lead["outreach_notes"]


def test_log_reply_updates_reply_status_and_timestamp(temp_db):
    run_id = make_run(temp_db)
    lead_id = insert_lead(temp_db, run_id=run_id, domain="outreachreply.example")
    service = OutreachTrackerService(temp_db)
    service.log_contact(lead_id, "phone", "Called switchboard.")

    lead = service.log_reply(lead_id, interested=True, notes="Asked for details.")

    assert lead["contact_status"] == "replied_interested"
    assert lead["last_reply_at"]
    assert "Asked for details." in lead["outreach_notes"]


def test_due_follow_ups_returns_only_leads_inside_window(temp_db):
    run_id = make_run(temp_db)
    due = insert_lead(temp_db, run_id=run_id, domain="duedate.example")
    later = insert_lead(temp_db, run_id=run_id, domain="laterdate.example")
    service = OutreachTrackerService(temp_db)
    service.set_next_follow_up(due, (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat())
    service.set_next_follow_up(later, (datetime.now(timezone.utc) + timedelta(days=20)).date().isoformat())

    rows = service.get_due_follow_ups(within_days=7)

    assert [row["lead_id"] for row in rows] == [due]


def test_stale_no_reply_excludes_leads_that_replied(temp_db):
    run_id = make_run(temp_db)
    stale = insert_lead(temp_db, run_id=run_id, domain="stalenoreply.example")
    replied = insert_lead(temp_db, run_id=run_id, domain="repliedalready.example")
    old = (datetime.now(timezone.utc) - timedelta(days=20)).replace(microsecond=0).isoformat()
    update_lead_fields(
        temp_db,
        stale,
        {"contact_status": "contacted", "last_contacted_at": old, "first_contacted_at": old, "outreach_count": 1},
    )
    update_lead_fields(
        temp_db,
        replied,
        {
            "contact_status": "replied_interested",
            "last_contacted_at": old,
            "last_reply_at": old,
            "first_contacted_at": old,
            "outreach_count": 1,
        },
    )

    rows = OutreachTrackerService(temp_db).get_stale_no_reply(days=14)

    assert [row["lead_id"] for row in rows] == [stale]


def test_pipeline_summary_counts_each_status(temp_db):
    run_id = make_run(temp_db)
    one = insert_lead(temp_db, run_id=run_id, domain="summaryone.example")
    two = insert_lead(temp_db, run_id=run_id, domain="summarytwo.example")
    update_lead_fields(temp_db, one, {"contact_status": "contacted"})
    update_lead_fields(temp_db, two, {"contact_status": "replied_not_interested"})

    summary = OutreachTrackerService(temp_db).get_pipeline_summary()

    assert summary["counts"]["contacted"] == 1
    assert summary["counts"]["replied_not_interested"] == 1


def test_hide_contacted_filter_blocks_contacted_export_records(temp_db):
    run_id = make_run(temp_db)
    fresh = insert_lead(temp_db, run_id=run_id, domain="freshpipeline.example")
    contacted = insert_lead(temp_db, run_id=run_id, domain="contactedpipeline.example")
    OutreachTrackerService(temp_db).log_contact(contacted, "email", "Already used in manual outreach.")

    selected = get_leads_for_export(
        temp_db,
        export_scope="current_run_only",
        selected_run_id=run_id,
        only_not_contacted=True,
    )

    assert [record["lead"]["id"] for record in selected] == [fresh]
    assert get_lead(temp_db, contacted)["contact_status"] == "contacted"
