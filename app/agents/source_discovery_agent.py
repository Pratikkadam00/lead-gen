from __future__ import annotations

from typing import List

import pandas as pd

from app.connectors.manual_csv_connector import ManualCSVConnector
from app.connectors.public_website_connector import PublicWebsiteListConnector
from app.core.database import insert_source_event
from app.core.logger import log_activity
from app.core.security_guard import SecurityGuard
from app.models.source import SourceCandidate


class SourceDiscoveryAgent:
    def __init__(self, guard: SecurityGuard):
        self.guard = guard
        self.csv_connector = ManualCSVConnector()
        self.website_connector = PublicWebsiteListConnector()

    def from_csv_dataframe(self, dataframe: pd.DataFrame, confirmed: bool) -> List[SourceCandidate]:
        connector = self.guard.assert_source_allowed("manual_csv", confirmed=confirmed)
        candidates = self.csv_connector.load_dataframe(dataframe)
        insert_source_event(
            self.guard.conn,
            connector.name,
            connector.source_type,
            connector.allowed_method,
            connector.compliance_notes,
            connector.enabled,
            source_url="manual_csv_upload",
        )
        log_activity(
            self.guard.conn,
            "source_discovery",
            f"Loaded {len(candidates)} candidates from manual CSV.",
            source=connector.name,
        )
        return candidates

    def from_manual_text(self, text: str, confirmed: bool) -> List[SourceCandidate]:
        connector = self.guard.assert_source_allowed("manual_website_list", confirmed=confirmed)
        candidates = self.website_connector.parse_manual_text(text)
        insert_source_event(
            self.guard.conn,
            connector.name,
            connector.source_type,
            connector.allowed_method,
            connector.compliance_notes,
            connector.enabled,
            source_url="manual_text_input",
        )
        log_activity(
            self.guard.conn,
            "source_discovery",
            f"Loaded {len(candidates)} candidates from manual text.",
            source=connector.name,
        )
        return candidates

    def explain_disabled_connector(self, connector_name: str) -> str:
        connector = self.guard.get_connector(connector_name)
        return f"{connector.display_name} is disabled. {connector.compliance_notes}"

