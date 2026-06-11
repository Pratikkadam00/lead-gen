from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List

from app.agents.contact_discovery_agent import ContactDiscoveryAgent
from app.agents.account_intelligence_agent import AccountIntelligenceAgent
from app.agents.decision_maker_agent import DecisionMakerAgent
from app.agents.export_agent import ExportAgent
from app.agents.lead_quality_filter import LeadQualityFilter
from app.agents.official_website_verification_agent import OfficialWebsiteVerificationAgent
from app.agents.pitch_angle_agent import PitchAngleAgent
from app.agents.query_planning_agent import QueryPlanningAgent
from app.agents.search_agent import SearchAgent
from app.agents.social_enrichment_agent import SocialEnrichmentAgent
from app.agents.validation_agent import MultiSourceValidationAgent
from app.connectors.smart_web_search_connector import SmartWebSearchConnector
from app.core.dedupe import normalize_domain
from app.core.database import (
    assign_lead_to_run,
    complete_research_run,
    create_research_run,
    get_full_lead_records,
    get_lead,
    get_reusable_existing_lead_for_domain,
    insert_or_update_lead,
    mark_domain_visited,
    save_audit,
    should_skip_domain,
    update_lead_fields,
    update_lead_status,
)
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.audit import WebsiteAuditResult
from app.models.global_research import (
    CandidateURL,
    ContactDiscoveryResult,
    GlobalLeadHunterResult,
    OfficialWebsiteVerification,
    QualityDecision,
    ResearchTarget,
    ValidationResult,
)
from app.models.lead import LeadCreate, LeadStatus
from app.services.email_verification_service import record_contact_email_verification
from app.services.export_service import sales_action_block_reason
from app.services.lead_validation_service import build_contact_review_note
from app.services.website_audit_service import WebsiteAuditService


def _boolish(value) -> bool:
    return value in {True, 1, "1", "true", "True", "yes", "YES"}


def _lead_is_blocked_by_user(lead: Dict) -> bool:
    return (
        lead.get("rejection_type") in {"manual_rejected", "do_not_export"}
        or lead.get("export_status") == "do_not_export"
        or _boolish(lead.get("is_archived"))
    )


def _sanitize_decision_reasons(final_status: str, reasons: List[str], lead: Dict) -> List[str]:
    clean = [reason for reason in reasons if reason]
    if final_status != LeadStatus.REJECTED.value:
        return clean
    clean = [reason for reason in clean if "passed strict lead quality filter" not in reason.lower()]
    if clean:
        return clean
    if lead.get("rejection_type") == "manual_rejected":
        return ["Rejected because manual rejection is preserved."]
    if lead.get("export_status") == "do_not_export":
        return ["Rejected because lead is marked do_not_export."]
    if _boolish(lead.get("is_archived")):
        return ["Rejected because lead is archived."]
    if not _boolish(lead.get("has_contact_path")):
        return ["Rejected because no valid contact path exists."]
    validation_status = lead.get("validation_status")
    if validation_status not in {"verified", "partially_verified"}:
        return [f"Rejected because validation status is {validation_status or 'missing'}."]
    return ["Rejected because current quality gates did not pass."]


