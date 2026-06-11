from __future__ import annotations

import re
from typing import Dict, List, Tuple

from app.core.dedupe import normalize_text
from app.models.account_intelligence import (
    AccountBriefResult,
    AccountIntelligenceResult,
    EvidenceRecord,
    ICPFitResult,
    OfferMatchResult,
    SalesStrategyResult,
    TriggerRecord,
)
from app.services.lead_validation_service import (
    has_valid_contact_path,
    is_valid_company_for_export,
    usable_audit_gap,
)


COMPANY_TYPE_TERMS = {
    "developer": ["developer", "developments", "developer"],
    "luxury brokerage": ["brokerage", "realty", "agency", "estate agency"],
    "premium property consultant": ["consultant", "advisory", "property consultant"],
    "project marketing firm": ["project marketing", "sales partner", "channel partner"],
}
HIGH_TICKET_TERMS = [
    "luxury",
    "premium",
    "off plan",
    "off-plan",
    "new project",
    "new launch",
    "villa",
    "penthouse",
    "residences",
    "branded",
    "ultra luxury",
]
ACTIVE_TERMS = ["project", "projects", "launch", "new launch", "listings", "residences", "campaign"]
LAUNCH_SIGNAL_TERMS = [
    "new launch",
    "launching",
    "launching soon",
    "new project",
    "off plan",
    "off-plan",
    "register interest",
    "register your interest",
    "expression of interest",
    "eoi",
    "payment plan",
    "post handover",
    "coming soon",
]
CRM_TOOL_TERMS = {
    "hubspot": ["hubspot", "hsforms", "hubspot forms", "hubspot meetings"],
    "salesforce": ["salesforce", "pardot", "force.com"],
    "zoho": ["zoho", "zohocrm"],
    "typeform": ["typeform"],
    "jotform": ["jotform"],
    "calendly": ["calendly", "book appointment", "schedule appointment"],
    "live_chat": ["intercom", "drift", "tawk.to", "livechat", "zendesk chat", "freshchat"],
}
PREMIUM_LOCATIONS = [
    "dubai",
    "abu dhabi",
    "palm jumeirah",
    "downtown dubai",
    "dubai marina",
    "mumbai",
    "gurugram",
    "london",
    "miami",
    "new york",
    "singapore",
]


