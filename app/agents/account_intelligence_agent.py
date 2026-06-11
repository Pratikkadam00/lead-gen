from __future__ import annotations

from typing import Dict

from app.agents.meta_ad_check_agent import MetaAdCheckAgent
from app.core.database import (
    get_latest_audit,
    get_latest_pitch,
    get_lead,
    mark_lead_research_signal,
    save_evidence_records,
    save_trigger_records,
    update_lead_fields,
)
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.source import model_to_dict
from app.agents.trigger_detection_agent import TriggerDetectionAgent
from app.models.account_intelligence import TriggerRecord
from app.services.account_intelligence_service import AccountIntelligenceService
from app.services.lead_validation_service import clean_company_name, is_generic_company_name


class AccountIntelligenceAgent:
    """Builds CEO-level account intelligence from already collected public evidence."""

    def __init__(self, guard: SecurityGuard, *, enable_meta_ad_check: bool = True):
        self.guard = guard
        self.service = AccountIntelligenceService()
        self.enable_meta_ad_check = enable_meta_ad_check

    def generate_for_lead(self, lead_id: int, html: str = "") -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        audit = get_latest_audit(self.guard.conn, lead_id) or {}
        pitch = get_latest_pitch(self.guard.conn, lead_id) or {}
        trigger_agent = TriggerDetectionAgent(self.guard)
        current_pages = trigger_agent.pages_from_context(lead, audit, html=html)
        new_content_pages = trigger_agent.detect_new_content_pages(lead_id, current_pages)
        new_content_trigger = trigger_agent.build_new_content_trigger(new_content_pages)
        extra_triggers = [new_content_trigger] if new_content_trigger else []
        result = self.service.generate(lead, audit=audit, pitch=pitch, html=html, extra_triggers=extra_triggers)
        meta_ad_result = None
        meta_ad_trigger = None
        if self._should_run_meta_ad_check(lead, result):
            meta_ad_result = self._run_meta_ad_check(lead)
            if meta_ad_result and meta_ad_result.get("active_ads_found"):
                meta_ad_trigger = TriggerRecord(
                    trigger_type="currently_running_meta_ads",
                    trigger_summary="Public Meta Ad Library check indicates active Facebook/Instagram ads.",
                    source_url=str(meta_ad_result.get("check_url") or ""),
                    evidence_snippet=f"Active Meta ads found. Estimated visible count: {meta_ad_result.get('ad_count_estimate') or 'unknown'}.",
                    confidence_score=78,
                )
                extra_triggers = [*extra_triggers, meta_ad_trigger]
                result = self.service.generate(lead, audit=audit, pitch=pitch, html=html, extra_triggers=extra_triggers)
        save_evidence_records(self.guard.conn, lead_id, result.evidence)
        trigger_agent.save_pages_observed_snapshot(lead_id, current_pages)
        if meta_ad_result:
            MetaAdCheckAgent(self.guard).save_evidence(lead_id, meta_ad_result)
        save_trigger_records(self.guard.conn, lead_id, result.triggers)
        trigger_types = [trigger.trigger_type for trigger in result.triggers]
        mark_lead_research_signal(
            self.guard.conn,
            lead_id,
            trigger_types,
            source_url=str(lead.get("official_website") or lead.get("website") or ""),
            evidence_snippet=result.brief.strongest_trigger,
        )
        update_lead_fields(
            self.guard.conn,
            lead_id,
            {
                "icp_fit_score": result.icp.icp_fit_score,
                "icp_fit_grade": result.icp.icp_fit_grade,
                "lead_tier": result.lead_tier,
                "data_confidence_score": result.data_confidence_score,
                "contact_confidence_score": result.contact_confidence_score,
                "sales_opportunity_confidence_score": result.sales_opportunity_confidence_score,
                "do_not_contact_flags": result.do_not_contact_flags,
                "account_brief": result.brief.account_brief,
                "company_summary": result.brief.company_summary,
                "why_good_lead": result.brief.why_good_lead,
                "strongest_trigger": result.brief.strongest_trigger,
                "best_offer_match": result.offer.best_offer_match,
                "why_this_offer": result.offer.why_this_offer,
                "expected_business_impact": result.offer.expected_business_impact,
                "offer_match_confidence_score": result.offer.confidence_score,
                "first_outreach_message": result.strategy.first_outreach_message,
                "follow_up_message_1": result.strategy.follow_up_message_1,
                "follow_up_message_2": result.strategy.follow_up_message_2,
                "discovery_call_opener": result.strategy.discovery_call_opener,
                "discovery_questions": result.strategy.discovery_questions,
                "likely_objection": result.strategy.likely_objection,
                "objection_response": result.strategy.objection_response,
                "reachability_pre_score": result.reachability_pre_score,
                "reachability_summary": result.reachability_summary,
                "observed_tooling": result.observed_tooling,
                "objection_context": result.objection_context,
            },
        )
        if new_content_pages:
            update_lead_fields(self.guard.conn, lead_id, {"reactivated_hot": True})
            trigger_agent.log_reactivated_hot(lead_id, new_content_pages)
        data = result.model_dump() if hasattr(result, "model_dump") else result.dict()
        log_activity(
            self.guard.conn,
            "account_intelligence",
            f"Account intelligence generated: {result.lead_tier}, ICP {result.icp.icp_fit_score}.",
            source="account_intelligence",
            lead_id=lead_id,
            metadata={
                "tier": result.lead_tier,
                "icp_fit_score": result.icp.icp_fit_score,
                "triggers": [model_to_dict(trigger) for trigger in result.triggers],
                "flags": result.do_not_contact_flags,
            },
        )
        return data

    def _should_run_meta_ad_check(self, lead: Dict, result) -> bool:
        if not self.enable_meta_ad_check:
            return False
        effort_level = int(lead.get("effort_level_reached") or lead.get("research_effort_level_reached") or 0)
        if effort_level < 4:
            return False
        return str(result.lead_tier or "").startswith(
            ("Tier 1: Contact immediately", "Tier 2: Good lead, review manually")
        )

    def _run_meta_ad_check(self, lead: Dict) -> Dict | None:
        country = str(lead.get("country") or lead.get("location") or "").strip()
        website = str(lead.get("official_website") or lead.get("website") or "").strip()
        company = self._meta_company_name(lead, website)
        if not company or not country:
            return None
        try:
            return MetaAdCheckAgent(self.guard).run_check_active_ads(
                company,
                country,
                domain_or_url=website,
            )
        except Exception as exc:
            log_activity(
                self.guard.conn,
                "meta_ad_check_skipped",
                "Meta Ad Library check skipped safely.",
                source="account_intelligence",
                lead_id=int(lead.get("id") or 0) or None,
                metadata={"reason": str(exc)},
            )
            return None

    def _meta_company_name(self, lead: Dict, website: str) -> str:
        raw = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "").strip()
        cleaned = clean_company_name(raw, website)
        if not cleaned or is_generic_company_name(cleaned):
            return ""
        return cleaned
