from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List

from app.core.config import EXPORTS_DIR


TIER_1 = "Tier 1: Contact immediately"
TIER_2 = "Tier 2: Good lead, review manually"


class CeoReportService:
    """Creates a CEO-level account intelligence report from reviewed research records."""

    def __init__(self, export_dir: Path = EXPORTS_DIR):
        self.export_dir = export_dir
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def export(self, records: Iterable[Dict], filename: str | None = None) -> Path:
        try:
            from docx import Document
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.shared import Pt
        except ImportError as exc:
            raise RuntimeError("python-docx is required for CEO DOCX reports. Install requirements.txt.") from exc

        records = list(records)
        date_str = datetime.now().strftime("%Y-%m-%d")
        path = self.export_dir / (filename or f"ceo_research_report_{date_str}.docx")

        tier_1 = [record for record in records if self._tier(record) == TIER_1 and not self._is_rejected(record)]
        tier_2 = [record for record in records if self._tier(record) == TIER_2 and not self._is_rejected(record)]
        rejected = [record for record in records if self._is_rejected(record)]
        priority = sorted(tier_1 + tier_2, key=self._priority_key, reverse=True)[:10]

        doc = Document()
        title = doc.add_heading(f"High-Ticket Real Estate Leads - {date_str}", 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subtitle = doc.add_paragraph("CEO-level B2B account intelligence report. No outreach was sent by this system.")
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

        doc.add_heading("Executive Summary", level=1)
        summary = doc.add_table(rows=1, cols=2)
        summary.style = "Light Shading Accent 1"
        summary.rows[0].cells[0].text = "Metric"
        summary.rows[0].cells[1].text = "Count"
        for label, value in [
            ("Total leads researched", len(records)),
            ("Tier 1 leads", len(tier_1)),
            ("Tier 2 leads", len(tier_2)),
            ("Rejected leads", len(rejected)),
            ("Top priority accounts shown", len(priority)),
        ]:
            cells = summary.add_row().cells
            cells[0].text = label
            cells[1].text = str(value)

        if priority:
            doc.add_heading("Top 10 Priority Accounts", level=1)
            for index, record in enumerate(priority, start=1):
                lead = record.get("lead", {})
                doc.add_heading(f"{index}. {self._company_name(lead)}", level=2)
                doc.add_paragraph(f"Tier: {lead.get('lead_tier') or ''}")
                doc.add_paragraph(f"ICP fit: {lead.get('icp_fit_score') or ''} ({lead.get('icp_fit_grade') or ''})")
                doc.add_paragraph(f"Website: {lead.get('official_website') or lead.get('website') or ''}")
                doc.add_paragraph(
                    f"Contact path: {lead.get('best_contact_path') or lead.get('contact_path') or 'No compliant public contact path confirmed.'}"
                )
                doc.add_paragraph(f"Account brief: {lead.get('account_brief') or 'No account brief generated.'}")
                doc.add_paragraph(f"Pitch angle: {lead.get('pitch_angle') or ''}")
                doc.add_paragraph(f"Suggested message: {lead.get('first_outreach_message') or lead.get('suggested_first_message') or ''}")

                questions = lead.get("discovery_questions") or []
                if questions:
                    doc.add_paragraph("Discovery questions:")
                    for question in questions:
                        doc.add_paragraph(str(question), style="List Bullet")

                triggers = record.get("triggers") or []
                if triggers:
                    doc.add_paragraph("Trigger evidence:")
                    for trigger in triggers[:4]:
                        text = (
                            f"{trigger.get('trigger_type')}: {trigger.get('trigger_summary')} "
                            f"(confidence {trigger.get('confidence_score')}, source {trigger.get('source_url')})"
                        )
                        doc.add_paragraph(text, style="List Bullet")

                score = record.get("score", {})
                breakdown = score.get("score_breakdown") or {}
                if breakdown:
                    doc.add_paragraph(f"Score breakdown: {breakdown}")

                links = self._source_links(record)
                if links:
                    doc.add_paragraph("Source links:")
                    for link in links[:6]:
                        doc.add_paragraph(str(link), style="List Bullet")

        else:
            doc.add_paragraph("No Tier 1 or Tier 2 accounts passed the CEO report gates.")

        for paragraph in doc.paragraphs:
            for run in paragraph.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(10)

        doc.save(path)
        return path

    def _priority_key(self, record: Dict) -> tuple[int, int, int]:
        lead = record.get("lead", {})
        tier_points = 2 if self._tier(record) == TIER_1 else 1
        return (
            tier_points,
            int(lead.get("icp_fit_score") or 0),
            int(lead.get("sales_opportunity_confidence_score") or 0),
        )

    def _tier(self, record: Dict) -> str:
        return str(record.get("lead", {}).get("lead_tier") or "")

    def _is_rejected(self, record: Dict) -> bool:
        lead = record.get("lead", {})
        return lead.get("status") == "rejected" or self._tier(record).startswith("Reject")

    def _company_name(self, lead: Dict) -> str:
        return str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "Unnamed Lead")

    def _source_links(self, record: Dict) -> List[str]:
        lead = record.get("lead", {})
        links = []
        for key in ["official_website", "website", "source_url", "contact_form_url", "email_source_url", "phone_source_url"]:
            value = lead.get(key)
            if value and value not in links:
                links.append(str(value))
        for evidence in record.get("evidence") or []:
            value = evidence.get("source_url")
            if value and value not in links:
                links.append(str(value))
        for trigger in record.get("triggers") or []:
            value = trigger.get("source_url")
            if value and value not in links:
                links.append(str(value))
        return links
