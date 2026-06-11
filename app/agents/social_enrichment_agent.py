from __future__ import annotations

from typing import Dict

from app.core.database import get_lead, update_lead_fields
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.source import model_to_dict
from app.services.social_enrichment_service import SocialEnrichmentService


class SocialEnrichmentAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = SocialEnrichmentService(guard)

    def enrich_lead(self, lead_id: int, confirmed: bool = True, use_search: bool = True) -> Dict:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        result = self.service.enrich(lead, confirmed=confirmed, use_search=use_search)
        data = model_to_dict(result)
        changed = any(
            data.get(field)
            for field in [
                "company_linkedin_url",
                "company_instagram_url",
                "company_facebook_url",
                "company_x_url",
                "company_youtube_url",
                "decision_maker_linkedin_url",
                "decision_maker_instagram_url",
            ]
        )
        updates = {
            "company_linkedin_url": data.get("company_linkedin_url"),
            "company_linkedin_confidence": data.get("company_linkedin_confidence"),
            "company_instagram_url": data.get("company_instagram_url"),
            "company_instagram_confidence": data.get("company_instagram_confidence"),
            "company_facebook_url": data.get("company_facebook_url"),
            "company_facebook_confidence": data.get("company_facebook_confidence"),
            "company_x_url": data.get("company_x_url"),
            "company_x_confidence": data.get("company_x_confidence"),
            "company_youtube_url": data.get("company_youtube_url"),
            "company_youtube_confidence": data.get("company_youtube_confidence"),
            "decision_maker_linkedin_url": data.get("decision_maker_linkedin_url"),
            "decision_maker_linkedin_confidence": data.get("decision_maker_linkedin_confidence"),
            "decision_maker_instagram_url": data.get("decision_maker_instagram_url"),
            "decision_maker_instagram_confidence": data.get("decision_maker_instagram_confidence"),
            "decision_maker_profile_source_url": data.get("decision_maker_profile_source_url"),
            "decision_maker_profile_status": data.get("decision_maker_profile_status"),
            "public_leadership_page_url": data.get("public_leadership_page_url"),
            "social_enrichment_status": data.get("social_enrichment_status"),
            "social_enrichment_notes": data.get("social_enrichment_notes"),
        }
        keep_empty = {"social_enrichment_status", "social_enrichment_notes", "decision_maker_profile_status"}
        updates = {key: value for key, value in updates.items() if value not in (None, "") or key in keep_empty}
        if changed and lead.get("status") == "exported":
            updates["updated_since_last_export"] = True
            updates["export_status"] = "updated_after_export"
        update_lead_fields(self.guard.conn, lead_id, updates)
        log_activity(
            self.guard.conn,
            "social_enrichment",
            f"Social enrichment finished: {data.get('social_enrichment_status')}.",
            source=lead.get("website"),
            lead_id=lead_id,
            metadata=data,
        )
        return data
