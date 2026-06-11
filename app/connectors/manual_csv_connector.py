from __future__ import annotations

from io import BytesIO, StringIO
from pathlib import Path
from typing import BinaryIO, Iterable, List

import pandas as pd

from app.core.config import MAX_ROWS_PER_IMPORT
from app.models.source import SourceCandidate


COLUMN_ALIASES = {
    "business_name": ["business_name", "business", "company", "company_name", "name"],
    "category": ["category", "type", "segment"],
    "website": ["website", "url", "site", "company_website"],
    "location": ["location", "address"],
    "city": ["city"],
    "area": ["area", "locality", "neighborhood", "neighbourhood"],
    "contact_page_url": ["contact_page_url", "contact_page", "contact_url"],
    "public_phone": ["public_phone", "phone", "telephone", "mobile"],
    "public_email": ["public_email", "email", "business_email"],
    "whatsapp_link": ["whatsapp_link", "whatsapp", "wa_link"],
    "source_url": ["source_url", "source", "source_link"],
    "notes": ["notes", "note"],
}


class ManualCSVConnector:
    name = "manual_csv"

    def _normalize_columns(self, columns: Iterable[str]) -> dict[str, str]:
        normalized = {column.strip().lower(): column for column in columns}
        mapping: dict[str, str] = {}
        for field, aliases in COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in normalized:
                    mapping[field] = normalized[alias]
                    break
        return mapping

    def load_dataframe(self, dataframe: pd.DataFrame) -> List[SourceCandidate]:
        if dataframe.empty:
            raise ValueError("CSV is empty.")
        if len(dataframe) > MAX_ROWS_PER_IMPORT:
            raise ValueError(
                f"CSV has {len(dataframe)} rows. Limit is {MAX_ROWS_PER_IMPORT} rows per import."
            )
        mapping = self._normalize_columns(dataframe.columns)
        if not mapping.get("business_name") and not mapping.get("website"):
            raise ValueError("CSV needs at least a business_name or website column.")

        candidates: List[SourceCandidate] = []
        for _, row in dataframe.fillna("").iterrows():
            payload = {}
            for field, column in mapping.items():
                value = str(row[column]).strip()
                payload[field] = value or None
            social_links = {}
            for column in dataframe.columns:
                lowered = column.strip().lower()
                if lowered in {"facebook", "instagram", "linkedin", "linkedin_company", "youtube"}:
                    value = str(row[column]).strip()
                    if value:
                        social_links[lowered] = value
            if social_links:
                payload["social_links"] = social_links
            if not payload.get("business_name") and payload.get("website"):
                payload["business_name"] = payload["website"]
            payload["source_name"] = self.name
            payload["raw_data"] = row.to_dict()
            candidates.append(SourceCandidate(**payload))
        return candidates

    def load_path(self, path: Path | str) -> List[SourceCandidate]:
        dataframe = pd.read_csv(path)
        return self.load_dataframe(dataframe)

    def load_upload(self, uploaded_file: BinaryIO | bytes) -> List[SourceCandidate]:
        if isinstance(uploaded_file, bytes):
            dataframe = pd.read_csv(BytesIO(uploaded_file))
        else:
            dataframe = pd.read_csv(uploaded_file)
        return self.load_dataframe(dataframe)

    def load_text(self, csv_text: str) -> List[SourceCandidate]:
        dataframe = pd.read_csv(StringIO(csv_text))
        return self.load_dataframe(dataframe)
