from __future__ import annotations

from typing import Dict, List

from app.models.audit import QualificationResult
from app.services.email_verification_service import BAD_EMAIL_STATUSES
from app.services.lead_validation_service import has_valid_contact_path, is_valid_company_for_export


LUXURY_TERMS = [
    "luxury",
    "premium",
    "developer",
    "signature",
    "estate",
    "villa",
    "penthouse",
    "residences",
    "5cr",
    "5 cr",
    "crore",
]
LOW_BUDGET_TERMS = ["rental", "rent only", "pg", "paying guest", "budget broker", "low budget"]
REAL_ESTATE_TERMS = [
    "real estate",
    "property",
    "properties",
    "developer",
    "brokerage",
    "realtor",
    "estate agent",
    "new construction",
]
HIGH_VALUE_LOCATIONS = [
    "mumbai",
    "worli",
    "bandra",
    "juhu",
    "powai",
    "lower parel",
    "south delhi",
    "gurgaon",
    "gurugram",
    "golf course road",
    "noida",
    "bengaluru",
    "bangalore",
    "whitefield",
    "koramangala",
    "hyderabad",
    "pune",
    "goa",
    "alibaug",
    "dubai",
    "abu dhabi",
    "palm jumeirah",
    "downtown dubai",
    "dubai marina",
    "business bay",
    "emirates hills",
    "jumeirah",
    "riyadh",
    "doha",
    "london",
    "mayfair",
    "knightsbridge",
    "new york",
    "miami",
    "los angeles",
    "beverly hills",
    "singapore",
    "sentosa",
    "sydney",
    "toronto",
    "vancouver",
]


