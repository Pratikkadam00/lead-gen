from __future__ import annotations

"""Re-grade every saved lead with the evidence-gated quality rules.

What it does, per lead:
1. Backfills email verification for leads whose email was never checked.
2. Regenerates clean_company_name (fixes domain-mash names like
   "Thenewyorkcitybroker" -> "The New York City Broker").
3. Moves leads that were rejected only because the website blocked the bot
   (HTTP 401/403/429/captcha) back to needs_review for manual checking.
4. Re-runs account intelligence so lead_tier, ICP score, why_good_lead, and
   outreach drafts follow the new rules (Tier 1 requires a completed audit and
   a verified contact path; blocked audits no longer create fake triggers).

Manual decisions are preserved: manually rejected, archived, do-not-export,
and approved leads keep their status; only their quality fields are refreshed.

Run:
    .\\.venv\\Scripts\\python.exe scripts\\recalculate_lead_quality.py
Add --dry-run to preview without writing.
"""

import argparse
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.core.database import get_connection, init_db, update_lead_fields, update_lead_status
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadStatus
from app.services.email_verification_service import record_contact_email_verification
from app.services.lead_validation_service import (
    clean_company_name,
    domain_brand_fallback,
    is_generic_company_name,
)

BLOCKED_FETCH_TOKENS = ["http 401", "http 403", "http 429", "captcha", "blocked"]


def _name_needs_fix(old_name: str, website: str) -> bool:
    """Only repair names that are clearly broken; never touch a good name."""
    if not old_name:
        return True
    if is_generic_company_name(old_name):
        return True
    # Concatenated domain mash like "Thenewyorkcitybroker": one long token that
    # matches the domain brand and that the splitter can now break into words.
    if " " not in old_name and len(old_name) >= 10:
        import re

        old_compact = re.sub(r"[^a-z0-9]+", "", old_name.lower())
        fallback = domain_brand_fallback(website)
        fallback_compact = re.sub(r"[^a-z0-9]+", "", fallback.lower())
        if fallback and " " in fallback and old_compact == fallback_compact:
            return True
    return False


