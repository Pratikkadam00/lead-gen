from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class WebsiteAuditResult(BaseModel):
    website: str
    load_status: str = "not_started"
    http_status: Optional[int] = None
    response_time_ms: Optional[int] = None
    is_slow: bool = False
    has_contact_form: bool = False
    has_whatsapp: bool = False
    has_live_chat: bool = False
    has_booking: bool = False
    has_projects: bool = False
    has_clear_ctas: bool = False
    has_above_fold_capture: bool = False
    has_automation_indicators: bool = False
    has_chatbot: bool = False
    forms_too_basic: bool = False
    phone_hard_to_find: bool = True
    mobile_friendly: bool = False
    premium_brand_signal: bool = False
    advertising_loss_risk: bool = False
    contact_page_url: Optional[str] = None
    discovered_email: Optional[str] = None
    discovered_phone: Optional[str] = None
    discovered_whatsapp: Optional[str] = None
    lead_capture_gap: str = ""
    summary: str = ""
    errors: List[str] = Field(default_factory=list)
    raw_signals: Dict[str, Any] = Field(default_factory=dict)


class QualificationResult(BaseModel):
    score: int
    category: str
    score_breakdown: Dict[str, int] = Field(default_factory=dict)
    reasons: List[str] = Field(default_factory=list)


class PitchAngleResult(BaseModel):
    main_gap: str
    why_it_matters: str
    lost_revenue_angle: str
    outreach_hook: str
    suggested_pitch_angle: str
    suggested_first_message: str

