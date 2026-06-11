from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env", override=True)
except Exception:
    pass

from app.services.decision_maker_extractor import is_valid_decision_maker_name
from app.services.export_service import contains_technical_failure_text


READY_VALUE = "ready to contact"
REVIEW_VALUE = "review before contact"
BAD_EMAIL_LABELS = {"bad", "undeliverable", "invalid syntax", "no mx", "no_mx", "invalid_syntax"}
GOOD_EMAIL_LABELS = {"deliverable", "unverifiable", "mx ok", "mx_ok"}
TECHNICAL_FIELD_TERMS = {
    "validation_status",
    "contact_path_quality",
    "email_confidence",
    "phone_confidence",
    "export_quality_status",
    "processing_completion_status",
    "raw score",
    "traceback",
    "api key",
    "authorization",
    "cooldown",
}
CONCRETE_AUTOMATION_TERMS = {
    "appointment booking",
    "booking widget",
    "above-the-fold",
    "above the fold",
    "instant response",
    "lead capture",
    "contact form",
    "inquiry form",
    "qualification",
    "routing",
    "route",
    "slow",
    "register interest",
    "new launch",
    "pre-launch",
    "coming soon",
    "manual follow-up",
    "manual follow up",
    "chat",
    "crm",
}


@dataclass(frozen=True)
class AcceptanceThresholds:
    min_sales_rows: int = 8
    min_ready_rows: int = 4
    strong_sales_rows: int = 10
    strong_ready_rows: int = 6
    max_brave_requests: int = 25


def load_sales_action_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def latest_sales_action_export(exports_dir: Path | None = None) -> Path | None:
    exports_dir = exports_dir or PROJECT_ROOT / "exports"
    patterns = ["action_records_run_*.csv", "sales_action_export_run_*.csv"]
    files: list[Path] = []
    for pattern in patterns:
        files.extend(exports_dir.glob(pattern))
    return max(files, key=lambda path: path.stat().st_mtime, default=None)


def score_export_file(
    path: Path,
    *,
    expected_country: str = "United Arab Emirates",
    expected_city: str = "Dubai",
    brave_requests_used: int | None = None,
    estimated_cost: float | None = None,
    thresholds: AcceptanceThresholds = AcceptanceThresholds(),
) -> dict[str, Any]:
    rows = load_sales_action_rows(path)
    text = path.read_text(encoding="utf-8-sig", errors="ignore")
    return score_sales_action_rows(
        rows,
        export_text=text,
        export_path=str(path),
        expected_country=expected_country,
        expected_city=expected_city,
        brave_requests_used=brave_requests_used,
        estimated_cost=estimated_cost,
        thresholds=thresholds,
    )