class AccountIntelligenceService:
    def generate(
        self,
        lead: Dict,
        audit: Dict | None = None,
        pitch: Dict | None = None,
        html: str = "",
        extra_triggers: List[TriggerRecord] | None = None,
    ) -> AccountIntelligenceResult:
        audit = audit or {}
        pitch = pitch or {}
        evidence = self.build_evidence(lead, audit, pitch)
        triggers = self.detect_triggers(lead, audit, html)
        if extra_triggers:
            triggers = self._dedupe_triggers([*triggers, *extra_triggers])
        icp = self.score_icp(lead, audit, triggers)
        offer = self.match_offer(lead, audit, triggers, pitch)
        brief = self.generate_brief(lead, audit, pitch, triggers, offer)
        reachability_score, reachability_summary = self.reachability_pre_score(lead, audit)
        observed_tooling = self.detect_tooling(lead, audit, html)
        objection_context = self.objection_context(observed_tooling, lead, audit)
        strategy = self.generate_sales_strategy(lead, audit, pitch, triggers, offer, brief, observed_tooling, objection_context)
        data_confidence, contact_confidence, opportunity_confidence = self.confidence_scores(lead, evidence, triggers)
        flags = self.do_not_contact_flags(lead, icp, triggers, data_confidence, contact_confidence)
        tier = self.tier_lead(lead, icp, triggers, flags, audit=audit)
        brief.why_good_lead = self.build_why_good_lead(lead, audit, triggers, icp, tier)
        return AccountIntelligenceResult(
            evidence=evidence,
            triggers=triggers,
            icp=icp,
            offer=offer,
            brief=brief,
            strategy=strategy,
            lead_tier=tier,
            data_confidence_score=data_confidence,
            contact_confidence_score=contact_confidence,
            sales_opportunity_confidence_score=opportunity_confidence,
            reachability_pre_score=reachability_score,
            reachability_summary=reachability_summary,
            observed_tooling=observed_tooling,
            objection_context=objection_context,
            do_not_contact_flags=flags,
        )

    def build_evidence(self, lead: Dict, audit: Dict, pitch: Dict) -> List[EvidenceRecord]:
        website = str(lead.get("official_website") or lead.get("website") or "")
        records = []

        def add(field: str, value, source: str, snippet: str, confidence: int) -> None:
            if value not in (None, "", [], {}):
                records.append(
                    EvidenceRecord(
                        field_name=field,
                        value=str(value),
                        source_url=source or website or str(lead.get("source_url") or ""),
                        evidence_snippet=str(snippet or value)[:350],
                        confidence_score=max(0, min(100, int(confidence))),
                    )
                )

        add("company_name", lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name"), website, "Official website metadata/name signal.", int(lead.get("company_name_confidence_score") or 60))
        add("official_website", website, website, "Verified official website URL.", int(lead.get("official_website_confidence_score") or 0))
        add("location", " / ".join(str(lead.get(k) or "") for k in ["country", "city", "area"]).strip(" /"), website, "Location from target/search/website validation.", 85 if lead.get("location_match") in {True, 1, "1", "true"} else 45)
        add("business_category", lead.get("business_category") or lead.get("category"), website, "Category from target and website relevance.", int(lead.get("real_estate_relevance_score") or 50))
        add("email", lead.get("public_email"), lead.get("email_source_url") or website, "Public business email found on allowed public source.", int(lead.get("email_confidence_score") or 0))
        add("phone", lead.get("public_phone"), lead.get("phone_source_url") or website, "Public business phone found on allowed public source.", int(lead.get("phone_confidence_score") or 0))
        add("WhatsApp", lead.get("whatsapp_url") or lead.get("whatsapp_link"), lead.get("whatsapp_source_url") or website, "Public WhatsApp link shown by the business.", 85)
        add("contact_form", lead.get("contact_form_url") or lead.get("contact_page_url"), lead.get("best_contact_source_url") or website, "Official contact/inquiry form path.", 85 if self.contact_quality(lead) == "strong" else 60)
        add("decision_maker_name", lead.get("decision_maker_name"), lead.get("decision_maker_source_url") or website, "Decision-maker name from official public page.", int(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or 0))
        add("decision_maker_title", lead.get("decision_maker_title"), lead.get("decision_maker_source_url") or website, "Decision-maker title from official public page.", int(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or 0))
        add("project_activity_signal", "active projects/listings", website, audit.get("summary") or lead.get("notes") or "Project/listing signal in website content.", 80 if audit.get("has_projects") else 60)
        add("lead_capture_weakness", lead.get("lead_capture_gap") or audit.get("lead_capture_gap"), website, lead.get("website_audit_summary") or audit.get("summary") or "Lead-capture weakness from website audit.", 85 if lead.get("lead_capture_gap") or audit.get("lead_capture_gap") else 45)
        add("pitch_angle", lead.get("pitch_angle") or pitch.get("suggested_pitch_angle"), website, "Pitch generated from observed website/contact gaps.", 80 if lead.get("pitch_angle") or pitch.get("suggested_pitch_angle") else 0)
        return records

    def detect_triggers(self, lead: Dict, audit: Dict | None = None, html: str = "") -> List[TriggerRecord]:
        audit = audit or {}
        text = self._combined_text(lead, audit, html)
        website = str(lead.get("official_website") or lead.get("website") or "")
        triggers: List[TriggerRecord] = []

        def add(trigger_type: str, summary: str, term: str, confidence: int, source: str = "") -> None:
            snippet = self._snippet(text, term) or summary
            triggers.append(
                TriggerRecord(
                    trigger_type=trigger_type,
                    trigger_summary=summary,
                    source_url=source or website,
                    evidence_snippet=snippet,
                    confidence_score=max(0, min(100, confidence)),
                )
            )

        if any(term in text for term in LAUNCH_SIGNAL_TERMS):
            add("new_project_launch", "Public content suggests a new/off-plan project launch or launch campaign.", "launch", 82)
        if any(term in text for term in ["register interest", "register your interest", "register-interest"]):
            add("register_interest_path", "A register-interest path suggests active project inquiry capture.", "register interest", 86)
        if any(term in text for term in ["expression of interest", "eoi"]):
            add("expression_of_interest", "EOI wording suggests high-intent launch or project demand capture.", "eoi", 78)
        if any(term in text for term in ["payment plan", "post handover", "installment plan", "instalment plan"]):
            add("payment_plan_offer", "Payment-plan messaging suggests active buyer acquisition for projects.", "payment plan", 74)
        if any(term in text for term in ["coming soon", "launching soon", "pre launch", "pre-launch"]):
            add("coming_soon_launch", "Coming-soon or pre-launch messaging suggests a timely outreach reason.", "coming soon", 76)
        if audit.get("has_projects") or any(term in text for term in ["project", "projects", "residences", "developments"]):
            add("active_project_pages", "Website shows active project or development pages.", "project", 82)
        if any(term in text for term in ["luxury", "penthouse", "villa", "branded residence", "premium"]):
            add("many_luxury_listings", "Public content shows luxury or premium property positioning.", "luxury", 75)
        if audit.get("advertising_loss_risk"):
            add("visible_campaign_tracking", "Website has advertising/tracking signals and weak capture indicators.", "pixel", 70)
        if any(term in text for term in ["career", "careers", "sales executive", "sales manager", "marketing manager"]):
            add("hiring_sales_marketing", "Public website text suggests sales or marketing hiring activity.", "sales manager", 55)
        audit_done = self.audit_completed(lead, audit)
        gap = normalize_text(usable_audit_gap(lead.get("lead_capture_gap")) or usable_audit_gap(audit.get("lead_capture_gap")))
        # Weakness triggers describe what the audit saw on the website. A blocked or
        # missing audit saw nothing, so these must not fire from placeholder text.
        if audit_done:
            if gap or audit.get("forms_too_basic") or audit.get("has_contact_form") and not audit.get("has_booking"):
                add("weak_lead_capture_journey", "Lead capture appears manual or under-automated.", "contact", 85 if gap else 65)
            if not audit.get("has_booking") and (audit or gap):
                add("no_appointment_booking", "No visible appointment booking flow was found in the audit.", "booking", 72)
            if audit.get("forms_too_basic"):
                add("basic_contact_form_only", "The contact form appears basic and likely needs manual follow-up.", "form", 78)
        tooling = self.detect_tooling(lead, audit, html)
        if any(tool in tooling for tool in ["hubspot", "salesforce", "zoho", "typeform", "jotform"]):
            add("crm_form_tooling", "Public form/CRM tooling is visible in the inquiry journey.", "form", 72)
        if "live_chat" in tooling:
            add("chat_tooling_visible", "Live chat tooling is visible, so routing and qualification should be reviewed.", "chat", 66)
        if audit_done:
            if (lead.get("whatsapp_url") or lead.get("whatsapp_link") or audit.get("has_whatsapp")) and not audit.get("has_automation_indicators"):
                add("whatsapp_without_structured_qualification", "WhatsApp exists, but no structured qualification/routing flow is visible.", "whatsapp", 72)
            contact_points = sum(bool(lead.get(key)) for key in ["public_email", "public_phone", "whatsapp_url", "contact_form_url", "contact_page_url"])
            if contact_points >= 2 and not audit.get("has_automation_indicators"):
                add("multiple_inquiry_points_no_visible_automation", "Multiple inquiry paths exist, but visible automation indicators are weak.", "contact", 70)
        return self._dedupe_triggers(triggers)

    def audit_completed(self, lead: Dict, audit: Dict | None) -> bool:
        """True only when a website audit actually loaded and reviewed the site.

        Audits passed without a load_status (legacy rows, direct service calls)
        are trusted when they carry signals; blocked/error audits are not.
        """
        audit = audit or {}
        status = str(audit.get("load_status") or "").strip().lower()
        if status:
            return status == "completed"
        if audit:
            return True
        return str(lead.get("audit_status") or "").strip().lower() == "completed"

    def score_icp(self, lead: Dict, audit: Dict, triggers: List[TriggerRecord]) -> ICPFitResult:
        score = 0
        breakdown: Dict[str, int] = {}
        reasons: List[str] = []
        text = self._combined_text(lead, audit, "")

        def add(key: str, points: int, reason: str) -> None:
            nonlocal score
            score += points
            breakdown[key] = points
            reasons.append(reason)

        if any(term in text for terms in COMPANY_TYPE_TERMS.values() for term in terms):
            add("company_type", 20, "Company type matches developer/brokerage/consultant/project-marketing ICP.")
        if any(term in text for term in HIGH_TICKET_TERMS):
            add("high_ticket_positioning", 15, "Luxury/premium/off-plan/high-value positioning is visible.")
        if any(t.trigger_type in {"new_project_launch", "register_interest_path", "expression_of_interest", "payment_plan_offer", "coming_soon_launch", "active_project_pages", "many_luxury_listings", "visible_campaign_tracking"} and t.confidence_score >= 60 for t in triggers):
            add("active_business_signals", 15, "Active project/listing/campaign signals are present.")
        if any(t.trigger_type == "currently_running_meta_ads" and t.confidence_score >= 60 for t in triggers):
            add("currently_running_meta_ads", 10, "Public Meta Ad Library check indicates the company is currently running ads.")
        if any(t.trigger_type in {"weak_lead_capture_journey", "no_appointment_booking", "basic_contact_form_only", "crm_form_tooling", "chat_tooling_visible", "whatsapp_without_structured_qualification", "multiple_inquiry_points_no_visible_automation"} and t.confidence_score >= 60 for t in triggers):
            add("lead_capture_weakness", 15, "Lead-capture weakness matches the offer.")
        if lead.get("location_match") in {True, 1, "1", "true"} or any(location in text for location in PREMIUM_LOCATIONS):
            add("location_quality", 10, "Target or premium location match is visible.")
        quality = self.contact_quality(lead)
        if quality == "strong":
            add("contact_path_availability", 10, "Strong public contact path exists.")
        elif quality == "medium":
            add("contact_path_availability", 7, "Medium-quality public contact path exists.")
        website_confidence = int(lead.get("official_website_confidence_score") or 0)
        if website_confidence >= 80:
            add("website_quality", 10, "Official website confidence is strong.")
        elif website_confidence >= 60:
            add("website_quality", 6, "Official website confidence is acceptable.")
        if lead.get("pitch_angle") or lead.get("lead_capture_gap"):
            add("offer_relevance", 5, "Observed gap maps to the speed-to-lead/automation offer.")

        final_score = max(0, min(100, score))
        if not self.audit_completed(lead, audit) and final_score > 75:
            final_score = 75
            breakdown["audit_not_completed_cap"] = 75
            reasons.append("Website audit did not complete, so the ICP score is capped at 75 until the site is reviewed.")
        grade = "A+" if final_score >= 90 else "A" if final_score >= 80 else "B" if final_score >= 65 else "C" if final_score >= 50 else "Reject"
        breakdown["final_score"] = final_score
        return ICPFitResult(icp_fit_score=final_score, icp_fit_grade=grade, score_breakdown=breakdown, reasons=reasons)

    def match_offer(self, lead: Dict, audit: Dict, triggers: List[TriggerRecord], pitch: Dict) -> OfferMatchResult:
        trigger_types = {trigger.trigger_type for trigger in triggers if trigger.confidence_score >= 60}
        if "no_appointment_booking" in trigger_types:
            offer = "appointment booking automation"
            why = "No visible booking flow was detected, so qualified inquiries may still require manual scheduling."
            impact = "Reduce manual scheduling and route serious buyers into booked calls or site visits."
        elif "whatsapp_without_structured_qualification" in trigger_types:
            offer = "WhatsApp follow-up automation"
            why = "WhatsApp is visible, but structured qualification/routing is not."
            impact = "Turn WhatsApp inquiries into organized follow-up, qualification, and appointment routing."
        elif "visible_campaign_tracking" in trigger_types:
            offer = "ad lead follow-up system"
            why = "Campaign/tracking signals and weak capture suggest ad inquiries may need faster follow-up."
            impact = "Respond to paid inquiries faster and reduce missed campaign ROI."
        elif "crm_form_tooling" in trigger_types:
            offer = "CRM lead routing"
            why = "Public form/CRM tooling is visible, so the opportunity is likely routing, qualification, or handoff improvement."
            impact = "Improve how form inquiries are qualified and routed into the existing CRM/sales process."
        elif "basic_contact_form_only" in trigger_types:
            offer = "buyer qualification automation"
            why = "The inquiry flow appears to rely on basic form capture."
            impact = "Qualify project inquiries before handoff so sales teams focus on serious buyers."
        elif any(trigger in trigger_types for trigger in {"register_interest_path", "expression_of_interest", "payment_plan_offer", "coming_soon_launch"}):
            offer = "luxury project inquiry handling"
            why = "Launch, register-interest, EOI, or payment-plan signals suggest timely project inquiry demand."
            impact = "Respond to launch inquiries faster, qualify serious buyers, and route them into booked conversations."
        elif self.contact_quality(lead) in {"strong", "medium"}:
            offer = "60-second lead response system"
            why = "A public contact path exists, but visible instant-response indicators are limited."
            impact = "Improve speed-to-lead and reduce inquiry drop-off."
        else:
            offer = "missed lead recovery"
            why = "Contact path or lead-capture evidence is incomplete and needs manual review."
            impact = "Identify where inquiries may be missed before proposing a full automation flow."
        confidence = 85 if trigger_types else 55
        return OfferMatchResult(best_offer_match=offer, why_this_offer=why, expected_business_impact=impact, confidence_score=confidence)

    def _category_phrase(self, lead: Dict) -> str:
        category = str(lead.get("business_category") or lead.get("category") or "real estate business").strip()
        if not any(word in category.lower() for word in ["business", "company", "agency", "developer", "broker", "consultant", "team", "firm", "agent"]):
            category += " business"
        return category

    def generate_brief(self, lead: Dict, audit: Dict, pitch: Dict, triggers: List[TriggerRecord], offer: OfferMatchResult) -> AccountBriefResult:
        name = self.company_name(lead)
        category = self._category_phrase(lead)
        city = lead.get("city") or lead.get("country") or "the selected market"
        strongest = self.strongest_trigger(triggers)
        contact = lead.get("best_contact_path") or lead.get("contact_path") or "No compliant public contact path found"
        gap = (
            usable_audit_gap(lead.get("lead_capture_gap"))
            or usable_audit_gap(audit.get("lead_capture_gap"))
            or "Lead-capture setup needs manual review."
        )
        pitch_angle = lead.get("pitch_angle") or pitch.get("suggested_pitch_angle") or offer.best_offer_match
        summary = f"{name} appears to be a {category} operating in {city}."
        what_they_sell = "Premium real estate projects, listings, or buyer inquiry paths based on website/category signals."
        target_market = f"High-intent property buyers and investors in {city}."
        why_high_ticket = "Luxury, premium, project, or developer positioning is visible." if any(term in self._combined_text(lead, audit, "") for term in HIGH_TICKET_TERMS) else "High-ticket fit is moderate and should be reviewed."
        current_capture = gap
        likely_problem = "New inquiries may depend too much on manual response, qualification, or appointment routing."
        confidence_level = "high" if int(lead.get("official_website_confidence_score") or 0) >= 80 and triggers else "medium" if triggers else "low"
        next_action = "Review and contact through the best public business contact path." if contact != "No compliant public contact path found" else "Do not contact until a valid public contact path is confirmed."
        brief = (
            f"{name} is a {category} in {city}. {what_they_sell} "
            f"The strongest observed trigger is: {strongest.rstrip('.')}. "
            f"Current lead-capture setup: {current_capture.rstrip('.')}. "
            f"Recommended angle: {pitch_angle.rstrip('.')}."
        )
        return AccountBriefResult(
            account_brief=brief,
            company_summary=summary,
            what_they_sell=what_they_sell,
            target_market=target_market,
            why_high_ticket=why_high_ticket,
            current_lead_capture_setup=current_capture,
            likely_business_problem=likely_problem,
            strongest_trigger=strongest,
            best_contact_path=contact,
            recommended_pitch_angle=pitch_angle,
            confidence_level=confidence_level,
            next_action=next_action,
        )

    def generate_sales_strategy(
        self,
        lead: Dict,
        audit: Dict,
        pitch: Dict,
        triggers: List[TriggerRecord],
        offer: OfferMatchResult,
        brief: AccountBriefResult,
        observed_tooling: List[str] | None = None,
        objection_context: str = "",
    ) -> SalesStrategyResult:
        name = self.company_name(lead)
        trigger = brief.strongest_trigger
        if trigger and trigger != "No clear trigger found.":
            observation = f"{trigger.rstrip('.')}, which is usually when fast inquiry response matters most."
        else:
            observation = f"I was looking at how {name} handles new property inquiries."
        first = (
            f"Hi {name} team. {observation} I help real estate teams respond to new buyer inquiries quickly "
            f"and route serious prospects into qualified appointments. Thought this may be useful if you are handling "
            f"project or property inquiries right now."
        )
        follow_1 = (
            f"Following up in case this is relevant for {name}. The main area I would look at is {offer.best_offer_match}: "
            f"{offer.expected_business_impact}"
        )
        follow_2 = (
            "If useful, I can share a short workflow map showing how inquiries can move from website/WhatsApp/form "
            "to qualified appointment without adding manual admin for the sales team."
        )
        opener = f"I wanted to understand how {name} currently handles new buyer inquiries from website, WhatsApp, and project pages."
        questions = [
            "How quickly are new buyer inquiries usually contacted after submission?",
            "Which inquiries should go directly to sales versus needing qualification first?",
            "Where do leads most often get delayed: response, qualification, routing, or appointment booking?",
        ]
        objection, response = self.objection_preloader(observed_tooling or [], objection_context)
        return SalesStrategyResult(
            first_outreach_message=first,
            follow_up_message_1=follow_1,
            follow_up_message_2=follow_2,
            discovery_call_opener=opener,
            discovery_questions=questions,
            likely_objection=objection,
            objection_response=response,
        )

    def reachability_pre_score(self, lead: Dict, audit: Dict | None = None) -> Tuple[int, str]:
        audit = audit or {}
        score = 0
        reasons: List[str] = []
        email_intent = str(lead.get("email_contact_intent") or "").lower()
        email_confidence = int(lead.get("email_confidence_score") or 0)
        phone_confidence = int(lead.get("phone_confidence_score") or 0)

        def add(points: int, reason: str) -> None:
            nonlocal score
            score += points
            reasons.append(reason)

        if lead.get("whatsapp_url") or lead.get("whatsapp_link") or audit.get("has_whatsapp"):
            add(35, "WhatsApp is visible.")
        if lead.get("public_email") and email_confidence >= 70:
            if email_intent == "sales_contact":
                add(35, "Sales/enquiry email is available.")
            elif email_intent == "general_contact":
                add(25, "General business email is available.")
            elif email_intent == "media_pr_contact":
                add(10, "Media/PR email is available but weaker for sales outreach.")
            else:
                add(18, "Public business email is available.")
        if lead.get("public_phone") and phone_confidence >= 70:
            add(30, "Public business phone is available.")
        if lead.get("contact_form_url") or lead.get("contact_page_url"):
            add(30, "Official contact form/page is available.")
        if lead.get("inquiry_form_url"):
            add(32, "Project inquiry/register-interest form is available.")
        if lead.get("crm_form_url"):
            add(22, "CRM/routed lead form is available.")
        if lead.get("company_linkedin_url") and score < 50:
            add(12, "Company LinkedIn is available as a manual research path.")
        if self.contact_quality(lead) == "weak":
            score -= 20
            reasons.append("Best contact path is weak.")
        if not has_valid_contact_path(lead):
            score -= 35
            reasons.append("No strong or medium public business contact path confirmed.")

        final_score = max(0, min(100, score))
        if final_score >= 80:
            level = "Strong reachability"
        elif final_score >= 55:
            level = "Moderate reachability"
        elif final_score >= 30:
            level = "Weak reachability"
        else:
            level = "Poor reachability"
        return final_score, f"{level}: {' '.join(reasons) if reasons else 'No public contact path signals found.'}"

    def detect_tooling(self, lead: Dict, audit: Dict | None = None, html: str = "") -> List[str]:
        audit = audit or {}
        text = self._combined_text(lead, audit, html)
        paths = " ".join(
            str(lead.get(key) or "")
            for key in [
                "best_contact_path",
                "contact_path",
                "contact_form_url",
                "inquiry_form_url",
                "crm_form_url",
                "contact_page_url",
                "website_audit_summary",
                "lead_capture_gap",
            ]
        ).lower()
        combined = f"{text} {paths}"
        observed: List[str] = []
        for tool, terms in CRM_TOOL_TERMS.items():
            if any(term in combined for term in terms):
                observed.append(tool)
        if lead.get("whatsapp_url") or lead.get("whatsapp_link") or audit.get("has_whatsapp") or "whatsapp" in combined:
            observed.append("whatsapp")
        if audit.get("has_contact_form") or lead.get("contact_form_url") or lead.get("inquiry_form_url") or lead.get("crm_form_url"):
            observed.append("form")
        if not observed and (lead.get("public_email") or lead.get("public_phone")):
            observed.append("manual_contact")
        result: List[str] = []
        for item in observed:
            if item not in result:
                result.append(item)
        return result

    def objection_context(self, observed_tooling: List[str], lead: Dict, audit: Dict | None = None) -> str:
        audit = audit or {}
        if any(tool in observed_tooling for tool in ["hubspot", "salesforce", "zoho"]):
            return "CRM/form tooling is visible; position this as qualification and routing improvement, not CRM replacement."
        if any(tool in observed_tooling for tool in ["typeform", "jotform"]):
            return "Form tooling is visible; position this as faster follow-up and better buyer qualification after form submission."
        if "live_chat" in observed_tooling:
            return "Live chat is visible; position this as lead routing and appointment handoff support."
        if "whatsapp" in observed_tooling:
            return "WhatsApp is visible; position this as structured qualification and follow-up, not replacing WhatsApp."
        if "form" in observed_tooling:
            return "A form path is visible; position this as speed-to-lead and appointment routing after inquiry."
        return "Manual sales handling likely exists; position this as support for response speed and qualification."

    def objection_preloader(self, observed_tooling: List[str], objection_context: str) -> Tuple[str, str]:
        if any(tool in observed_tooling for tool in ["hubspot", "salesforce", "zoho"]):
            return (
                "We already use a CRM for inquiries.",
                "That makes sense. This would not replace the CRM; the focus is qualifying serious buyers faster and routing them into the existing CRM/sales process with less delay.",
            )
        if any(tool in observed_tooling for tool in ["typeform", "jotform"]):
            return (
                "Our website form already collects inquiries.",
                "Understood. The opportunity is usually what happens after the form: faster response, buyer qualification, and routing the right inquiries into booked conversations.",
            )
        if "live_chat" in observed_tooling:
            return (
                "We already have chat/live support.",
                "That helps with availability. The workflow idea would focus on qualifying property intent and routing serious buyers into appointments after the chat or form interaction.",
            )
        if "whatsapp" in observed_tooling:
            return (
                "Most inquiries already come through WhatsApp.",
                "That is exactly where structure can help. The goal is to qualify WhatsApp inquiries, follow up consistently, and route serious buyers without adding manual admin.",
            )
        return (
            "We already have a CRM or sales team handling inquiries.",
            "That makes sense. This would not replace the team; the focus is reducing response delay, qualifying serious buyers earlier, and routing the right inquiries into the existing sales process.",
        )

    def confidence_scores(self, lead: Dict, evidence: List[EvidenceRecord], triggers: List[TriggerRecord]) -> Tuple[int, int, int]:
        validation_sources = int(lead.get("validation_sources_count") or 0)
        official = int(lead.get("official_website_confidence_score") or 0)
        company = int(lead.get("company_name_confidence_score") or 0)
        location = 90 if lead.get("location_match") in {True, 1, "1", "true"} else 35
        evidence_avg = int(sum(item.confidence_score for item in evidence) / max(1, len(evidence)))
        data = min(100, int((official * 0.25) + (company * 0.2) + (location * 0.15) + (min(validation_sources, 3) * 10) + (evidence_avg * 0.2)))

        quality = self.contact_quality(lead)
        contact_base = 90 if quality == "strong" else 70 if quality == "medium" else 35 if quality == "weak" else 20
        if lead.get("public_email"):
            contact_base = max(contact_base, int(lead.get("email_confidence_score") or 0))
        if lead.get("public_phone"):
            contact_base = max(contact_base, int(lead.get("phone_confidence_score") or 0))
        contact = min(100, contact_base)

        trigger_strength = max([trigger.confidence_score for trigger in triggers] or [0])
        opportunity = min(100, int((int(lead.get("real_estate_relevance_score") or 0) * 0.25) + (trigger_strength * 0.25) + (contact * 0.2) + (data * 0.15) + (20 if lead.get("pitch_angle") else 0)))
        return data, contact, opportunity

    def do_not_contact_flags(self, lead: Dict, icp: ICPFitResult, triggers: List[TriggerRecord], data_confidence: int, contact_confidence: int) -> List[str]:
        flags = []
        if not has_valid_contact_path(lead):
            flags.append("no valid contact path")
        if lead.get("location_match") in {False, 0, "0", "false"}:
            flags.append("wrong location")
        if icp.icp_fit_score < 65:
            flags.append("weak business fit")
        if lead.get("not_duplicate") in {False, 0, "0", "false"}:
            flags.append("duplicate")
        if lead.get("not_aggregator_only") in {False, 0, "0", "false"}:
            flags.append("aggregator only")
        if data_confidence < 60 or contact_confidence < 50:
            flags.append("low confidence")
        if not any(trigger.confidence_score >= 60 for trigger in triggers):
            flags.append("no trigger")
        if int(lead.get("real_estate_relevance_score") or 0) < 50:
            flags.append("possible irrelevant company")
        if int(lead.get("company_name_confidence_score") or 0) < 70 or self.contact_quality(lead) == "weak":
            flags.append("needs manual review")
        return flags

    def tier_lead(
        self,
        lead: Dict,
        icp: ICPFitResult,
        triggers: List[TriggerRecord],
        flags: List[str],
        audit: Dict | None = None,
    ) -> str:
        validation_status = str(lead.get("validation_status") or "").lower()
        status = str(lead.get("status") or lead.get("lead_status") or "").lower()
        effort_level = int(lead.get("effort_level_reached") or lead.get("research_effort_level_reached") or 0)
        processing_status = str(
            lead.get("processing_completion_status") or lead.get("research_completion_status") or ""
        ).lower()
        if status == "rejected" or validation_status == "rejected":
            return "Reject: do not contact"
        if validation_status == "weak" and not has_valid_contact_path(lead):
            return "Reject: do not contact"
        effort_ready = effort_level == 0 or effort_level >= 4
        processing_complete = not processing_status or processing_status == "complete"
        strong_or_medium_contact = self.contact_quality(lead) in {"strong", "medium"}
        clear_trigger = any(trigger.confidence_score >= 60 for trigger in triggers)
        base_tier_1 = (
            icp.icp_fit_score >= 85
            and int(lead.get("official_website_confidence_score") or 0) >= 80
            and int(lead.get("real_estate_relevance_score") or 0) >= 80
            and strong_or_medium_contact
            and clear_trigger
            and bool(lead.get("pitch_angle") or lead.get("lead_capture_gap"))
            and lead.get("not_duplicate") in {True, 1, "1", "true"}
            and effort_ready
            and processing_complete
            and self.audit_completed(lead, audit)
            and self.tier1_contact_verified(lead)
        )
        hard_flags = set(flags) - {"needs manual review"}
        if base_tier_1 and not hard_flags:
            return "Tier 1: Contact immediately"
        if (
            icp.icp_fit_score >= 72
            and strong_or_medium_contact
            and clear_trigger
            and "possible irrelevant company" not in flags
            and (effort_level == 0 or effort_level >= 3)
        ):
            return "Tier 2: Good lead, review manually"
        if icp.icp_fit_score >= 50 and "possible irrelevant company" not in flags:
            return "Tier 3: Save for later"
        return "Reject: do not contact"

    def tier1_contact_verified(self, lead: Dict) -> bool:
        """Tier 1 means "contact immediately", so the contact path must be real.

        Email paths require a deliverable verification result. Phone, WhatsApp,
        and form paths found on the official site count as verified by source.
        """
        path = str(lead.get("best_contact_path") or lead.get("contact_path") or "").strip()
        path_type = str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").strip().lower()
        if not path_type or path_type == "none":
            path_type = self._infer_contact_path_type(path)
        if path_type == "email":
            email_status = str(lead.get("email_verification_status") or "").strip().lower()
            return email_status == "deliverable"
        return path_type in {"phone", "whatsapp", "contact_form", "inquiry_form", "crm_form"}

    def _infer_contact_path_type(self, path: str) -> str:
        lowered = path.lower()
        if not lowered:
            return ""
        if "wa.me" in lowered or "whatsapp" in lowered:
            return "whatsapp"
        if "@" in lowered and not lowered.startswith("http"):
            return "email"
        if lowered.startswith("+") or re.sub(r"[\s().-]", "", lowered).isdigit():
            return "phone"
        if lowered.startswith("http"):
            return "contact_form"
        return ""

    def build_why_good_lead(
        self,
        lead: Dict,
        audit: Dict | None,
        triggers: List[TriggerRecord],
        icp: ICPFitResult,
        tier: str,
    ) -> str:
        audit = audit or {}
        name = self.company_name(lead)
        category = self._category_phrase(lead)
        location = ", ".join(str(lead.get(key) or "").strip() for key in ["city", "country"] if lead.get(key))
        parts: List[str] = []
        identity = f"{name} is a {category}"
        if location:
            identity += f" in {location}"
        website_confidence = int(lead.get("official_website_confidence_score") or 0)
        if website_confidence >= 80:
            identity += " with a verified official website"
        parts.append(identity + ".")
        if triggers:
            best = sorted(triggers, key=lambda item: item.confidence_score, reverse=True)[0]
            parts.append(f"Why now: {best.trigger_summary.rstrip('.')}.")
        parts.append(self._contact_path_sentence(lead))
        # Prefer the audit's own gap list; the lead's stored copy may be an older
        # pitch-formatted sentence that truncates badly.
        gap = usable_audit_gap(audit.get("lead_capture_gap")) or usable_audit_gap(lead.get("lead_capture_gap"))
        if gap and self.audit_completed(lead, audit):
            first_gaps = ", ".join(segment.strip() for segment in gap.split(",")[:2]).rstrip(".")
            parts.append(f"Opportunity: {first_gaps}.")
        if not self.audit_completed(lead, audit):
            parts.append("Caution: the website blocked or skipped the automated review, so open it manually before contacting.")
        if tier.startswith("Reject"):
            parts.append("Marked do-not-contact by the quality rules; treat the points above as research context only.")
        return " ".join(part for part in parts if part)

    def _contact_path_sentence(self, lead: Dict) -> str:
        path = str(lead.get("best_contact_path") or lead.get("contact_path") or "").strip()
        path_type = str(lead.get("best_contact_path_type") or lead.get("contact_path_type") or "").strip().lower()
        if not path or path_type in {"", "none"}:
            return "No public contact path was confirmed yet, so this lead is research-only for now."
        if path_type == "email":
            email_status = str(lead.get("email_verification_status") or "").strip().lower()
            if email_status == "deliverable":
                return f"Best contact: {path} (email verified deliverable)."
            if email_status == "risky_catchall":
                return f"Best contact: {path} (email accepted, but the domain accepts any address, so treat as risky)."
            if email_status in {"undeliverable", "invalid_syntax", "no_mx"}:
                return f"Contact caution: the listed email {path} failed verification; use another path."
            return f"Best contact: {path} (email found on an official page; deliverability not confirmed yet)."
        labels = {
            "phone": "public business phone",
            "whatsapp": "official WhatsApp",
            "contact_form": "official contact form",
            "inquiry_form": "project inquiry form",
            "crm_form": "CRM-routed lead form",
            "social_page": "official social page",
        }
        label = labels.get(path_type, path_type or "public contact path")
        if len(path) > 80:
            # Pre-filled WhatsApp/CRM links can be hundreds of characters; show
            # only the host here. The full URL stays on the lead record.
            from urllib.parse import urlparse

            host = urlparse(path).netloc or path[:60]
            return f"Best contact: {label} on {host} (full link saved on the lead record)."
        return f"Best contact: {path} ({label} found on the official website)."

    def strongest_trigger(self, triggers: List[TriggerRecord]) -> str:
        if not triggers:
            return "No clear trigger found."
        best = sorted(triggers, key=lambda item: item.confidence_score, reverse=True)[0]
        return best.trigger_summary

    def company_name(self, lead: Dict) -> str:
        name = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "The company")
        # Long title-style names ("Joel Goodrich, Top Luxury Real Estate Agent in
        # San Francisco") read badly in greetings; keep the part before the comma.
        if len(name) > 40 and "," in name:
            short = name.split(",")[0].strip()
            if len(short) >= 3:
                name = short
        return name

    def contact_quality(self, lead: Dict) -> str:
        return str(lead.get("best_contact_path_quality") or lead.get("contact_path_quality") or "")

    def _combined_text(self, lead: Dict, audit: Dict, html: str) -> str:
        values = [
            lead.get("business_name"),
            lead.get("company_name"),
            lead.get("clean_company_name"),
            lead.get("category"),
            lead.get("business_category"),
            lead.get("target_type"),
            lead.get("city"),
            lead.get("area"),
            lead.get("notes"),
            lead.get("lead_capture_gap"),
            lead.get("website_audit_summary"),
            audit.get("summary"),
            audit.get("lead_capture_gap"),
            html[:15000],
        ]
        return normalize_text(" ".join(str(value or "") for value in values))

    def _snippet(self, text: str, term: str) -> str:
        if not text:
            return ""
        term = normalize_text(term)
        index = text.find(term)
        if index < 0:
            return text[:220]
        start = max(0, index - 90)
        end = min(len(text), index + 160)
        return text[start:end].strip()

    def _dedupe_triggers(self, triggers: List[TriggerRecord]) -> List[TriggerRecord]:
        by_type: Dict[str, TriggerRecord] = {}
        for trigger in triggers:
            existing = by_type.get(trigger.trigger_type)
            if not existing or trigger.confidence_score > existing.confidence_score:
                by_type[trigger.trigger_type] = trigger
        return list(by_type.values())
