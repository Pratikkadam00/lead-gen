from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class SocialEnrichmentResult(BaseModel):
    company_linkedin_url: Optional[str] = None
    company_linkedin_confidence: int = 0
    company_instagram_url: Optional[str] = None
    company_instagram_confidence: int = 0
    company_facebook_url: Optional[str] = None
    company_facebook_confidence: int = 0
    company_x_url: Optional[str] = None
    company_x_confidence: int = 0
    company_youtube_url: Optional[str] = None
    company_youtube_confidence: int = 0
    decision_maker_linkedin_url: Optional[str] = None
    decision_maker_linkedin_confidence: int = 0
    decision_maker_instagram_url: Optional[str] = None
    decision_maker_instagram_confidence: int = 0
    decision_maker_profile_source_url: Optional[str] = None
    decision_maker_profile_status: str = "not_found"
    public_leadership_page_url: Optional[str] = None
    social_enrichment_status: str = "not_found"
    social_enrichment_notes: str = ""
    evidence: List[str] = Field(default_factory=list)