class GlobalLeadHunterAgent:
    """Goal-driven, quality-first public lead research workflow."""

    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.query_planner = QueryPlanningAgent()
        self.search_agent = SearchAgent(guard)
        self.verifier = OfficialWebsiteVerificationAgent(guard)
        self.contact_discovery = ContactDiscoveryAgent(guard)
        self.validator = MultiSourceValidationAgent(guard)
        self.quality_filter = LeadQualityFilter()
        self.decision_maker = DecisionMakerAgent(guard)
        self.social_enrichment = SocialEnrichmentAgent(guard)
        self.pitcher = PitchAngleAgent(guard)
        self.account_intelligence = AccountIntelligenceAgent(guard)

    def run(self, target: ResearchTarget, confirmed: bool = True) -> Dict:
        self.guard.assert_source_allowed("smart_web_research", confirmed=confirmed)
        self.guard.assert_source_allowed("public_website", confirmed=confirmed)
        run_id = create_research_run(
            self.guard.conn,
            run_name=f"{target.city or target.country} {target.niche} research",
            target=target,
            status="running",
        )
        planned_queries = self.query_planner.plan(target)
        try:
            candidates = self.search_agent.search(target, planned_queries)
            if not candidates:
                candidates = self._seed_candidates(target)
        except Exception:
            complete_research_run(self.guard.conn, run_id, status="failed", notes="Search failed before candidates could be processed.")
            raise

        lead_ids: List[int] = []
        rejected_ids: List[int] = []
        diagnostics: List[Dict] = []
        accepted_count = 0
        sales_action_ready_ids: set[int] = set()
        started_at = time.monotonic()
        max_runtime_seconds = max(30, int(target.max_runtime_seconds or 180))

        for candidate in candidates:
            if len(sales_action_ready_ids) >= target.max_leads:
                break
            candidate_domain = candidate.normalized_url or candidate.url
            canonical_action, canonical_record, canonical_reason = self._fresh_canonical_sales_action_decision(
                candidate_domain,
                run_id,
                target,
            )
            if canonical_action == "reuse" and canonical_record:
                lead = canonical_record.get("lead") or {}
                lead_id = int(lead.get("id") or 0)
                if lead_id:
                    assign_lead_to_run(self.guard.conn, lead_id, run_id)
                    sales_action_ready_ids.add(lead_id)
                    diagnostics.append(
                        {
                            "candidate_url": candidate.url,
                            "decision": "Existing record reused",
                            "result_status": "existing_record_reused",
                            "canonical_lead_id": lead_id,
                            "clean_company_name": lead.get("clean_company_name") or lead.get("company_name") or "",
                            "website": lead.get("official_website") or lead.get("website") or "",
                            "reason": canonical_reason,
                        }
                    )
                    log_activity(
                        self.guard.conn,
                        "candidate_domain_reused_existing_lead",
                        canonical_reason,
                        source="global_lead_hunter",
                        lead_id=lead_id,
                        metadata={"url": candidate.url, "normalized_url": candidate.normalized_url, "run_id": run_id},
                    )
                    continue
            if canonical_action == "skip" and canonical_record:
                lead = canonical_record.get("lead") or {}
                diagnostics.append(
                    {
                        "candidate_url": candidate.url,
                        "decision": "skipped",
                        "result_status": "skipped_internal_only",
                        "canonical_lead_id": lead.get("id"),
                        "reason": canonical_reason,
                    }
                )
                log_activity(
                    self.guard.conn,
                    "candidate_domain_skipped",
                    canonical_reason,
                    source="global_lead_hunter",
                    lead_id=lead.get("id"),
                    metadata={"url": candidate.url, "normalized_url": candidate.normalized_url, "run_id": run_id},
                )
                continue
            skip_domain, skip_reason = should_skip_domain(self.guard.conn, candidate_domain, run_id=run_id)
            if skip_domain:
                reusable = get_reusable_existing_lead_for_domain(self.guard.conn, candidate_domain)
                reusable_id = int(reusable.get("canonical_lead_id") or 0) if reusable else 0
                if reusable:
                    diagnostics.append(
                        {
                            "candidate_url": candidate.url,
                            "decision": "Existing record reused",
                            "reason": reusable["reuse_reason"],
                            **reusable,
                        }
                    )
                    if reusable_id and self._lead_is_sales_action_ready(reusable_id, run_id, target):
                        sales_action_ready_ids.add(reusable_id)
                    log_activity(
                        self.guard.conn,
                        "candidate_domain_reused_existing_lead",
                        reusable["reuse_reason"],
                        source="global_lead_hunter",
                        lead_id=reusable.get("canonical_lead_id"),
                        metadata={"url": candidate.url, "normalized_url": candidate.normalized_url, "run_id": run_id},
                    )
                else:
                    diagnostics.append(
                        {
                            "candidate_url": candidate.url,
                            "decision": "skipped",
                            "result_status": "skipped_internal_only",
                            "reason": "recently_processed_no_saved_record",
                            "internal_skip_reason": skip_reason,
                        }
                    )
                    log_activity(
                        self.guard.conn,
                        "candidate_domain_skipped",
                        skip_reason,
                        source="global_lead_hunter",
                        metadata={"url": candidate.url, "normalized_url": candidate.normalized_url, "run_id": run_id},
                    )
                continue
            if time.monotonic() - started_at > max_runtime_seconds:
                log_activity(
                    self.guard.conn,
                    "global_lead_hunter_timeout",
                    "Research stopped after the configured runtime limit and returned partial results.",
                    source="global_lead_hunter",
                    metadata={
                        "max_runtime_seconds": max_runtime_seconds,
                        "processed_candidates": len(diagnostics),
                        "saved_count": len(lead_ids),
                        "rejected_count": len(rejected_ids),
                    },
                )
                diagnostics.append(
                    {
                        "candidate_url": "",
                        "decision": "stopped",
                        "reason": f"Runtime limit reached after {max_runtime_seconds} seconds. Partial results returned.",
                    }
                )
                break
            verification = self.verifier.verify(candidate, target, confirmed=confirmed)
            contact = ContactDiscoveryResult()
            validation = ValidationResult(validation_status="rejected", validation_notes="Verification failed.")
            quality = QualityDecision(passed=False, reasons=[verification.rejection_reason or "Verification failed."])

            if not verification.rejected and verification.confidence_score >= 60:
                contact = self.contact_discovery.discover(
                    verification.official_website or candidate.normalized_url or candidate.url,
                    target,
                    company_name=verification.company_name or candidate.title,
                    homepage_html=verification.html,
                    confirmed=confirmed,
                    run_secondary_search=target.research_depth.lower() == "deep",
                )
                if (
                    (not contact.best_contact_path or contact.best_contact_path_quality == "weak")
                    and verification.confidence_score >= 80
                    and verification.real_estate_relevance_score >= 80
                ):
                    retry_contact = self.contact_discovery.retry_missing_contact(
                        verification.official_website or candidate.normalized_url or candidate.url,
                        target,
                        homepage_html=verification.html,
                        confirmed=confirmed,
                    )
                    contact = retry_contact if retry_contact.best_contact_path else contact
                validation = self.validator.validate(verification, contact, target, source_url=candidate.url)
                quality = self.quality_filter.decide(
                    verification,
                    contact,
                    validation,
                    target,
                    is_duplicate=False,
                )

            lead_id, is_duplicate = self._save_lead(
                target=target,
                candidate=candidate,
                verification=verification,
                contact=contact,
                validation=validation,
                quality=quality,
            )
            record_contact_email_verification(self.guard.conn, lead_id, contact)
            assign_lead_to_run(self.guard.conn, lead_id, run_id)
            if is_duplicate:
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "not_duplicate": True,
                        "export_quality_notes": "Duplicate candidate merged into the existing lead record.",
                    },
                )

            if not verification.rejected and target.research_depth.lower() == "deep":
                audit = self._audit_lead(lead_id, verification, target, confirmed)
                if audit:
                    update_lead_fields(
                        self.guard.conn,
                        lead_id,
                        {
                            "website_audit_summary": audit.summary,
                            "lead_capture_gap": audit.lead_capture_gap,
                        },
                    )

            if not verification.rejected:
                try:
                    self.decision_maker.research_lead(lead_id, confirmed=confirmed)
                except Exception as exc:
                    update_lead_fields(
                        self.guard.conn,
                        lead_id,
                        {
                            "decision_maker_contact_status": "not_found_from_compliant_public_sources",
                            "decision_maker_notes": f"Decision-maker research skipped or failed: {exc}",
                        },
                    )
                try:
                    self.social_enrichment.enrich_lead(
                        lead_id,
                        confirmed=confirmed,
                        use_search=target.research_depth.lower() == "deep",
                    )
                except Exception as exc:
                    log_activity(
                        self.guard.conn,
                        "social_enrichment_error",
                        f"Social enrichment failed: {exc}",
                        source="global_lead_hunter",
                        lead_id=lead_id,
                    )
                try:
                    self.pitcher.generate_for_lead(lead_id)
                    from app.agents.qualification_agent import QualificationAgent

                    QualificationAgent(self.guard).score_lead(lead_id)
                except Exception as exc:
                    log_activity(
                        self.guard.conn,
                        "lead_scoring_or_pitch_error",
                        f"Scoring/pitch generation failed: {exc}",
                        source="global_lead_hunter",
                        lead_id=lead_id,
                    )
                try:
                    self.account_intelligence.generate_for_lead(lead_id, html=verification.html)
                except Exception as exc:
                    log_activity(
                        self.guard.conn,
                        "account_intelligence_error",
                        f"Account intelligence generation failed: {exc}",
                        source="global_lead_hunter",
                        lead_id=lead_id,
                    )

            existing_after_merge = get_lead(self.guard.conn, lead_id) or {}
            existing_status = existing_after_merge.get("status")
            if is_duplicate and _lead_is_blocked_by_user(existing_after_merge):
                final_status = existing_status
                quality.reasons = [existing_after_merge.get("merge_notes") or "Improved duplicate data found, but manual block preserved."]
            elif (
                is_duplicate
                and quality.passed
                and existing_status in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value, LeadStatus.RESEARCHED.value}
                and existing_after_merge.get("export_quality_status") == "candidate"
                and existing_after_merge.get("rejection_type") in {None, ""}
            ):
                final_status = existing_status
                quality.reasons = [
                    existing_after_merge.get("merge_notes")
                    or "Duplicate candidate improved canonical lead. Status upgraded to needs_review."
                ]
            else:
                tier = existing_after_merge.get("lead_tier")
                if quality.passed and tier in {
                    "Tier 1: Contact immediately",
                    "Tier 2: Good lead, review manually",
                }:
                    final_status = LeadStatus.NEEDS_REVIEW.value
                elif quality.passed and tier == "Tier 3: Save for later":
                    final_status = LeadStatus.RESEARCHED.value
                    quality.reasons.append("Saved for later because ICP/tier did not meet the main review threshold.")
                elif quality.passed and not tier:
                    final_status = LeadStatus.NEEDS_REVIEW.value
                    quality.reasons.append("Account intelligence tier was unavailable; manual review required.")
                else:
                    final_status = LeadStatus.REJECTED.value
                    if tier:
                        quality.reasons.append(f"Account intelligence tier: {tier}.")
                if is_duplicate and quality.passed and existing_after_merge.get("merge_notes"):
                    quality.reasons = [existing_after_merge["merge_notes"]]
            if (
                final_status == LeadStatus.REJECTED.value
                and verification.manual_review_recommended
                and not _lead_is_blocked_by_user(existing_after_merge)
            ):
                final_status = LeadStatus.NEEDS_REVIEW.value
                blocked_reason = verification.rejection_reason or "Website blocked automated access; manual review recommended."
                quality.reasons = [blocked_reason]
                update_lead_fields(
                    self.guard.conn,
                    lead_id,
                    {
                        "needs_manual_review": True,
                        "manual_review_reason": blocked_reason,
                        "manual_review_status": "needs_manual_review",
                    },
                )
            quality.reasons = _sanitize_decision_reasons(final_status, quality.reasons, existing_after_merge)
            update_lead_status(
                self.guard.conn,
                lead_id,
                final_status,
                review_notes="; ".join(quality.reasons),
            )
            update_lead_fields(
                self.guard.conn,
                lead_id,
                {
                    "export_quality_status": "candidate" if quality.passed and final_status != LeadStatus.REJECTED.value else "rejected",
                    "export_quality_notes": "; ".join(quality.reasons),
                },
            )

            if final_status == LeadStatus.REJECTED.value:
                rejected_ids.append(lead_id)
            else:
                lead_ids.append(lead_id)
                accepted_count += 1
                if self._lead_is_sales_action_ready(lead_id, run_id, target):
                    sales_action_ready_ids.add(lead_id)
            mark_domain_visited(
                self.guard.conn,
                verification.official_website or candidate.normalized_url or candidate.url,
                run_id=run_id,
                lead_id=lead_id,
                last_status=final_status,
                is_rejected_source=final_status == LeadStatus.REJECTED.value,
                rejection_reason="; ".join(quality.reasons) if final_status == LeadStatus.REJECTED.value else None,
                cooldown_type=(
                    "manual_block_cooldown"
                    if _lead_is_blocked_by_user(get_lead(self.guard.conn, lead_id) or {})
                    else ("complete_lead_cooldown" if final_status != LeadStatus.REJECTED.value else None)
                ),
                last_quality_status="complete" if final_status != LeadStatus.REJECTED.value else "rejected",
            )

            diagnostics.append(
                {
                    "candidate_url": candidate.url,
                    "official_website": verification.official_website,
                    "company_name": verification.company_name,
                    "official_website_confidence_score": verification.confidence_score,
                    "real_estate_relevance_score": verification.real_estate_relevance_score,
                    "validation_status": validation.validation_status,
                    "best_contact_path": contact.best_contact_path,
                    "best_contact_path_type": contact.best_contact_path_type,
                    "best_contact_path_quality": contact.best_contact_path_quality,
                    "contact_path": contact.contact_path,
                    "contact_path_type": contact.contact_path_type,
                    "contact_path_quality": contact.contact_path_quality,
                    "is_duplicate": is_duplicate,
                    "decision": final_status,
                    "reason": "; ".join(quality.reasons),
                }
            )
            log_activity(
                self.guard.conn,
                "global_lead_hunter_decision",
                f"Lead candidate marked {final_status}.",
                source="global_lead_hunter",
                lead_id=lead_id,
                metadata=diagnostics[-1],
            )

        complete_research_run(
            self.guard.conn,
            run_id,
            status="completed",
            total_candidates_found=len(candidates),
            total_new_leads=len(lead_ids) + len(rejected_ids),
            total_duplicates=sum(1 for item in diagnostics if item.get("is_duplicate")),
            total_rejected=len(rejected_ids),
            total_needs_review=len(lead_ids),
            total_verified=len(lead_ids),
        )
        result = GlobalLeadHunterResult(
            run_id=run_id,
            planned_queries=planned_queries,
            candidate_count=len(candidates),
            saved_count=len(lead_ids),
            rejected_count=len(rejected_ids),
            lead_ids=lead_ids,
            rejected_lead_ids=rejected_ids,
            diagnostics=diagnostics,
        )
        payload = result.model_dump() if hasattr(result, "model_dump") else result.dict()
        payload["sales_action_ready_count"] = len(sales_action_ready_ids)
        payload["accepted_record_count"] = accepted_count
        return payload

    def _lead_is_sales_action_ready(self, lead_id: int, run_id: int, target: ResearchTarget) -> bool:
        try:
            records = get_full_lead_records(self.guard.conn, lead_ids=[lead_id])
            if not records:
                return False
            ok, reason = self._record_sales_action_readiness(records[0], run_id, target)
            if not ok:
                log_activity(
                    self.guard.conn,
                    "sales_action_target_candidate_blocked",
                    reason,
                    source="global_lead_hunter",
                    lead_id=lead_id,
                    metadata={"run_id": run_id},
                )
                return False
            return True
        except Exception as exc:
            log_activity(
                self.guard.conn,
                "sales_action_target_candidate_check_failed",
                f"Sales Action readiness check failed: {exc}",
                source="global_lead_hunter",
                lead_id=lead_id,
                metadata={"run_id": run_id},
            )
            return False

    def _record_sales_action_readiness(
        self,
        record: Dict,
        run_id: int,
        target: ResearchTarget,
    ) -> tuple[bool, str]:
        run_context = {
            "run_id": run_id,
            "country": target.country,
            "city": target.city,
            "area": target.area,
            "target_type": target.target_type,
        }
        ok, reason = ExportAgent(self.guard)._passes_final_export_quality_check(record, run_context=run_context)
        if not ok:
            return False, reason
        block_reason = sales_action_block_reason(record)
        if block_reason:
            return False, block_reason
        return True, "Existing saved record reused. Reprocessing skipped to save budget and runtime."

    def _fresh_canonical_sales_action_decision(
        self,
        domain_or_url: str,
        run_id: int,
        target: ResearchTarget,
    ) -> tuple[str, Dict | None, str]:
        domain = normalize_domain(domain_or_url)
        if not domain:
            return "", None, ""
        record = self._latest_canonical_record_for_domain(domain)
        if not record:
            return "", None, ""
        lead = record.get("lead") or {}
        if not self._lead_was_checked_recently(lead):
            return "", None, ""
        ok, reason = self._record_sales_action_readiness(record, run_id, target)
        if ok:
            return "reuse", record, reason
        lowered = reason.lower()
        stable_blockers = [
            "no valid/confident company name",
            "target match needs review",
            "not a fit",
            "untrusted",
            "do-not-contact",
            "duplicate",
            "archived",
            "rejected",
        ]
        if any(token in lowered for token in stable_blockers):
            return "skip", record, f"Fresh saved record is not Sales Action-ready: {reason}"
        return "", None, ""

    def _latest_canonical_record_for_domain(self, domain: str) -> Dict | None:
        row = self.guard.conn.execute(
            """
            SELECT id
            FROM leads
            WHERE normalized_domain = ?
              AND (is_duplicate_of IS NULL OR is_duplicate_of = '')
            ORDER BY updated_at DESC, id DESC
            LIMIT 1
            """,
            (domain,),
        ).fetchone()
        if not row:
            return None
        records = get_full_lead_records(self.guard.conn, lead_ids=[int(row["id"])])
        return records[0] if records else None

    def _lead_was_checked_recently(self, lead: Dict, *, hours: int = 24) -> bool:
        checked_at = self._parsed_lead_timestamp(lead)
        if not checked_at:
            return False
        return datetime.now(timezone.utc) - checked_at <= timedelta(hours=hours)

    def _parsed_lead_timestamp(self, lead: Dict) -> datetime | None:
        for key in ["last_researched_at", "updated_at", "created_at"]:
            raw = str(lead.get(key) or "").strip()
            if not raw:
                continue
            try:
                value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
        return None

    def _seed_candidates(self, target: ResearchTarget) -> List[CandidateURL]:
        connector = SmartWebSearchConnector(self.guard.conn)
        seeds = connector.seed_candidates(
            city=target.city,
            country=target.country,
            category=target.niche,
            max_candidates=max(1, target.max_leads),
        )
        candidates = [
            CandidateURL(
                title=seed.business_name or "",
                url=seed.website or "",
                snippet=seed.notes or "",
                query="VERIFIED_SEED_FALLBACK",
                provider="verified_seed_fallback",
                normalized_url=seed.website,
            )
            for seed in seeds
            if seed.website
        ]
        log_activity(
            self.guard.conn,
            "verified_seed_fallback",
            f"Used {len(candidates)} verified seed candidates because public search returned no parseable URLs.",
            source="global_lead_hunter",
            metadata={"city": target.city, "country": target.country, "niche": target.niche},
        )
        return candidates

    def _save_lead(
        self,
        target: ResearchTarget,
        candidate: CandidateURL,
        verification: OfficialWebsiteVerification,
        contact: ContactDiscoveryResult,
        validation: ValidationResult,
        quality: QualityDecision,
    ) -> tuple[int, bool]:
        website = verification.official_website or candidate.normalized_url or candidate.url
        company_name = verification.company_name or candidate.title or website
        clean_name = verification.clean_company_name or company_name
        status = LeadStatus.NEEDS_REVIEW if quality.passed else LeadStatus.REJECTED
        source_urls = [url for url in [candidate.url, website, *contact.source_urls] if url]
        contact_review_note = build_contact_review_note(
            {
                "official_website": website,
                "website": website,
                "business_entity_type": verification.business_entity_type,
                "best_contact_path_type": contact.best_contact_path_type,
                "public_email": contact.public_email,
                "public_phone": contact.public_phone,
                "phone_source_url": contact.phone_source_url,
                "best_contact_source_url": contact.best_contact_source_url,
            }
        )
        lead = LeadCreate(
            business_name=clean_name or company_name,
            company_name=company_name,
            clean_company_name=clean_name,
            raw_company_title=verification.raw_company_title or verification.title,
            category=target.niche,
            business_category=target.niche,
            target_type=target.target_type,
            business_entity_type=verification.business_entity_type,
            target_match_status=verification.target_match_status,
            contact_review_note=contact_review_note,
            website=website,
            official_website=website,
            official_website_confidence_score=verification.confidence_score,
            company_name_confidence_score=verification.company_name_confidence_score,
            location=target.country,
            country=target.country,
            state_region=target.state_region,
            city=target.city,
            area=target.area,
            contact_page_url=contact.contact_form_url,
            contact_form_url=contact.contact_form_url,
            public_phone=contact.public_phone,
            phone_status=contact.phone_status,
            phone_source_url=contact.phone_source_url,
            phone_confidence_score=contact.phone_confidence_score,
            public_email=contact.public_email,
            email_status=contact.email_status,
            email_contact_intent=contact.email_contact_intent,
            email_source_url=contact.email_source_url,
            email_confidence_score=contact.email_confidence_score,
            email_verification_status=contact.email_verification_status,
            email_verification_checked_at=contact.email_verification_checked_at,
            email_verification_notes=contact.email_verification_notes,
            email_verification_mx_host=contact.email_verification_mx_host,
            email_verification_smtp_code=contact.email_verification_smtp_code,
            whatsapp_link=contact.whatsapp_url,
            whatsapp_url=contact.whatsapp_url,
            whatsapp_source_url=contact.whatsapp_source_url,
            inquiry_form_url=contact.inquiry_form_url,
            crm_form_url=contact.crm_form_url,
            company_linkedin_url=contact.company_linkedin_url,
            facebook_url=contact.facebook_url,
            instagram_url=contact.instagram_url,
            social_links={
                key: value
                for key, value in {
                    "linkedin_company": contact.company_linkedin_url,
                    "facebook": contact.facebook_url,
                    "instagram": contact.instagram_url,
                }.items()
                if value
            },
            source_url=candidate.url,
            source_urls=source_urls,
            source_name="global_lead_hunter",
            notes="; ".join(verification.reasons + contact.notes + quality.reasons),
            status=status,
            validation_sources=validation.validation_sources,
            validation_sources_count=validation.validation_sources_count,
            validation_status=validation.validation_status,
            validation_notes=validation.validation_notes,
            confidence_score=validation.confidence_score,
            real_estate_relevance_score=verification.real_estate_relevance_score,
            best_contact_path=contact.best_contact_path,
            best_contact_path_type=contact.best_contact_path_type,
            best_contact_path_quality=contact.best_contact_path_quality,
            best_contact_source_url=contact.best_contact_source_url,
            contact_path=contact.contact_path,
            contact_path_type=contact.contact_path_type,
            contact_path_quality=contact.contact_path_quality,
            has_valid_website=verification.has_valid_website,
            has_contact_path=bool(contact.best_contact_path and contact.best_contact_path_quality in {"strong", "medium"}),
            location_match=verification.location_match,
            not_duplicate=True,
            not_aggregator_only=not verification.aggregator_only,
            high_ticket_mode=target.high_ticket_mode,
            research_depth=target.research_depth,
            export_quality_status="candidate" if quality.passed else "rejected",
            export_quality_notes="; ".join(quality.reasons),
        )
        lead_id, is_duplicate = insert_or_update_lead(self.guard.conn, lead)
        return lead_id, is_duplicate

    def _audit_lead(
        self,
        lead_id: int,
        verification: OfficialWebsiteVerification,
        target: ResearchTarget,
        confirmed: bool,
    ) -> WebsiteAuditResult | None:
        lead = get_lead(self.guard.conn, lead_id)
        if not lead or not lead.get("website"):
            return None
        service = WebsiteAuditService(self.guard, browser_mode=target.browser_mode)
        audit = service.audit(lead["website"], confirmed=confirmed)
        save_audit(self.guard.conn, lead_id, audit)
        return audit