def score_sales_action_rows(
    rows: Iterable[dict[str, str]],
    *,
    export_text: str = "",
    export_path: str = "",
    expected_country: str = "United Arab Emirates",
    expected_city: str = "Dubai",
    brave_requests_used: int | None = None,
    estimated_cost: float | None = None,
    thresholds: AcceptanceThresholds = AcceptanceThresholds(),
) -> dict[str, Any]:
    row_list = list(rows)
    ready_rows = [row for row in row_list if _norm(row.get("Lead Usefulness")) == READY_VALUE]
    review_rows = [row for row in row_list if _norm(row.get("Lead Usefulness")) == REVIEW_VALUE]
    bad_email_rows = [row for row in row_list if _norm(row.get("Email Status")) in BAD_EMAIL_LABELS]
    unknown_email_rows = [
        row
        for row in row_list
        if _norm(row.get("Email Status")) in {"unknown", "unknown - error", "not checked", ""}
    ]
    deliverable_or_mx_rows = [row for row in row_list if _norm(row.get("Email Status")) in GOOD_EMAIL_LABELS]
    wrong_market_rows = [row for row in row_list if _wrong_market(row, expected_country, expected_city)]
    company_domain_mismatch_rows = [row for row in row_list if _company_domain_mismatch(row)]
    unrelated_email_rows = [row for row in row_list if _unrelated_email_domain(row)]
    no_contact_rows = [row for row in row_list if not str(row.get("Contact Details") or "").strip()]
    malformed_contact_rows = [row for row in row_list if _malformed_contact(row)]
    fake_decision_maker_rows = [row for row in row_list if _fake_decision_maker(row)]
    do_not_contact_rows = [
        row
        for row in row_list
        if "do not contact" in _norm(row.get("Lead Usefulness"))
        or "save for later" in _norm(row.get("Lead Usefulness"))
    ]
    ready_without_reason_rows = [row for row in ready_rows if not _ready_row_has_pitch_reason(row)]
    questionable_ready_contact_rows = [
        row
        for row in ready_rows
        if row in unrelated_email_rows
        or row in malformed_contact_rows
        or row in no_contact_rows
        or row in wrong_market_rows
        or row in bad_email_rows
        or row in fake_decision_maker_rows
    ]
    technical_debug_found = _technical_text_found(export_text)
    api_key_text_found = _secret_found(export_text)

    critical_failures = {
        "wrong_market_rows": len(wrong_market_rows),
        "company_domain_mismatch_rows": len(company_domain_mismatch_rows),
        "unrelated_email_domain_rows": len(unrelated_email_rows),
        "bad_email_rows": len(bad_email_rows),
        "rows_with_no_contact_value": len(no_contact_rows),
        "malformed_contact_rows": len(malformed_contact_rows),
        "fake_decision_maker_rows": len(fake_decision_maker_rows),
        "do_not_contact_rows": len(do_not_contact_rows),
        "ready_without_specific_pitch_reason": len(ready_without_reason_rows),
        "questionable_ready_contact_rows": len(questionable_ready_contact_rows),
        "technical_debug_text_found": int(technical_debug_found),
        "api_key_text_found": int(api_key_text_found),
    }
    failure_reasons: list[str] = []
    if len(row_list) < thresholds.min_sales_rows:
        failure_reasons.append(f"Sales Action rows below target: {len(row_list)} < {thresholds.min_sales_rows}.")
    if len(ready_rows) < thresholds.min_ready_rows:
        failure_reasons.append(f"Ready rows below target: {len(ready_rows)} < {thresholds.min_ready_rows}.")
    if brave_requests_used is not None and brave_requests_used > thresholds.max_brave_requests:
        failure_reasons.append(
            f"Brave requests exceeded cap: {brave_requests_used} > {thresholds.max_brave_requests}."
        )
    for key, count in critical_failures.items():
        if count:
            failure_reasons.append(f"{key}: {count}.")

    status = "FAIL"
    if not failure_reasons:
        status = "STRONG PASS" if (
            len(row_list) >= thresholds.strong_sales_rows and len(ready_rows) >= thresholds.strong_ready_rows
        ) else "PASS"

    return {
        "status": status,
        "export_path": export_path,
        "expected_market": _market_label(expected_country, expected_city),
        "brave_requests_used": brave_requests_used,
        "estimated_cost": estimated_cost,
        "sales_action_rows_exported": len(row_list),
        "ready_to_contact_count": len(ready_rows),
        "review_before_contact_count": len(review_rows),
        "bad_email_count": len(bad_email_rows),
        "unknown_email_count": len(unknown_email_rows),
        "deliverable_or_mx_email_count": len(deliverable_or_mx_rows),
        **critical_failures,
        "failure_reasons": failure_reasons,
    }


def run_live_acceptance(
    *,
    country: str = "United Arab Emirates",
    city: str = "Dubai",
    max_requests: int = 25,
    target_leads: int = 10,
    max_runtime_seconds: int = 900,
    thresholds: AcceptanceThresholds = AcceptanceThresholds(),
) -> dict[str, Any]:
    from scripts.provider_smoke_test import ProviderSmokeConfig, run_provider_smoke_test

    config = ProviderSmokeConfig(
        country=country,
        city=city,
        target_usable_records=target_leads,
        max_provider_requests=max_requests,
        max_results_per_request=10,
        max_runtime_seconds=max_runtime_seconds,
    )
    smoke_report = run_provider_smoke_test(config)
    export_path = str(smoke_report.get("action_export_path") or "")
    if not export_path or not Path(export_path).exists():
        provider_errors = [str(error) for error in smoke_report.get("provider_errors") or [] if error]
        failure_reasons = provider_errors or ["Live run did not produce a Sales Action export."]
        if "Live run did not produce a Sales Action export." not in failure_reasons:
            failure_reasons.append("Live run did not produce a Sales Action export.")
        return {
            "status": "FAIL",
            "export_path": export_path,
            "run_id": smoke_report.get("run_id"),
            "expected_market": _market_label(country, city),
            "brave_requests_used": int(smoke_report.get("provider_requests_used") or 0),
            "estimated_cost": float(smoke_report.get("estimated_cost") or 0.0),
            "provider_report": smoke_report,
            "failure_reasons": failure_reasons,
        }
    scored = score_export_file(
        Path(export_path),
        expected_country=country,
        expected_city=city,
        brave_requests_used=int(smoke_report.get("provider_requests_used") or 0),
        estimated_cost=float(smoke_report.get("estimated_cost") or 0.0),
        thresholds=thresholds,
    )
    scored["run_id"] = smoke_report.get("run_id")
    scored["provider_report"] = smoke_report
    return scored


