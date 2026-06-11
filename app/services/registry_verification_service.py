from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from app.core.database import get_lead, update_lead_fields
from app.core.logger import utc_now
from app.services.lead_validation_service import company_name_similarity, normalized_company_name


OFFICIAL_REGISTRY_HOST_HINTS = [
    "dubailand.gov.ae",
    "rera.gov.ae",
    "rera",
    "maharera",
    "rera.karnataka.gov.in",
    "haryanarera.gov.in",
    "rera.delhi.gov.in",
    "rera.telangana.gov.in",
    "rera.tn.gov.in",
    "gujrera.gujarat.gov.in",
    ".gov.",
    ".gov.in",
]


@dataclass
class RegistryVerificationResult:
    status: str
    authority: str
    record_name: str = ""
    record_id: str = ""
    source_url: str = ""
    confidence_score: int = 0
    evidence_snippet: str = ""
    review_note: str = ""
    checked_at: str = ""


class RegistryVerificationService:
    """Optional official registry verification from public/source-provided rows.

    This service intentionally does not scrape registry portals. Callers can pass
    rows from official public downloads/APIs or human-provided official records.
    If no safe registry rows are available, the lead is marked for manual review.
    """

    def verify_lead(
        self,
        lead: Dict[str, Any],
        registry_records: Optional[Iterable[Dict[str, Any]]] = None,
    ) -> RegistryVerificationResult:
        checked_at = utc_now()
        authority = self.authority_for_lead(lead)
        if not authority:
            return RegistryVerificationResult(
                status="manual_registry_review_needed",
                authority="Unsupported market",
                review_note="No supported public registry module is configured for this market.",
                checked_at=checked_at,
            )

        records = list(registry_records or [])
        if not records:
            return RegistryVerificationResult(
                status="manual_registry_review_needed",
                authority=authority,
                review_note=(
                    "No official public registry records were supplied. Manual registry review needed "
                    "if this market requires license or developer confirmation."
                ),
                checked_at=checked_at,
            )

        best = self._best_match(lead, records, authority)
        if best is None:
            return RegistryVerificationResult(
                status="needs_manual_review",
                authority=authority,
                review_note="No matching official registry record was found in the supplied public records.",
                checked_at=checked_at,
            )

        record, similarity, location_match, official_source = best
        record_name = self._record_name(record)
        record_id = str(record.get("registration_id") or record.get("license_number") or record.get("rera_id") or record.get("id") or "")
        source_url = str(record.get("source_url") or record.get("url") or "")
        snippet = str(
            record.get("evidence_snippet")
            or record.get("snippet")
            or f"{record_name} {record_id} {record.get('city', '')} {record.get('country', '')}"
        ).strip()

        if similarity >= 0.9 and location_match and official_source:
            return RegistryVerificationResult(
                status="verified",
                authority=str(record.get("authority") or authority),
                record_name=record_name,
                record_id=record_id,
                source_url=source_url,
                confidence_score=92,
                evidence_snippet=snippet[:500],
                review_note="Official registry record strongly matches company name and location.",
                checked_at=checked_at,
            )

        if similarity >= 0.7:
            reason = "Registry match is possible but needs manual review."
            if not location_match:
                reason = "Registry name is similar, but location does not clearly match."
            elif not official_source:
                reason = "Registry-like row matched, but official source URL is missing or not clearly official."
            return RegistryVerificationResult(
                status="needs_manual_review",
                authority=str(record.get("authority") or authority),
                record_name=record_name,
                record_id=record_id,
                source_url=source_url,
                confidence_score=65,
                evidence_snippet=snippet[:500],
                review_note=reason,
                checked_at=checked_at,
            )

        return RegistryVerificationResult(
            status="needs_manual_review",
            authority=authority,
            review_note="Only weak or ambiguous registry matches were found.",
            checked_at=checked_at,
        )

    def apply_to_lead(
        self,
        conn,
        lead_id: int,
        registry_records: Optional[Iterable[Dict[str, Any]]] = None,
    ) -> RegistryVerificationResult:
        lead = get_lead(conn, lead_id)
        if not lead:
            raise ValueError(f"Lead not found: {lead_id}")
        result = self.verify_lead(lead, registry_records)
        current_website_confidence = int(lead.get("official_website_confidence_score") or 0)
        updated_website_confidence = current_website_confidence
        if result.status == "verified" and result.confidence_score >= 85:
            if current_website_confidence >= 60:
                updated_website_confidence = min(100, current_website_confidence + 5)
            elif lead.get("official_website") or lead.get("website"):
                updated_website_confidence = max(current_website_confidence, 60)

        fields = {
            "registry_verification_status": result.status,
            "registry_authority": result.authority,
            "registry_record_name": result.record_name,
            "registry_record_id": result.record_id,
            "registry_source_url": result.source_url,
            "registry_confidence_score": result.confidence_score,
            "registry_evidence_snippet": result.evidence_snippet,
            "registry_checked_at": result.checked_at,
            "registry_review_note": result.review_note,
            "official_website_confidence_score": updated_website_confidence,
        }
        if updated_website_confidence > current_website_confidence:
            fields["updated_since_last_export"] = True
        update_lead_fields(conn, lead_id, fields)
        self._append_registry_evidence(conn, lead_id, result)
        conn.commit()
        return result

    def authority_for_lead(self, lead: Dict[str, Any]) -> str:
        country = " ".join(str(lead.get(key) or "") for key in ["country", "location", "city"]).lower()
        state = str(lead.get("state_region") or lead.get("city") or "").lower()
        if "uae" in country or "united arab emirates" in country or "dubai" in country:
            return "DLD/RERA UAE public registry"
        if "india" in country:
            if "maharashtra" in state or "mumbai" in state or "pune" in state:
                return "MahaRERA public registry"
            if "karnataka" in state or "bangalore" in state or "bengaluru" in state:
                return "Karnataka RERA public registry"
            if "haryana" in state or "gurgaon" in state or "gurugram" in state:
                return "Haryana RERA public registry"
            if "delhi" in state:
                return "Delhi RERA public registry"
            if "telangana" in state or "hyderabad" in state:
                return "Telangana RERA public registry"
            if "tamil nadu" in state or "chennai" in state:
                return "Tamil Nadu RERA public registry"
            if "gujarat" in state or "ahmedabad" in state:
                return "Gujarat RERA public registry"
            return "State RERA India public registry"
        return ""

    def _best_match(
        self,
        lead: Dict[str, Any],
        records: List[Dict[str, Any]],
        default_authority: str,
    ) -> Optional[tuple[Dict[str, Any], float, bool, bool]]:
        lead_name = str(lead.get("clean_company_name") or lead.get("company_name") or lead.get("business_name") or "")
        best: Optional[tuple[Dict[str, Any], float, bool, bool]] = None
        for record in records:
            record_name = self._record_name(record)
            similarity = self._name_similarity(lead_name, record_name)
            location_match = self._location_matches(lead, record)
            authority_match = self._authority_matches(default_authority, record)
            official_source = self._is_official_registry_source(str(record.get("source_url") or record.get("url") or ""))
            adjusted_similarity = similarity if authority_match else similarity * 0.9
            candidate = (record, adjusted_similarity, location_match, official_source)
            if best is None or adjusted_similarity > best[1]:
                best = candidate
        return best

    def _record_name(self, record: Dict[str, Any]) -> str:
        return str(
            record.get("registered_name")
            or record.get("company_name")
            or record.get("developer_name")
            or record.get("broker_name")
            or record.get("name")
            or ""
        ).strip()

    def _name_similarity(self, lead_name: str, record_name: str) -> float:
        similarity = company_name_similarity(lead_name, record_name)
        left = normalized_company_name(lead_name)
        right = normalized_company_name(record_name)
        if left and right and (left.startswith(right) or right.startswith(left)):
            similarity = max(similarity, 0.95)
        return similarity

    def _authority_matches(self, expected: str, record: Dict[str, Any]) -> bool:
        authority = str(record.get("authority") or "").lower()
        if not authority:
            return True
        expected_lower = expected.lower()
        return any(part in authority or authority in expected_lower for part in ["rera", "dld", "maharera", "authority"])

    def _location_matches(self, lead: Dict[str, Any], record: Dict[str, Any]) -> bool:
        lead_location = " ".join(
            str(lead.get(key) or "") for key in ["country", "location", "state_region", "city", "area"]
        ).lower()
        record_city = str(record.get("city") or record.get("area") or "").strip().lower()
        if record_city:
            return record_city in lead_location
        record_region = str(record.get("state_region") or record.get("state") or record.get("emirate") or "").strip().lower()
        if record_region:
            return record_region in lead_location
        record_country = str(record.get("country") or "").strip().lower()
        if not record_country:
            return True
        return record_country in lead_location or ("uae" in lead_location and "united arab emirates" in record_country)

    def _is_official_registry_source(self, url: str) -> bool:
        if not url:
            return False
        parsed = urlparse(url)
        domain = parsed.netloc.lower().replace("www.", "")
        combined = f"{domain}{parsed.path.lower()}"
        return any(hint in combined for hint in OFFICIAL_REGISTRY_HOST_HINTS)

    def _append_registry_evidence(self, conn, lead_id: int, result: RegistryVerificationResult) -> None:
        if not result.evidence_snippet and not result.source_url:
            return
        conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet, confidence_score, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "registry_verification",
                result.status,
                result.source_url,
                result.evidence_snippet or result.review_note,
                result.confidence_score,
                result.checked_at or utc_now(),
            ),
        )
