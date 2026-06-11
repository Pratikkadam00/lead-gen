from __future__ import annotations

from typing import Dict

from app.models.audit import PitchAngleResult
from app.services.lead_validation_service import usable_audit_gap


class PitchAngleService:
    def generate(self, lead: Dict, audit: Dict | None = None, score: Dict | None = None) -> PitchAngleResult:
        audit = audit or {}
        business_name = lead.get("clean_company_name") or lead.get("business_name") or "your team"
        category = (lead.get("category") or "real estate business").lower()
        gap = usable_audit_gap(audit.get("lead_capture_gap")) or "the lead response and booking flow is not clearly visible"
        contact_path = (
            lead.get("best_contact_path")
            or lead.get("contact_path")
            or lead.get("public_email")
            or lead.get("whatsapp_url")
            or lead.get("contact_form_url")
            or lead.get("inquiry_form_url")
            or lead.get("public_phone")
        )
        has_projects = bool(audit.get("has_projects")) or "project" in category
        premium_signal = bool(audit.get("premium_brand_signal")) or any(
            term in f"{lead.get('category', '')} {lead.get('notes', '')}".lower()
            for term in ["luxury", "premium", "developer", "signature"]
        )

        if has_projects:
            positive_signal = "strong project or property pages"
        elif premium_signal:
            positive_signal = "premium positioning"
        else:
            positive_signal = "a public real estate website"

        main_gap = f"{business_name} has {positive_signal}, but {gap}."
        why = (
            "High-intent property inquiries usually need quick response, qualification, and a simple path "
            "to a site visit. Manual follow-up can create delays even when the marketing is strong."
        )
        lost_revenue = (
            "The practical risk is not just missed form submissions; it is losing serious buyers before "
            "a sales conversation or site visit is booked."
        )
        hook = f"{business_name} appears to have {positive_signal}, but the inquiry journey could be faster."
        pitch_angle = self._specific_pitch_angle(gap)
        first_message = (
            f"Hey {business_name} team, I noticed {business_name} has {positive_signal}, but the inquiry "
            f"flow seems to depend on {self._plain_gap(gap)}. I help real estate teams respond to new buyer "
            "inquiries in under 60 seconds and route serious leads directly into appointments. Thought this "
            "could be useful if you are running ads or launching new projects."
        )
        if contact_path:
            first_message += f" I found your public contact path here: {contact_path}."
        return PitchAngleResult(
            main_gap=main_gap,
            why_it_matters=why,
            lost_revenue_angle=lost_revenue,
            outreach_hook=hook,
            suggested_pitch_angle=pitch_angle,
            suggested_first_message=first_message,
        )

    def _plain_gap(self, gap: str) -> str:
        clean = gap.replace("no visible", "limited visible").replace("no strong", "limited")
        return clean.rstrip(".")

    def _specific_pitch_angle(self, gap: str) -> str:
        lowered = str(gap or "").lower()
        if "whatsapp" in lowered and ("qualification" in lowered or "routing" in lowered):
            return "Qualify WhatsApp inquiries and route serious buyers into booked appointments."
        if "appointment" in lowered or "booking" in lowered:
            return "Add a clear appointment-booking path for serious property inquiries and route them into booked appointments."
        if "above-the-fold" in lowered or "above the fold" in lowered:
            return "Make the first-screen inquiry path clearer and route high-intent buyers into booked appointments."
        if "form" in lowered and ("basic" in lowered or "manual" in lowered):
            return "Turn the website form into a faster qualification and booked-appointments flow."
        if "paid traffic" in lowered or "tracking" in lowered or "ads" in lowered:
            return "Protect paid inquiry spend with faster lead capture, qualification, and appointment routing."
        if "phone contact is hard" in lowered:
            return "Make the public inquiry route easier to find and route serious buyers into booked appointments."
        return "Review the public inquiry flow and identify the strongest response, qualification, or booking gap before outreach."
