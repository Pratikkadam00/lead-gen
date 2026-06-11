from __future__ import annotations

from app.ui.view_models import records_to_advanced_dataframe, records_to_dataframe


def test_records_to_dataframe_flattens_lead_audit_score_and_pitch():
    dataframe = records_to_dataframe(
        [
            {
                "lead": {
                    "id": 7,
                    "business_name": "Aurum Heights Developers",
                    "category": "Luxury developer",
                    "city": "Mumbai",
                    "area": "Worli",
                    "website": "https://example.com",
                    "decision_maker_name": "Jane Founder",
                    "decision_maker_title": "Founder",
                    "decision_maker_public_email": "jane@example.com",
                    "decision_maker_public_phone": "+971 4 123 4567",
                    "decision_maker_status": "found",
                    "status": "researched",
                    "audit_status": "completed",
                },
                "audit": {"lead_capture_gap": "no visible appointment booking"},
                "score": {"score": 88, "category": "Hot lead"},
                "pitch": {"suggested_pitch_angle": "Improve lead response speed."},
            }
        ]
    )

    assert list(dataframe["Company"]) == ["Aurum Heights Developers"]
    assert dataframe.loc[0, "Location"] == "Mumbai"
    assert dataframe.loc[0, "Business Type"] == "Luxury developer"
    assert dataframe.loc[0, "Lead Usefulness"] in {"Save for later", "Do not contact"}

    advanced = records_to_advanced_dataframe(
        [
            {
                "lead": {
                    "id": 7,
                    "business_name": "Aurum Heights Developers",
                    "category": "Luxury developer",
                    "city": "Mumbai",
                    "area": "Worli",
                    "website": "https://example.com",
                    "decision_maker_name": "Jane Founder",
                    "decision_maker_title": "Founder",
                    "decision_maker_public_email": "jane@example.com",
                    "decision_maker_public_phone": "+971 4 123 4567",
                    "decision_maker_status": "found",
                    "status": "researched",
                    "audit_status": "completed",
                },
                "audit": {"lead_capture_gap": "no visible appointment booking"},
                "score": {"score": 88, "category": "Hot lead"},
                "pitch": {"suggested_pitch_angle": "Improve lead response speed."},
            }
        ]
    )
    assert list(advanced["business_name"]) == ["Aurum Heights Developers"]
    assert advanced.loc[0, "score"] == 88
    assert advanced.loc[0, "gap"] == "no visible appointment booking"
    assert advanced.loc[0, "decision_maker"] == "Jane Founder"
    assert advanced.loc[0, "decision_status"] == "found"
