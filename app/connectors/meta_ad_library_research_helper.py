from __future__ import annotations

from app.models.source import SourceCandidate


class MetaAdLibraryResearchHelper:
    name = "meta_ad_library_helper"
    enabled = False

    def create_manual_note(
        self, business_name: str, ad_library_url: str, observed_ad_activity: str, notes: str = ""
    ) -> SourceCandidate:
        return SourceCandidate(
            business_name=business_name,
            category="Real estate advertiser",
            source_name=self.name,
            source_url=ad_library_url,
            notes=f"Observed ad activity: {observed_ad_activity}. {notes}".strip(),
            raw_data={
                "ad_library_url": ad_library_url,
                "observed_ad_activity": observed_ad_activity,
                "notes": notes,
            },
        )