def _fixed_name(lead: dict, website: str) -> str:
    raw = lead.get("raw_company_title") or lead.get("company_name") or lead.get("business_name")
    candidate = clean_company_name(str(raw or ""), str(website or ""))
    if candidate and not is_generic_company_name(candidate):
        return candidate
    fallback = domain_brand_fallback(str(website or ""))
    if fallback and not is_generic_company_name(fallback):
        return fallback
    # Last resort: the bare domain is at least unambiguous ("homes.com").
    from app.core.dedupe import normalize_domain

    domain = normalize_domain(str(website or ""))
    return domain or ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _was_rejected_for_blocked_fetch(lead: dict) -> bool:
    if str(lead.get("status") or "").lower() != LeadStatus.REJECTED.value:
        return False
    if lead.get("rejection_type") in {"manual_rejected", "do_not_export"}:
        return False
    text = " ".join(
        str(lead.get(key) or "")
        for key in ["rejection_reason", "review_notes", "export_quality_notes", "notes"]
    ).lower()
    if "fetch failed" not in text and "website audit was blocked" not in text and "blocked automated access" not in text:
        return False
    return any(token in text for token in BLOCKED_FETCH_TOKENS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing.")
    parser.add_argument("--skip-email-verification", action="store_true", help="Skip the email backfill (faster).")
    args = parser.parse_args()

    conn = get_connection()
    init_db(conn)
    guard = SecurityGuard(conn)
    intelligence = AccountIntelligenceAgent(guard, enable_meta_ad_check=False)

    leads = [dict(row) for row in conn.execute(
        "SELECT * FROM leads WHERE (is_archived IS NULL OR is_archived = 0) AND (is_duplicate_of IS NULL OR is_duplicate_of = '') ORDER BY id"
    ).fetchall()]
    before_tiers = Counter(str(lead.get("lead_tier") or "no tier") for lead in leads)

    emails_checked = 0
    names_fixed = 0
    unrejected = 0
    regraded = 0
    errors = 0

    for lead in leads:
        lead_id = int(lead["id"])
        status = str(lead.get("status") or "").lower()

        # 1. Email verification backfill.
        email = str(lead.get("public_email") or "").strip()
        email_status = str(lead.get("email_verification_status") or "").strip().lower()
        if email and email_status in {"", "not_checked"} and not args.skip_email_verification:
            if args.dry_run:
                emails_checked += 1
            else:
                try:
                    record_contact_email_verification(conn, lead_id, lead)
                    emails_checked += 1
                except Exception as exc:
                    print(f"  lead {lead_id}: email verification failed safely: {exc}")

        # 2. Company name cleanup (only names that are clearly broken).
        website = str(lead.get("official_website") or lead.get("website") or "")
        old_clean = str(lead.get("clean_company_name") or "").strip()
        if _name_needs_fix(old_clean, website):
            new_clean = _fixed_name(lead, website)
            # Never replace a readable multi-word name with a domain mash.
            if " " in old_clean and new_clean and " " not in new_clean and len(new_clean) >= 8:
                new_clean = ""
            if new_clean and new_clean != old_clean:
                names_fixed += 1
                if args.dry_run:
                    print(f"  lead {lead_id}: name '{old_clean}' -> '{new_clean}'")
                else:
                    updates = {"clean_company_name": new_clean}
                    if str(lead.get("business_name") or "").strip() in {old_clean, ""}:
                        updates["business_name"] = new_clean
                    update_lead_fields(conn, lead_id, updates)
                    lead.update(updates)

        # 3. Un-reject leads that only failed because the website blocked the bot.
        if _was_rejected_for_blocked_fetch(lead):
            unrejected += 1
            reason = (
                "Website blocked automated access during research. Established companies often block bots, "
                "so review this website manually instead of treating it as a bad lead."
            )
            if not args.dry_run:
                update_lead_status(conn, lead_id, LeadStatus.NEEDS_REVIEW.value, review_notes=reason)
                update_lead_fields(
                    conn,
                    lead_id,
                    {
                        "needs_manual_review": True,
                        "manual_review_reason": reason,
                        "manual_review_status": "needs_manual_review",
                    },
                )
                lead["status"] = LeadStatus.NEEDS_REVIEW.value

        # 4. Re-run account intelligence (tier, ICP, why_good_lead, messages).
        if args.dry_run:
            continue
        try:
            intelligence.generate_for_lead(lead_id)
            update_lead_fields(conn, lead_id, {"quality_recalculated_at": _utc_now()})
            regraded += 1
        except Exception as exc:
            errors += 1
            print(f"  lead {lead_id}: account intelligence regeneration failed: {exc}")

    if not args.dry_run:
        conn.commit()

    after_rows = conn.execute(
        "SELECT lead_tier, COUNT(*) FROM leads WHERE (is_archived IS NULL OR is_archived = 0) AND (is_duplicate_of IS NULL OR is_duplicate_of = '') GROUP BY lead_tier"
    ).fetchall()

    print()
    print(f"Leads processed: {len(leads)}{' (dry run)' if args.dry_run else ''}")
    print(f"Emails verified/backfilled: {emails_checked}")
    print(f"Company names cleaned: {names_fixed}")
    print(f"Blocked-site rejections moved to manual review: {unrejected}")
    print(f"Leads re-graded: {regraded}, errors: {errors}")
    print()
    print("Tier distribution before:")
    for tier, count in sorted(before_tiers.items(), key=lambda item: -item[1]):
        print(f"  {tier}: {count}")
    if not args.dry_run:
        print("Tier distribution after:")
        for row in sorted(after_rows, key=lambda item: -(item[1] or 0)):
            print(f"  {row[0] or 'no tier'}: {row[1]}")


if __name__ == "__main__":
    main()
