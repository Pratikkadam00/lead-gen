from __future__ import annotations

import csv

from scripts.strong_lead_acceptance import AcceptanceThresholds, score_export_file, score_sales_action_rows


def _ready_row(company: str = "Strong Developer") -> dict[str, str]:
    return {
        "Company": company,
        "Website": f"https://{company.lower().replace(' ', '')}.ae",
        "Location": "Dubai, United Arab Emirates",
        "Business Type": "real estate",
        "Business Entity Type": "Real estate developer",
        "Target Match": "Exact fit",
        "Contact Method": "Website contact form",
        "Contact Details": f"https://{company.lower().replace(' ', '')}.ae/contact",
        "Email Status": "Not Checked",
        "Decision Maker Name": "",
        "Why This Is A Good Lead": "Developer with visible launch inquiry paths.",
        "What To Check Before Contacting": "No visible appointment booking on the inquiry form.",
        "Best Next Action": "Submit a short inquiry through the website form.",
        "Suggested First Message": "I noticed your project inquiry form has no visible appointment booking.",
        "Lead Usefulness": "Ready to contact",
        "Last Checked": "2026-05-17",
    }


def test_strong_lead_acceptance_passes_good_rows():
    rows = [_ready_row(f"Strong Developer {idx}") for idx in range(8)]

    report = score_sales_action_rows(
        rows,
        brave_requests_used=20,
        estimated_cost=0.1,
        thresholds=AcceptanceThresholds(min_sales_rows=8, min_ready_rows=4, strong_sales_rows=10, strong_ready_rows=6),
    )

    assert report["status"] == "PASS"
    assert report["sales_action_rows_exported"] == 8
    assert report["ready_to_contact_count"] == 8
    assert report["failure_reasons"] == []


def test_strong_lead_acceptance_flags_quality_failures():
    rows = [
        {
            **_ready_row("Bad Market"),
            "Location": "Adelaide, Australia",
            "Contact Method": "Email",
            "Contact Details": "sales@oaic.gov.au",
            "Website": "https://badmarket.ae",
            "Email Status": "Bad",
            "Decision Maker Name": "Business Card Howard",
            "What To Check Before Contacting": "Nothing major.",
            "Suggested First Message": "Generic message.",
        }
    ]

    report = score_sales_action_rows(rows, brave_requests_used=26)

    assert report["status"] == "FAIL"
    assert report["wrong_market_rows"] == 1
    assert report["unrelated_email_domain_rows"] == 1
    assert report["bad_email_count"] == 1
    assert report["fake_decision_maker_rows"] == 1
    assert report["ready_without_specific_pitch_reason"] == 1
    assert any("Brave requests exceeded" in reason for reason in report["failure_reasons"])


def test_strong_lead_acceptance_flags_company_domain_mismatch():
    row = {
        **_ready_row("Emaar Properties"),
        "Website": "https://www.offplan-dubai.com",
        "Contact Method": "Website contact form",
        "Contact Details": "https://www.offplan-dubai.com/contact-us/",
    }

    report = score_sales_action_rows([row], brave_requests_used=10)

    assert report["status"] == "FAIL"
    assert report["company_domain_mismatch_rows"] == 1


def test_strong_lead_acceptance_scores_export_file_without_secret_leak(tmp_path, monkeypatch):
    export_path = tmp_path / "sales_action_export_run_1.csv"
    rows = [_ready_row(f"File Developer {idx}") for idx in range(8)]
    with export_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "BSA_SECRET_TEST_VALUE")

    report = score_export_file(export_path)

    assert report["status"] == "PASS"
    assert report["api_key_text_found"] == 0
