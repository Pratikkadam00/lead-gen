from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class ResearchTarget(BaseModel):
    country: str = "Global"
    state_region: Optional[str] = None
    city: str
    area: Optional[str] = None
    language_hint: Optional[str] = None
    niche: str = "luxury real estate developers"
    target_type: str = "developer / premium brokerage"
    optional_keyword: Optional[str] = None
    high_ticket_mode: bool = True
    strict_target_match: bool = False
    research_depth: str = "deep"
    max_leads: int = 10
    max_search_queries: int = 8
    max_pages_per_website: int = 5
    browser_mode: str = "headless"
    rate_limit_seconds: float = 3.0
    max_runtime_seconds: int = 180


class PlannedQuery(BaseModel):
    query: str
    intent: str


class CandidateURL(BaseModel):
    title: str
    url: str
    snippet: str = ""
    query: str = ""
    provider: str = "public_search"
    source_type: str = "search"
    normalized_url: Optional[str] = None


class OfficialWebsiteVerification(BaseModel):
    url: str
    official_website: Optional[str] = None
    company_name: Optional[str] = None
    clean_company_name: Optional[str] = None
    raw_company_title: Optional[str] = None
    company_name_confidence_score: int = 0
    company_name_needs_manual_review: bool = False
    business_entity_type: str = "Unknown / needs review"
    target_match_status: str = "Needs review"
    title: Optional[str] = None
    confidence_score: int = 0
    real_estate_relevance_score: int = 0
    location_match: bool = False
    has_valid_website: bool = False
    has_contact_signal: bool = False
    aggregator_only: bool = False
    rejected: bool = False
    rejection_reason: Optional[str] = None
    manual_review_recommended: bool = False
    reasons: List[str] = Field(default_factory=list)
    html: str = ""


class ContactDiscoveryResult(BaseModel):
    public_email: Optional[str] = None
    email_status: str = "not_found_publicly"
    email_contact_intent: str = "weak_contact"
    email_source_url: Optional[str] = None
    email_confidence_score: int = 0
    email_verification_status: str = "not_checked"
    email_verification_checked_at: Optional[str] = None
    email_verification_notes: Optional[str] = None
    email_verification_mx_host: Optional[str] = None
    email_verification_smtp_code: Optional[int] = None
    public_phone: Optional[str] = None
    phone_status: str = "not_found_publicly"
    phone_source_url: Optional[str] = None
    phone_confidence_score: int = 0
    whatsapp_url: Optional[str] = None
    whatsapp_source_url: Optional[str] = None
    contact_form_url: Optional[str] = None
    inquiry_form_url: Optional[str] = None
    crm_form_url: Optional[str] = None
    company_linkedin_url: Optional[str] = None
    facebook_url: Optional[str] = None
    instagram_url: Optional[str] = None
    sales_office_address: Optional[str] = None
    best_contact_path: Optional[str] = None
    best_contact_path_type: str = "none"
    best_contact_path_quality: str = "weak"
    best_contact_source_url: Optional[str] = None
    contact_path: Optional[str] = None
    contact_path_type: str = "none"
    contact_path_quality: str = "weak"
    pages_checked: List[str] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)


class DecisionMakerPublicInfo(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    source_url: Optional[str] = None
    confidence: int = 0
    contact_status: str = "not_found_from_compliant_public_sources"
    public_contact_available: bool = False


class ValidationResult(BaseModel):
    validation_status: str = "weak"
    validation_sources_count: int = 0
    validation_sources: List[str] = Field(default_factory=list)
    validation_notes: str = ""
    confidence_score: int = 0
    company_appears_active: bool = False


class QualityDecision(BaseModel):
    passed: bool
    lead_status: str = "needs_review"
    reasons: List[str] = Field(default_factory=list)


class GlobalLeadHunterResult(BaseModel):
    run_id: int = 0
    planned_queries: List[PlannedQuery] = Field(default_factory=list)
    candidate_count: int = 0
    saved_count: int = 0
    rejected_count: int = 0
    lead_ids: List[int] = Field(default_factory=list)
    rejected_lead_ids: List[int] = Field(default_factory=list)
    diagnostics: List[Dict] = Field(default_factory=list)
