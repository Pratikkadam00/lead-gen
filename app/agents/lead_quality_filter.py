from __future__ import annotations

from app.models.global_research import ContactDiscoveryResult, OfficialWebsiteVerification, QualityDecision, ResearchTarget, ValidationResult
from app.models.lead import LeadStatus


class LeadQualityFilter:
    """Quality-first gate used before a lead reaches human review."""

    def decide(
        self,
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        validation: ValidationResult,
        target: ResearchTarget,
        is_duplicate: bool = False,
    ) -> QualityDecision:
        reasons = []
        manual_review_reasons = []
        if verification.real_estate_relevance_score < 70:
            reasons.append("real_estate_relevance_score below 70")
        if verification.confidence_score < 60:
            reasons.append("official_website_confidence_score below 60")
        if verification.company_name_confidence_score < 60 or verification.company_name_needs_manual_review:
            manual_review_reasons.append("company_name_confidence is low; manual review required")
        if not verification.location_match:
            reasons.append("location_match is false")
        if not verification.has_valid_website or not verification.official_website:
            reasons.append("has_valid_website is false")
        if not contact.best_contact_path:
            manual_review_reasons.append("has_contact_path is false; save for later or manual contact research required")
        elif contact.best_contact_path_quality == "weak":
            manual_review_reasons.append("best_contact_path_quality is weak; manual review required")
        if is_duplicate:
            reasons.append("duplicate lead")
        if verification.aggregator_only:
            reasons.append("aggregator-only/listicle/article page")
        if validation.validation_status in {"weak", "rejected"}:
            reasons.append(f"validation_status is {validation.validation_status}")
        if target.strict_target_match and verification.target_match_status != "Exact fit":
            reasons.append("strict target match requires Exact fit")
        elif verification.target_match_status == "Not a fit":
            reasons.append("target_match_status is Not a fit")
        elif verification.target_match_status == "Needs review":
            manual_review_reasons.append("target_match_status needs manual review")
        if target.high_ticket_mode:
            high_ticket_text = " ".join(verification.reasons).lower()
            if "premium" not in high_ticket_text and "project" not in high_ticket_text and "developer" not in high_ticket_text:
                reasons.append("high-ticket mode found weak premium/developer signal")

        auto_reject = (
            verification.confidence_score < 40
            or verification.real_estate_relevance_score < 50
            or not verification.official_website
            or verification.aggregator_only
            or is_duplicate
        )
        passed = not reasons and not auto_reject
        return QualityDecision(
            passed=passed,
            lead_status=LeadStatus.NEEDS_REVIEW.value if passed else LeadStatus.REJECTED.value,
            reasons=reasons + manual_review_reasons or ["Passed strict lead quality filter."],
        )
