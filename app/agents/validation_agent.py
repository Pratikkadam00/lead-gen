from __future__ import annotations

from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.global_research import ContactDiscoveryResult, OfficialWebsiteVerification, ResearchTarget, ValidationResult


class MultiSourceValidationAgent:
    """Cross-checks whether a verified website is useful enough to review."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard

    def validate(
        self,
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        target: ResearchTarget,
        source_url: str = "",
    ) -> ValidationResult:
        sources = []
        if verification.official_website:
            sources.append(verification.official_website)
        for contact_url in [contact.contact_form_url, contact.inquiry_form_url, contact.crm_form_url, contact.best_contact_source_url]:
            if contact_url and contact_url not in sources:
                sources.append(contact_url)
        if contact.company_linkedin_url and contact.company_linkedin_url not in sources:
            sources.append(contact.company_linkedin_url)
        if contact.facebook_url and contact.facebook_url not in sources:
            sources.append(contact.facebook_url)
        if contact.instagram_url and contact.instagram_url not in sources:
            sources.append(contact.instagram_url)
        if source_url and source_url not in sources:
            sources.append(source_url)

        active_signal = any(
            term in " ".join(verification.reasons).lower()
            for term in ["project", "contact", "real-estate", "real estate", "premium"]
        ) or bool(contact.best_contact_path)

        confidence = 0
        confidence += min(35, verification.confidence_score // 2)
        confidence += min(25, verification.real_estate_relevance_score // 3)
        confidence += 15 if contact.best_contact_path and contact.best_contact_path_quality in {"strong", "medium"} else 0
        confidence += 10 if verification.location_match else 0
        confidence += 15 if len(sources) >= 2 else 0
        confidence = max(0, min(100, confidence))

        if verification.rejected:
            status = "rejected"
        elif len(sources) >= 2 and confidence >= 70:
            status = "verified"
        elif contact.best_contact_path and confidence >= 55:
            status = "partially_verified"
        elif confidence >= 40:
            status = "weak"
        else:
            status = "rejected"

        notes = (
            f"Official confidence {verification.confidence_score}/100, relevance "
            f"{verification.real_estate_relevance_score}/100, sources {len(sources)}, "
            f"contact path {'found' if contact.best_contact_path else 'missing'}."
        )
        result = ValidationResult(
            validation_status=status,
            validation_sources_count=len(sources),
            validation_sources=sources,
            validation_notes=notes,
            confidence_score=confidence,
            company_appears_active=active_signal,
        )
        log_activity(
            self.guard.conn,
            "lead_validation",
            f"Validation status: {status}.",
            source="global_lead_hunter",
            metadata={"sources": sources, "confidence_score": confidence, "notes": notes},
        )
        return result