def print_acceptance_report(report: dict[str, Any]) -> None:
    print("\nSTRONG LEAD OUTPUT ACCEPTANCE REPORT")
    keys = [
        "status",
        "export_path",
        "expected_market",
        "brave_requests_used",
        "estimated_cost",
        "sales_action_rows_exported",
        "ready_to_contact_count",
        "review_before_contact_count",
        "bad_email_count",
        "unknown_email_count",
        "deliverable_or_mx_email_count",
        "wrong_market_rows",
        "company_domain_mismatch_rows",
        "unrelated_email_domain_rows",
        "bad_email_rows",
        "rows_with_no_contact_value",
        "malformed_contact_rows",
        "fake_decision_maker_rows",
        "do_not_contact_rows",
        "ready_without_specific_pitch_reason",
        "questionable_ready_contact_rows",
        "technical_debug_text_found",
        "api_key_text_found",
    ]
    for key in keys:
        print(f"{key}: {report.get(key)}")
    reasons = report.get("failure_reasons") or []
    if reasons:
        print("failure_reasons:")
        for reason in reasons:
            print(f"- {reason}")


def _market_label(country: str, city: str) -> str:
    return " / ".join(part for part in [city, country] if str(part or "").strip())


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _host(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    host = urlparse(text).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _email_domain(value: str) -> str:
    text = str(value or "").strip().lower()
    if "@" not in text:
        return ""
    return text.rsplit("@", 1)[-1]


def _same_or_subdomain(candidate: str, parent: str) -> bool:
    return bool(candidate and parent and (candidate == parent or candidate.endswith(f".{parent}")))


def _wrong_market(row: dict[str, str], country: str, city: str) -> bool:
    location = _norm(row.get("Location"))
    if not location:
        return False
    country_norm = _market_norm(country)
    city_norm = _market_norm(city)
    location_norm = _market_norm(location)
    if country_norm and country_norm not in location_norm:
        return True
    if city_norm and city_norm not in location_norm:
        return True
    return False


def _market_norm(value: str) -> str:
    text = _norm(value)
    aliases = {
        "uae": "united arab emirates",
        "u.a.e": "united arab emirates",
        "usa": "united states",
        "us": "united states",
        "uk": "united kingdom",
    }
    text = aliases.get(text, text)
    return re.sub(r"[^a-z0-9]+", "", text)


def _unrelated_email_domain(row: dict[str, str]) -> bool:
    if _norm(row.get("Contact Method")) != "email":
        return False
    email_domain = _email_domain(str(row.get("Contact Details") or ""))
    website_domain = _host(str(row.get("Website") or ""))
    return bool(email_domain and website_domain and not _same_or_subdomain(email_domain, website_domain))


def _company_domain_mismatch(row: dict[str, str]) -> bool:
    company = _brand_norm(str(row.get("Company") or ""))
    website_host = _host(str(row.get("Website") or ""))
    if not company or not website_host:
        return False
    domain_label = website_host.split(".", 1)[0]
    domain = _brand_norm(domain_label.replace("-", " "))
    if not domain:
        return False
    company_compact = re.sub(r"\s+", "", company)
    domain_compact = re.sub(r"\s+", "", domain)
    if company_compact and domain_compact and (company_compact in domain_compact or domain_compact in company_compact):
        return False
    company_tokens = set(company.split())
    domain_tokens = set(domain.split())
    for token in company_tokens:
        if len(token) >= 3 and token in domain_compact:
            return False
    for token in domain_tokens:
        if len(token) >= 3 and token in company_compact:
            return False
    return not bool(company_tokens & domain_tokens)


def _brand_norm(value: str) -> str:
    text = _norm(value)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    generic = {
        "properties",
        "property",
        "real",
        "estate",
        "developer",
        "developers",
        "development",
        "developments",
        "llc",
        "ltd",
        "limited",
        "group",
        "company",
        "dubai",
        "uae",
        "off",
        "plan",
    }
    tokens = [token for token in text.split() if token and token not in generic]
    return " ".join(tokens)


def _malformed_contact(row: dict[str, str]) -> bool:
    method = _norm(row.get("Contact Method"))
    value = str(row.get("Contact Details") or "").strip()
    if not value:
        return True
    if len(re.findall(r"https?://", value, flags=re.I)) > 1:
        return True
    if method == "whatsapp":
        if " " in value:
            return True
        if "wa.me/" not in value.lower() and "api.whatsapp.com" not in value.lower():
            return True
        return len(re.sub(r"\D+", "", value)) < 7
    if method == "phone":
        return len(re.sub(r"\D+", "", value)) < 7
    if method == "email":
        return not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value)
    if "form" in method or "page" in method:
        return " " in value or not _host(value)
    return False


