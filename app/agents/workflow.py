from __future__ import annotations

from typing import Iterable, List, Tuple

from app.agents.lead_collection_agent import LeadCollectionAgent
from app.agents.pitch_angle_agent import PitchAngleAgent
from app.agents.qualification_agent import QualificationAgent
from app.agents.website_audit_agent import WebsiteAuditAgent
from app.models.source import SourceCandidate


class ResearchWorkflow:
    def __init__(self, guard):
        self.guard = guard
        self.collector = LeadCollectionAgent(guard)
        self.auditor = WebsiteAuditAgent(guard)
        self.qualifier = QualificationAgent(guard)
        self.pitcher = PitchAngleAgent(guard)

    def run(
        self,
        candidates: Iterable[SourceCandidate],
        confirmed: bool,
        allow_without_website: bool = False,
        enrich_public_contact: bool = False,
        audit_websites: bool = True,
    ) -> List[Tuple[int, bool]]:
        saved = self.collector.collect(
            candidates,
            confirmed=confirmed,
            allow_without_website=allow_without_website,
            enrich_public_contact=enrich_public_contact,
        )
        for lead_id, _is_duplicate in saved:
            if audit_websites:
                self.auditor.audit_lead(lead_id, confirmed=confirmed)
            self.pitcher.generate_for_lead(lead_id)
            self.qualifier.score_lead(lead_id)
        return saved

