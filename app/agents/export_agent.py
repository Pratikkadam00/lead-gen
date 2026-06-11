from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Optional, Sequence

from app.core.database import (
    create_export_record,
    get_full_lead_records,
    get_leads_for_export,
    get_latest_research_run,
    get_research_run,
    record_lead_export,
)
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.lead import LeadStatus
from app.services.export_service import (
    ExportService,
    automation_pain_signal,
    company_identity_needs_review,
    sales_action_block_reason,
    selected_email_supports_outreach,
    selected_contact_trust_level,
    selected_contact_trust_reason,
)
from app.core.config import STRICT_TARGET_MATCH
from app.services.lead_validation_service import (
    classify_business_entity_type,
    classify_target_match_status,
    institutional_rejection_reason,
)
from app.services.ceo_report_service import CeoReportService
from app.services.lead_validation_service import has_valid_contact_path, is_valid_company_for_export
from app.services.run_visibility_service import build_run_export_filename


class ExportAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.service = ExportService()
        self.ceo_report_service = CeoReportService()
        self.last_export_summary: dict = {}

    def export_simple_sales(
        self,
        export_format: str = "csv",
        *,
        export_scope: str = "current_run_only",
        selected_run_id: int | None = None,
        selected_lead_ids: Optional[Iterable[int]] = None,
        allow_reexport: bool = False,
        only_not_contacted: bool = False,
        filename: str | None = None,
    ) -> Path:
        records, skipped = self._qualified_records_for_export(
            export_scope=export_scope,
            selected_run_id=selected_run_id,
            selected_lead_ids=selected_lead_ids,
            allow_reexport=allow_reexport,
            only_not_contacted=only_not_contacted,
        )
        lead_ids = [int(record["lead"]["id"]) for record in records]
        explicit_records = get_full_lead_records(self.guard.conn, lead_ids=lead_ids)
        run = self._run_for_export(selected_run_id, explicit_records)
        run_id = int(run.get("run_id") or 0) if run else selected_run_id
        date_str = self._date_stamp()
        base = filename or build_run_export_filename("simple_sales_export", run, run_id, date_str)
        report_meta = self._report_meta(
            "Simple Sales Export",
            run,
            export_scope,
            explicit_records,
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in explicit_records
            ),
        )
        path = self.service.export_simple_sales(
            explicit_records,
            export_format=export_format,
            filename=base,
            report_meta=report_meta,
        )
        export_id = self._record_export(
            export_format,
            path,
            explicit_records,
            export_name=base,
            run_id=run_id,
            export_scope=export_scope,
        )
        self._mark_records_exported(explicit_records, export_id)
        self._set_export_summary(explicit_records, skipped, export_scope)
        return path

    def export_sales_action(
        self,
        export_format: str = "csv",
        *,
        export_scope: str = "current_run_only",
        selected_run_id: int | None = None,
        selected_lead_ids: Optional[Iterable[int]] = None,
        allow_reexport: bool = False,
        only_not_contacted: bool = False,
        filename: str | None = None,
    ) -> Path:
        records, skipped = self._qualified_records_for_export(
            export_scope=export_scope,
            selected_run_id=selected_run_id,
            selected_lead_ids=selected_lead_ids,
            allow_reexport=allow_reexport,
            only_not_contacted=only_not_contacted,
            enforce_sales_action_rules=True,
        )
        lead_ids = [int(record["lead"]["id"]) for record in records]
        explicit_records = get_full_lead_records(self.guard.conn, lead_ids=lead_ids)
        run = self._run_for_export(selected_run_id, explicit_records)
        run_id = int(run.get("run_id") or 0) if run else selected_run_id
        date_str = self._date_stamp()
        base = filename or build_run_export_filename("sales_action_export", run, run_id, date_str)
        report_meta = self._report_meta(
            "Action Records Export",
            run,
            export_scope,
            explicit_records,
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in explicit_records
            ),
        )
        path = self.service.export_sales_action(
            explicit_records,
            export_format=export_format,
            filename=base,
            report_meta=report_meta,
        )
        export_id = self._record_export(
            export_format,
            path,
            explicit_records,
            export_name=base,
            run_id=run_id,
            export_scope=export_scope,
        )
        self._mark_records_exported(explicit_records, export_id)
        self._set_export_summary(explicit_records, skipped, export_scope)
        return path

    def export_internal_research(
        self,
        *,
        export_scope: str = "current_run_only",
        selected_run_id: int | None = None,
        selected_lead_ids: Optional[Iterable[int]] = None,
        allow_reexport: bool = False,
        only_not_contacted: bool = False,
        filename: str | None = None,
    ) -> Path:
        records, skipped = self._qualified_records_for_export(
            export_scope=export_scope,
            selected_run_id=selected_run_id,
            selected_lead_ids=selected_lead_ids,
            allow_reexport=allow_reexport,
            only_not_contacted=only_not_contacted,
        )
        lead_ids = [int(record["lead"]["id"]) for record in records]
        explicit_records = get_full_lead_records(self.guard.conn, lead_ids=lead_ids)
        run = self._run_for_export(selected_run_id, explicit_records)
        run_id = int(run.get("run_id") or 0) if run else selected_run_id
        base = filename or build_run_export_filename("internal_research_export", run, run_id, self._date_stamp())
        path = self.service.export_internal_research(explicit_records, filename=base)
        export_id = self._record_export(
            "csv",
            path,
            explicit_records,
            export_name=base,
            run_id=run_id,
            export_scope=export_scope,
        )
        self._mark_records_exported(explicit_records, export_id)
        self._set_export_summary(explicit_records, skipped, export_scope)
        return path

    def export_approved(
        self, export_format: str, lead_ids: Optional[Iterable[int]] = None, filename: str | None = None
    ) -> Path:
        return self.export_by_scope(
            export_format=export_format,
            statuses=[LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value],
            lead_ids=lead_ids,
            filename=filename or "approved_leads",
            mark_exported=True,
            enforce_quality=True,
        )

    def export_needs_manual_review(
        self, export_format: str = "csv", lead_ids: Optional[Iterable[int]] = None, filename: str | None = None
    ) -> Path:
        return self.export_by_scope(
            export_format=export_format,
            statuses=[LeadStatus.NEEDS_REVIEW.value],
            lead_ids=lead_ids,
            filename=filename or "needs_manual_review",
            mark_exported=False,
            enforce_quality=False,
        )

    def export_rejected(
        self, export_format: str, lead_ids: Optional[Iterable[int]] = None, filename: str | None = None
    ) -> Path:
        return self.export_by_scope(
            export_format=export_format,
            statuses=[LeadStatus.REJECTED.value],
            lead_ids=lead_ids,
            filename=filename or "rejected_leads",
            mark_exported=False,
            enforce_quality=False,
        )

    def export_tier_1(self, export_format: str = "csv", filename: str | None = None) -> Path:
        return self.export_by_tier(
            tier="Tier 1: Contact immediately",
            export_format=export_format,
            filename=filename or "tier_1_leads",
        )

    def export_tier_2(self, export_format: str = "csv", filename: str | None = None) -> Path:
        return self.export_by_tier(
            tier="Tier 2: Good lead, review manually",
            export_format=export_format,
            filename=filename or "tier_2_leads",
        )

    def export_by_tier(self, tier: str, export_format: str = "csv", filename: str | None = None) -> Path:
        records = [
            record
            for record in get_full_lead_records(self.guard.conn)
            if record.get("lead", {}).get("lead_tier") == tier
            and record.get("lead", {}).get("status") != LeadStatus.REJECTED.value
        ]
        records = self._filter_default_run_scope(records)
        lead_ids = [int(record["lead"]["id"]) for record in records]
        run = self._export_run_context(records)
        path = self.service.export(records, export_format=export_format, filename=filename)
        create_export_record(
            self.guard.conn,
            export_format,
            str(path),
            len(records),
            export_name=filename or f"{tier} export",
            run_id=run.get("run_id") if run else None,
            export_scope="current_run_only" if run else "all_approved_reexport",
            exported_lead_ids=lead_ids,
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in records
            ),
        )
        log_activity(
            self.guard.conn,
            "tier_export_created",
            f"Exported {len(records)} {tier} leads to {path.name}.",
            metadata={"format": export_format, "path": str(path), "tier": tier},
        )
        return path

    def export_ceo_report(self, filename: str | None = None, selected_run_id: int | None = None) -> Path:
        all_records = get_full_lead_records(self.guard.conn)
        records = (
            self._filter_run_scope(all_records, selected_run_id)
            if selected_run_id
            else self._filter_default_run_scope(all_records)
        )
        included_records = [
            record
            for record in records
            if record.get("lead", {}).get("lead_tier")
            in {"Tier 1: Contact immediately", "Tier 2: Good lead, review manually"}
            and record.get("lead", {}).get("status") != LeadStatus.REJECTED.value
        ]
        run = self._export_run_context(included_records)
        path = self.ceo_report_service.export(records, filename=filename)
        included = sum(
            1
            for record in records
            if record.get("lead", {}).get("lead_tier")
            in {"Tier 1: Contact immediately", "Tier 2: Good lead, review manually"}
            and record.get("lead", {}).get("status") != LeadStatus.REJECTED.value
        )
        create_export_record(
            self.guard.conn,
            "docx",
            str(path),
            included,
            export_name=filename or "CEO research report",
            run_id=run.get("run_id") if run else None,
            export_scope="current_run_only" if run else "all_approved_reexport",
            exported_lead_ids=[int(record["lead"]["id"]) for record in included_records],
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in included_records
            ),
        )
        log_activity(
            self.guard.conn,
            "ceo_report_created",
            f"Created CEO account intelligence report with {included} priority accounts.",
            metadata={"path": str(path), "included_priority_accounts": included},
        )
        return path

    def export_by_scope(
        self,
        export_format: str,
        statuses: Optional[Sequence[str]] = None,
        lead_ids: Optional[Iterable[int]] = None,
        filename: str | None = None,
        mark_exported: bool = False,
        enforce_quality: bool = False,
    ) -> Path:
        if statuses:
            records = []
            for status in statuses:
                records.extend(get_full_lead_records(self.guard.conn, status=status, lead_ids=lead_ids))
        else:
            records = get_full_lead_records(self.guard.conn, lead_ids=lead_ids)
        export_scope = "selected_leads_only" if lead_ids is not None else "all_approved_reexport"
        run = None
        if lead_ids is None and enforce_quality and mark_exported:
            run = get_latest_research_run(self.guard.conn, include_legacy=False)
            if run:
                run_id = int(run["run_id"])
                records = [
                    record
                    for record in records
                    if int(record.get("lead", {}).get("current_run_id") or 0) == run_id
                    or int(record.get("lead", {}).get("first_seen_run_id") or 0) == run_id
                    or int(record.get("lead", {}).get("last_seen_run_id") or 0) == run_id
                ]
                export_scope = "current_run_only"
        skipped = []
        if enforce_quality:
            quality_records = []
            for record in records:
                ok, reason = self._passes_final_export_quality_check(record)
                if ok:
                    quality_records.append(record)
                else:
                    skipped.append({"lead_id": record.get("lead", {}).get("id"), "reason": reason})
            records = quality_records
            if skipped:
                for item in skipped:
                    if item.get("lead_id"):
                        from app.core.database import update_lead_fields

                        update_lead_fields(
                            self.guard.conn,
                            int(item["lead_id"]),
                            {"export_quality_status": "blocked", "export_quality_notes": item["reason"]},
                        )
                log_activity(
                    self.guard.conn,
                    "export_quality_check",
                    f"Final export quality check skipped {len(skipped)} leads.",
                    metadata={"skipped": skipped},
                )
        exported_ids = [int(record["lead"]["id"]) for record in records]
        if run is None:
            run = self._export_run_context(records)
        path = self.service.export(records, export_format=export_format, filename=filename)
        export_id = create_export_record(
            self.guard.conn,
            export_format,
            str(path),
            len(records),
            export_name=filename or f"{export_format.upper()} export",
            run_id=run.get("run_id") if run else None,
            export_scope=export_scope,
            exported_lead_ids=exported_ids,
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in records
            ),
        )
        if mark_exported:
            for record in records:
                lead_id = int(record["lead"]["id"])
                record_lead_export(self.guard.conn, lead_id, export_id)
        log_activity(
            self.guard.conn,
            "export_created",
            f"Exported {len(records)} leads to {path.name}.",
            metadata={
                "format": export_format,
                "path": str(path),
                "statuses": list(statuses or []),
                "quality_enforced": enforce_quality,
                "skipped": skipped,
            },
        )
        return path

    def _export_run_context(self, records: Sequence[dict]) -> dict | None:
        run_ids = [
            int(record.get("lead", {}).get("current_run_id") or record.get("lead", {}).get("last_seen_run_id") or 0)
            for record in records
        ]
        run_ids = [run_id for run_id in run_ids if run_id]
        if not run_ids:
            return get_latest_research_run(self.guard.conn, include_legacy=False)
        latest = max(run_ids)
        run = get_latest_research_run(self.guard.conn, include_legacy=True)
        if run and int(run.get("run_id") or 0) == latest:
            return run
        return {"run_id": latest}

    def _filter_default_run_scope(self, records: Sequence[dict]) -> list[dict]:
        run = get_latest_research_run(self.guard.conn, include_legacy=False)
        if not run:
            return list(records)
        return self._filter_run_scope(records, int(run["run_id"]))

    def _filter_run_scope(self, records: Sequence[dict], run_id: int) -> list[dict]:
        return [
            record
            for record in records
            if int(record.get("lead", {}).get("current_run_id") or 0) == run_id
            or int(record.get("lead", {}).get("first_seen_run_id") or 0) == run_id
            or int(record.get("lead", {}).get("last_seen_run_id") or 0) == run_id
        ]

    def _qualified_records_for_export(
        self,
        *,
        export_scope: str,
        selected_run_id: int | None,
        selected_lead_ids: Optional[Iterable[int]],
        allow_reexport: bool,
        only_not_contacted: bool = False,
        enforce_sales_action_rules: bool = False,
        log_skips: bool = True,
    ) -> tuple[list[dict], list[dict]]:
        candidates = get_leads_for_export(
            self.guard.conn,
            export_scope=export_scope,
            selected_run_id=selected_run_id,
            selected_lead_ids=selected_lead_ids,
            allow_reexport=allow_reexport,
            only_not_contacted=only_not_contacted,
        )
        selected_ids = [int(record["lead"]["id"]) for record in candidates]
        explicit_records = get_full_lead_records(self.guard.conn, lead_ids=selected_ids)
        run_context = self._run_for_export(selected_run_id, explicit_records) if export_scope == "current_run_only" else None
        qualified: list[dict] = []
        skipped: list[dict] = []
        for record in explicit_records:
            ok, reason = self._passes_final_export_quality_check(record, run_context=run_context)
            if ok and enforce_sales_action_rules:
                reason = sales_action_block_reason(record)
                ok = not bool(reason)
            if ok:
                qualified.append(record)
            else:
                skipped.append({"lead_id": record.get("lead", {}).get("id"), "reason": reason})
        if log_skips:
            self._log_export_skips(skipped)
        return qualified, skipped

    def _record_export(
        self,
        export_format: str,
        path: Path,
        records: Sequence[dict],
        *,
        export_name: str,
        run_id: int | None,
        export_scope: str,
    ) -> int:
        lead_ids = [int(record["lead"]["id"]) for record in records]
        export_id = create_export_record(
            self.guard.conn,
            export_format,
            str(path),
            len(records),
            export_name=export_name,
            run_id=run_id,
            export_scope=export_scope,
            exported_lead_ids=lead_ids,
            includes_previously_exported=any(
                record.get("lead", {}).get("export_status") == "exported" for record in records
            ),
        )
        log_activity(
            self.guard.conn,
            "export_created",
            f"Exported {len(records)} leads to {path.name}.",
            metadata={"format": export_format, "path": str(path), "scope": export_scope},
        )
        return export_id

    def _mark_records_exported(self, records: Sequence[dict], export_id: int) -> None:
        for record in records:
            record_lead_export(self.guard.conn, int(record["lead"]["id"]), export_id)

    def _run_for_export(self, selected_run_id: int | None, records: Sequence[dict]) -> dict | None:
        if selected_run_id:
            return get_research_run(self.guard.conn, selected_run_id) or {"run_id": selected_run_id}
        return self._export_run_context(records)

    def _report_meta(
        self,
        report_name: str,
        run: dict | None,
        export_scope: str,
        records: Sequence[dict],
        *,
        includes_previously_exported: bool,
    ) -> dict[str, str]:
        run = run or {}
        location = " / ".join(
            str(run.get(key) or "")
            for key in ["country", "city", "niche"]
            if str(run.get(key) or "").strip()
        )
        return {
            "Report Name": report_name,
            "Run ID": str(run.get("run_id") or ""),
            "Country/City/Niche": location,
            "Export Scope": export_scope,
            "Includes Previously Exported Leads": "Yes" if includes_previously_exported else "No",
            "Total Leads Exported": str(len(records)),
            "Generated At": self._generated_at(),
        }

    def _set_export_summary(self, records: Sequence[dict], skipped: Sequence[dict], export_scope: str) -> None:
        skipped_reasons = [str(item.get("reason") or "").lower() for item in skipped]
        self.last_export_summary = {
            "export_scope": export_scope,
            "exported": len(records),
            "skipped_quality_failed": len(skipped),
            "skipped_already_exported_or_old_run": 0,
            "skipped_already_exported": 0,
            "skipped_old_run": 0,
            "skipped_wrong_market": sum("selected run market" in reason for reason in skipped_reasons),
            "skipped_bad_contact": sum("contact is untrusted" in reason or "email domain" in reason for reason in skipped_reasons),
        }

    def _log_export_skips(self, skipped: Sequence[dict]) -> None:
        if not skipped:
            return
        from app.core.database import update_lead_fields

        for item in skipped:
            if item.get("lead_id"):
                update_lead_fields(
                    self.guard.conn,
                    int(item["lead_id"]),
                    {"export_quality_status": "blocked", "export_quality_notes": item["reason"]},
                )
        log_activity(
            self.guard.conn,
            "export_quality_check",
            f"Final export quality check skipped {len(skipped)} leads.",
            metadata={"skipped": list(skipped)},
        )

    def _date_stamp(self) -> str:
        from datetime import datetime

        return datetime.now().strftime("%Y-%m-%d")

    def _generated_at(self) -> str:
        from datetime import datetime

        return datetime.now().replace(microsecond=0).isoformat()

    def _passes_final_export_quality_check(self, record: dict, run_context: dict | None = None) -> tuple[bool, str]:
        lead = record.get("lead", {})
        audit = record.get("audit", {})
        pitch = dict(record.get("pitch") or {})
        if record.get("triggers") and "_triggers" not in pitch:
            pitch["_triggers"] = record.get("triggers")
        if lead.get("status") == LeadStatus.REJECTED.value:
            return False, "Lead is rejected."
        if lead.get("rejection_type") in {"manual_rejected", "system_rejected", "do_not_export", "duplicate_merged"}:
            return False, f"Lead has rejection type {lead.get('rejection_type')}."
        if lead.get("export_status") == "do_not_export":
            return False, "Lead is marked do_not_export."
        if lead.get("is_archived") in {True, 1, "1", "true", "yes"}:
            return False, "Lead is archived."
        if lead.get("is_duplicate_of"):
            return False, "Lead is a duplicate child row."
        if lead.get("status") not in {LeadStatus.NEEDS_REVIEW.value, LeadStatus.APPROVED.value}:
            return False, "Lead is not needs_review or approved for the main export."
        institution_reason = institutional_rejection_reason(
            str(lead.get("official_website") or lead.get("website") or ""),
            title=str(lead.get("raw_company_title") or lead.get("clean_company_name") or lead.get("company_name") or ""),
            snippet=" ".join(
                str(lead.get(key) or "")
                for key in ["business_category", "category", "account_brief", "safe_summary", "rejection_reason"]
            ),
        )
        if institution_reason:
            return False, institution_reason
        stored_entity_type = str(lead.get("business_entity_type") or "").strip()
        calculated_entity_type = classify_business_entity_type(
            url=str(lead.get("official_website") or lead.get("website") or ""),
            title=str(lead.get("raw_company_title") or lead.get("company_name") or lead.get("business_name") or ""),
            html="",
            business_category=str(lead.get("business_category") or lead.get("category") or ""),
            target_type=str(lead.get("target_type") or ""),
            company_name=str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or ""),
        )
        entity_type = (
            calculated_entity_type
            if (
                stored_entity_type in {"", "Unknown / needs review", "Real estate company - needs review"}
                or (stored_entity_type == "Premium brokerage" and calculated_entity_type == "Real estate developer")
            )
            and calculated_entity_type != "Unknown / needs review"
            else (stored_entity_type or calculated_entity_type)
        )
        stored_target_match = str(lead.get("target_match_status") or "").strip()
        calculated_target_match = classify_target_match_status(
            entity_type,
            lead.get("target_type") or lead.get("business_category") or lead.get("category"),
            STRICT_TARGET_MATCH,
        )
        target_match = (
            calculated_target_match
            if stored_target_match in {"", "Needs review"} and calculated_target_match != "Needs review"
            else (stored_target_match or calculated_target_match)
        )
        if target_match == "Not a fit":
            return False, "Lead target match is not a fit."
        manually_approved = (
            str(lead.get("status") or "").lower() == "approved"
            and str(lead.get("manual_review_status") or "").lower() == "approved"
        )
        if target_match == "Needs review" and not manually_approved:
            # A human approval IS the manual review this gate asks for.
            return False, "Lead target match needs review before sales export."
        if STRICT_TARGET_MATCH and target_match != "Exact fit" and not manually_approved:
            return False, "Strict target match allows only Exact fit leads."
        if run_context:
            ok_market, market_reason = self._passes_selected_market_guard(lead, run_context)
            if not ok_market:
                return False, market_reason
        effort_level = int(lead.get("effort_level_reached") or lead.get("research_effort_level_reached") or 0)
        processing_status = str(
            lead.get("processing_completion_status") or lead.get("research_completion_status") or ""
        ).lower()
        if effort_level and effort_level < 4:
            return False, "Lead did not reach enhanced review readiness."
        if processing_status in {"partial", "failed", "rejected_early", "skipped_low_quality", "skipped_duplicate"}:
            return False, "Lead processing is partial or skipped and needs manual review."
        if not is_valid_company_for_export(lead):
            return False, "Lead has no valid/confident company name."
        if company_identity_needs_review(lead):
            return False, "Lead company identity does not match the official website domain or title."
        if lead.get("validation_status") not in {"verified", "partially_verified"}:
            return False, "Lead is not verified or partially verified."
        if not (lead.get("official_website") or lead.get("website")):
            return False, "Lead has no official website."
        if int(lead.get("official_website_confidence_score") or 0) < 60:
            return False, "Official website confidence is below 60."
        if int(lead.get("real_estate_relevance_score") or 0) < 70:
            return False, "Real estate relevance is below 70."
        if lead.get("location_match") not in {True, 1, "1", "true", "yes"}:
            return False, "Lead does not match the target location."
        contact_quality = lead.get("best_contact_path_quality") or lead.get("contact_path_quality")
        if contact_quality == "weak":
            return False, "Lead has only a weak contact path."
        if not has_valid_contact_path(lead):
            return False, "Lead has no public contact path."
        trust_level = selected_contact_trust_level(lead)
        if trust_level == "untrusted":
            reason = selected_contact_trust_reason(lead)
            return False, "Lead contact is untrusted." + (f" {reason}" if reason else "")
        if lead.get("public_phone"):
            phone_status = str(lead.get("phone_status") or "").lower()
            phone_confidence = int(lead.get("phone_confidence_score") or 0)
            if phone_status in {"invalid", "rejected", "low_confidence"} or (phone_confidence and phone_confidence < 70):
                return False, "Lead has invalid phone data."
        if lead.get("decision_maker_name"):
            dm_confidence = int(lead.get("decision_maker_confidence_score") or lead.get("decision_maker_confidence") or 0)
            if dm_confidence < 70:
                return False, "Lead has invalid decision-maker data."
        flags = self._flag_list(lead.get("do_not_contact_flags"))
        if flags:
            return False, "Lead has do-not-contact flags: " + ", ".join(flags)
        if lead.get("lead_tier") and lead.get("lead_tier") not in {
            "Tier 1: Contact immediately",
            "Tier 2: Good lead, review manually",
        }:
            return False, "Lead tier is not strong enough for the main approved export."
        if lead.get("not_duplicate") not in {True, 1, "1", "true", "yes"}:
            return False, "Lead is marked duplicate."
        pain_signal = automation_pain_signal(lead, audit, pitch)
        if not pain_signal and not selected_email_supports_outreach(lead):
            return False, "Lead has no clear automation pain signal or usable same-domain email."
        pitch_angle = lead.get("pitch_angle") or pitch.get("suggested_pitch_angle")
        if not pitch_angle and not selected_email_supports_outreach(lead):
            return False, "Lead has no pitch angle."
        return True, "Passed final export quality check."

    def _passes_selected_market_guard(self, lead: dict, run: dict) -> tuple[bool, str]:
        run_country = self._normalize_market_value(run.get("country"))
        run_city = self._normalize_market_value(run.get("city") or run.get("area"))
        lead_country = self._normalize_market_value(lead.get("country") or lead.get("location"))
        lead_city = self._normalize_market_value(lead.get("city") or lead.get("area"))
        if run_country and lead_country and run_country != lead_country:
            return False, "Skipped because record location does not match selected run market."
        if run_city and lead_city and run_city != lead_city:
            return False, "Skipped because record location does not match selected run market."
        return True, ""

    def _normalize_market_value(self, value) -> str:
        text = str(value or "").strip().lower()
        aliases = {
            "uae": "united arab emirates",
            "u.a.e": "united arab emirates",
            "u.a.e.": "united arab emirates",
            "usa": "united states",
            "u.s.a": "united states",
            "u.s.a.": "united states",
            "us": "united states",
            "u.s.": "united states",
            "uk": "united kingdom",
            "u.k.": "united kingdom",
        }
        text = aliases.get(text, text)
        return re.sub(r"[^a-z0-9]+", "", text)

    def _flag_list(self, value) -> list[str]:
        if value in (None, "", [], {}):
            return []
        if isinstance(value, list):
            return [str(item) for item in value if str(item).strip()]
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return [str(item) for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
            return [value] if value.strip() and value.strip() != "[]" else []
        return [str(value)]