class ScoringService:
    def _truthy(self, value) -> bool:
        return value in {True, 1, "1", "true", "yes"}

    def _falsey(self, value) -> bool:
        return value in {False, 0, "0", "false", "no"}

    def score(self, lead: Dict, audit: Dict | None = None, pitch: Dict | None = None) -> QualificationResult:
        audit = audit or {}
        pitch = pitch or {}
        text = " ".join(
            str(lead.get(key) or "")
            for key in ["business_name", "category", "city", "area", "location", "notes"]
        ).lower()
        audit_text = " ".join(str(audit.get(key) or "") for key in ["summary", "lead_capture_gap"]).lower()
        combined = f"{text} {audit_text}"

        score = 0
        breakdown: Dict[str, int] = {}
        reasons: List[str] = []

        def add(key: str, points: int, reason: str) -> None:
            nonlocal score
            score += points
            breakdown[key] = points
            reasons.append(reason)

        website_confidence = int(lead.get("official_website_confidence_score") or 0)
        relevance = int(lead.get("real_estate_relevance_score") or 0)
        validation_sources_count = len(lead.get("validation_sources") or []) if isinstance(lead.get("validation_sources"), list) else 0
        email_confidence = int(lead.get("email_confidence_score") or 0)
        email_intent = str(lead.get("email_contact_intent") or "").lower()
        email_verification_status = str(lead.get("email_verification_status") or "").lower()
        email_is_bad = email_verification_status in BAD_EMAIL_STATUSES
        phone_confidence = int(lead.get("phone_confidence_score") or 0)
        contact_path = (
            lead.get("best_contact_path")
            or lead.get("contact_path")
            or (lead.get("public_email") if email_confidence >= 70 else None)
            or lead.get("whatsapp_url")
            or lead.get("whatsapp_link")
            or (lead.get("public_phone") if phone_confidence >= 70 else None)
            or lead.get("contact_form_url")
            or lead.get("inquiry_form_url")
            or lead.get("crm_form_url")
        )
        if email_is_bad and str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").lower() == "email":
            contact_path = (
                lead.get("whatsapp_url")
                or lead.get("whatsapp_link")
                or (lead.get("public_phone") if phone_confidence >= 70 else None)
                or lead.get("contact_form_url")
                or lead.get("inquiry_form_url")
                or lead.get("crm_form_url")
            )
        valid_contact_path = has_valid_contact_path({**lead, "contact_path": contact_path})
        contact_path_quality = str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "").lower()
        registry_status = str(lead.get("registry_verification_status") or "").lower()
        registry_confidence = int(lead.get("registry_confidence_score") or 0)

        if website_confidence >= 60 or (lead.get("website") and not lead.get("official_website_confidence_score")):
            add("official_website_verified", 20, "Official website is verified or manually supplied.")
        if relevance >= 70 or any(term in combined for term in REAL_ESTATE_TERMS):
            add("strong_real_estate_relevance", 15, "Real estate relevance is strong.")
        if any(term in combined for term in LUXURY_TERMS) or bool(audit.get("premium_brand_signal")):
            add("high_ticket_signal", 15, "Luxury, premium, or developer positioning is visible.")
        if self._truthy(lead.get("location_match")) or any(location in combined for location in HIGH_VALUE_LOCATIONS):
            add("correct_location_match", 10, "The lead matches the target location or a high-value market.")
        if lead.get("public_email") and email_is_bad:
            reasons.append("Public email was found but email verification says it is not usable.")
        elif lead.get("public_email") and email_confidence >= 70 and email_intent == "media_pr_contact":
            add("public_media_pr_email_found", 4, "Public media/PR email is available, but it is weaker for sales outreach.")
        elif lead.get("public_email") and email_confidence >= 70:
            add("public_business_email_found", 10, "Public sales/general business email is available.")
            if email_verification_status == "deliverable":
                add("deliverable_email_verified", 5, "Email deliverability verification indicates this address is deliverable.")
        elif lead.get("public_email"):
            reasons.append("Public email was found but not trusted enough for contact points.")
        if (
            (lead.get("public_phone") and phone_confidence >= 70)
            or lead.get("whatsapp_url")
            or lead.get("whatsapp_link")
            or lead.get("contact_form_url")
            or lead.get("inquiry_form_url")
            or lead.get("crm_form_url")
        ):
            add("phone_whatsapp_or_form_found", 10, "Phone, WhatsApp, or contact form is available.")
        elif lead.get("public_phone"):
            reasons.append("Public phone was found but not trusted enough for contact points.")
        if audit and (
            not audit.get("has_above_fold_capture")
            or audit.get("forms_too_basic")
            or not audit.get("has_contact_form")
            or audit.get("lead_capture_gap")
        ):
            add("lead_capture_weakness_found", 10, "Lead-capture weakness is visible.")
        if audit.get("has_projects") or any(term in combined for term in ["project", "projects", "new launch", "listing", "listings"]):
            add("active_project_listing_signal", 10, "Active projects or property listings are visible.")
        if validation_sources_count >= 2 or int(lead.get("validation_sources_count") or 0) >= 2:
            add("multiple_validation_sources", 10, "Multiple validation sources are available.")
        if registry_status == "verified" and registry_confidence >= 85:
            add("official_registry_match", 5, "Official registry record matches company name and location.")
        elif registry_status in {"needs_manual_review", "manual_registry_review_needed"}:
            reasons.append("Registry verification needs manual review or official registry data was unavailable.")
        if self._has_named_trigger(lead, "currently_running_meta_ads"):
            add("currently_running_meta_ads", 10, "Public Meta Ad Library check indicates active ads are running.")

        if lead.get("aggregator_only") or self._falsey(lead.get("not_aggregator_only")):
            add("random_or_aggregator_page", -40, "Lead looks like a random/unrelated or aggregator page.")
        if website_confidence and website_confidence < 60:
            add("low_official_website_confidence", -30, "Official website confidence is low.")
        if not valid_contact_path:
            add("no_contact_path", -25, "No public business contact path is available.")
        if contact_path_quality == "weak":
            add("weak_contact_path", -15, "Contact path is weak and needs manual review.")
        if self._falsey(lead.get("location_match")):
            add("wrong_location", -25, "Lead does not match the target location.")
        if self._falsey(lead.get("not_duplicate")):
            add("duplicate", -20, "Lead is a duplicate.")
        if any(term in combined for term in LOW_BUDGET_TERMS):
            add("low_budget_or_rental_only", -25, "Lead appears rental-only or low-budget.")
        if relevance and relevance < 70:
            add("weak_niche_match", -15, "Niche match is weak.")
        if lead.get("validation_status") in {"weak", "rejected"}:
            add("generic_search_without_validation", -10, "Validation is weak.")

        final_score = max(0, min(100, score))
        audit_status = str(audit.get("load_status") or lead.get("audit_status") or "not_started").lower()
        effort_level = int(lead.get("effort_level_reached") or lead.get("research_effort_level_reached") or 0)
        processing_status = str(
            lead.get("processing_completion_status") or lead.get("research_completion_status") or ""
        ).lower()
        caps = []
        if effort_level and effort_level < 3:
            caps.append(("low_effort_level_cap", 60, "Record stopped before required business field review, so score is capped at 60."))
        elif effort_level and effort_level < 4:
            caps.append(("limited_effort_level_cap", 70, "Record did not reach enhanced review, so score is capped at 70."))
        if processing_status in {"partial", "failed", "rejected_early", "skipped_low_quality", "skipped_duplicate"}:
            caps.append(("partial_processing_cap", 75, "Partial or skipped processing requires manual review, so score is capped at 75."))
        if audit_status in {"blocked", "error", "not_started", ""}:
            caps.append(("audit_not_completed_cap", 70, f"Audit status is {audit_status or 'not_started'}, so score is capped at 70."))
        if not valid_contact_path:
            caps.append(("no_contact_path_cap", 60, "No valid contact path exists, so score is capped at 60."))
        if contact_path_quality == "weak":
            caps.append(("weak_contact_path_cap", 60, "Weak contact path cannot be scored above 60."))
        if (
            email_is_bad
            and str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").lower() == "email"
            and not valid_contact_path
        ):
            caps.append(("bad_email_contact_cap", 60, "Email verification rejected the selected email, so contact score is capped until another path is available."))
        if website_confidence < 60:
            caps.append(("low_website_confidence_cap", 50, "Official website confidence is below 60, so score is capped at 50."))
        for key, cap, reason in caps:
            if final_score > cap:
                breakdown[key] = cap
                reasons.append(reason)
            final_score = min(final_score, cap)

        hot_requirements_met = (
            final_score >= 80
            and website_confidence >= 80
            and relevance >= 70
            and is_valid_company_for_export(lead)
            and self._truthy(lead.get("location_match"))
            and valid_contact_path
            and self._truthy(lead.get("not_duplicate"))
            and lead.get("validation_status") in {"verified", "partially_verified"}
            and (audit_status == "completed" or lead.get("status") == "approved")
            and (effort_level == 0 or effort_level >= 4)
            and (not processing_status or processing_status == "complete")
        )
        breakdown["final_score"] = final_score
        if final_score >= 80 and hot_requirements_met:
            category = "Hot lead"
        elif final_score >= 60:
            category = "Warm lead"
        elif final_score >= 40:
            category = "Maybe lead"
        else:
            category = "Reject unless manually approved"

        return QualificationResult(score=final_score, category=category, score_breakdown=breakdown, reasons=reasons)

    def _has_named_trigger(self, lead: Dict, trigger_name: str) -> bool:
        trigger_name = str(trigger_name or "").lower()
        for key in ["strongest_trigger", "notes", "validation_notes", "lead_capture_gap", "pitch_angle"]:
            if trigger_name in str(lead.get(key) or "").lower():
                return True
        flags = lead.get("do_not_contact_flags") or []
        if isinstance(flags, str):
            if trigger_name in flags.lower():
                return True
        elif any(trigger_name in str(item).lower() for item in flags):
            return True
        return False
