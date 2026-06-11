from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


SourceType = Literal[
    "manual_csv",
    "manual_text",
    "public_website",
    "public_directory",
    "public_api",
    "research_helper",
    "disabled_placeholder",
]


class SourceConnector(BaseModel):
    name: str
    display_name: str
    source_type: SourceType
    allowed_method: str
    rate_limit_seconds: float = 3.0
    data_fields: List[str] = Field(default_factory=list)
    compliance_notes: str
    enabled: bool = True
    requires_confirmation: bool = True
    supports_external_requests: bool = False
    reason_disabled: Optional[str] = None


class PermissionRequest(BaseModel):
    connector_name: str
    display_name: str
    source_type: SourceType
    allowed_method: str
    data_to_collect: List[str]
    compliance_notes: str
    warnings: List[str] = Field(default_factory=list)
    requires_external_action: bool = False
    confirmation_prompt: str = "Do you want to continue?"


class SourceCandidate(BaseModel):
    business_name: Optional[str] = None
    category: Optional[str] = None
    website: Optional[str] = None
    location: Optional[str] = None
    city: Optional[str] = None
    area: Optional[str] = None
    contact_page_url: Optional[str] = None
    public_phone: Optional[str] = None
    public_email: Optional[str] = None
    whatsapp_link: Optional[str] = None
    social_links: Dict[str, str] = Field(default_factory=dict)
    source_url: Optional[str] = None
    source_name: str = "manual"
    notes: Optional[str] = None
    raw_data: Dict[str, Any] = Field(default_factory=dict)


def model_to_dict(model: BaseModel) -> Dict[str, Any]:
    """Support both Pydantic v1 and v2 for beginner-friendly installs."""
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()

