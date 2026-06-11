from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class EvidenceRecord(BaseModel):
    field_name: str
    value: str
    source_url: str = ""
    evidence_snippet: str = ""
    confidence_score: int = 0
    evidence_type: Optional[str] = None
    pages_observed: List[str] = Field(default_factory=list)


class TriggerRecord(BaseModel):
    trigger_type: str
    trigger_summary: str
    source_url: str = ""
    evidence_snippet: str = ""
    confidence_score: int = 0


class ICPFitResult(BaseModel):
    icp_fit_score: int
    icp_fit_grade: str
    score_breakdown: Dict[str, int] = Field(default_factory=dict)
    reasons: List[str] = Field(default_factory=list)


class OfferMatchResult(BaseModel):
    best_offer_match: str
    why_this_offer: str
    expected_business_impact: str
    confidence_score: int


class SalesStrategyResult(BaseModel):
    first_outreach_message: str
    follow_up_message_1: str
    follow_up_message_2: str
    discovery_call_opener: str
    discovery_questions: List[str] = Field(default_factory=list)
    likely_objection: str
    objection_response: str


class AccountBriefResult(BaseModel):
    account_brief: str
    company_summary: str
    what_they_sell: str
    target_market: str
    why_high_ticket: str
    current_lead_capture_setup: str
    likely_business_problem: str
    strongest_trigger: str
    best_contact_path: str
    recommended_pitch_angle: str
    confidence_level: str
    next_action: str
    why_good_lead: str = ""


class AccountIntelligenceResult(BaseModel):
    evidence: List[EvidenceRecord] = Field(default_factory=list)
    triggers: List[TriggerRecord] = Field(default_factory=list)
    icp: ICPFitResult
    offer: OfferMatchResult
    brief: AccountBriefResult
    strategy: SalesStrategyResult
    lead_tier: str
    data_confidence_score: int
    contact_confidence_score: int
    sales_opportunity_confidence_score: int
    reachability_pre_score: int = 0
    reachability_summary: str = ""
    observed_tooling: List[str] = Field(default_factory=list)
    objection_context: str = ""
    do_not_contact_flags: List[str] = Field(default_factory=list)