def _fake_decision_maker(row: dict[str, str]) -> bool:
    name = str(row.get("Decision Maker Name") or "").strip()
    return bool(name and not is_valid_decision_maker_name(name))


def _ready_row_has_pitch_reason(row: dict[str, str]) -> bool:
    text = " ".join(
        str(row.get(key) or "")
        for key in [
            "Why This Is A Good Lead",
            "What To Check Before Contacting",
            "Best Next Action",
            "Suggested First Message",
        ]
    ).lower()
    if "no clear automation pain signal" in text:
        return False
    return any(term in text for term in CONCRETE_AUTOMATION_TERMS)


def _technical_text_found(text: str) -> bool:
    lowered = str(text or "").lower()
    if contains_technical_failure_text(lowered):
        return True
    return any(term in lowered for term in TECHNICAL_FIELD_TERMS)


def _secret_found(text: str) -> bool:
    secret = os.getenv("BRAVE_SEARCH_API_KEY", "")
    return bool(secret and secret in str(text or ""))


def main() -> int:
    parser = argparse.ArgumentParser(description="Score whether a Sales Action export meets strong-lead acceptance.")
    parser.add_argument("--export", dest="export_path", help="Sales Action CSV to score. Defaults to latest export.")
    parser.add_argument("--live", action="store_true", help="Run a bounded live Brave-backed smoke before scoring.")
    parser.add_argument("--country", default="United Arab Emirates")
    parser.add_argument("--city", default="Dubai")
    parser.add_argument("--max-requests", type=int, default=25)
    parser.add_argument("--target-leads", type=int, default=10)
    parser.add_argument("--max-runtime-seconds", type=int, default=900)
    parser.add_argument("--min-sales-rows", type=int, default=None)
    parser.add_argument("--min-ready-rows", type=int, default=None)
    parser.add_argument("--strong-sales-rows", type=int, default=None)
    parser.add_argument("--strong-ready-rows", type=int, default=None)
    parser.add_argument("--json", action="store_true", help="Print JSON only.")
    args = parser.parse_args()
    target_rows = max(1, int(args.target_leads or 1))
    target_ready = min(2, target_rows)
    thresholds = AcceptanceThresholds(
        min_sales_rows=args.min_sales_rows if args.min_sales_rows is not None else target_rows,
        min_ready_rows=args.min_ready_rows if args.min_ready_rows is not None else target_ready,
        strong_sales_rows=args.strong_sales_rows if args.strong_sales_rows is not None else target_rows,
        strong_ready_rows=args.strong_ready_rows if args.strong_ready_rows is not None else target_ready,
        max_brave_requests=args.max_requests,
    )

    if args.live:
        report = run_live_acceptance(
            country=args.country,
            city=args.city,
            max_requests=args.max_requests,
            target_leads=args.target_leads,
            max_runtime_seconds=args.max_runtime_seconds,
            thresholds=thresholds,
        )
    else:
        export_path = Path(args.export_path) if args.export_path else latest_sales_action_export()
        if not export_path:
            report = {"status": "FAIL", "failure_reasons": ["No Sales Action export file found."]}
        else:
            report = score_export_file(
                export_path,
                expected_country=args.country,
                expected_city=args.city,
                thresholds=thresholds,
            )

    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print_acceptance_report(report)
    return 0 if report.get("status") in {"PASS", "STRONG PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
