from __future__ import annotations

import re
import urllib.robotparser
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import REQUEST_TIMEOUT_SECONDS, USER_AGENT
from app.core.logger import log_activity
from app.core.permissions import BUSINESS_FIELDS, load_connectors
from app.models.source import PermissionRequest, SourceConnector


FORBIDDEN_URL_KEYWORDS = [
    "/login",
    "/signin",
    "/sign-in",
    "/account",
    "/dashboard",
    "/admin",
    "/checkout",
    "captcha",
    "paywall",
]

FORBIDDEN_ACTIONS = [
    "bypass captcha",
    "solve captcha",
    "scrape login",
    "fake identity",
    "auto send",
    "send dm",
    "send whatsapp",
    "submit form",
]


@dataclass
class RobotsDecision:
    allowed: bool
    robots_url: str
    reason: str


class SecurityGuard:
    """Central safety layer used before source access, web visits, and exports."""

    def __init__(self, conn=None, connectors: Optional[Dict[str, SourceConnector]] = None):
        self.conn = conn
        self.connectors = connectors or load_connectors()

    def get_connector(self, connector_name: str) -> SourceConnector:
        connector = self.connectors.get(connector_name)
        if not connector:
            raise ValueError(f"Unknown connector: {connector_name}")
        return connector

    def build_permission_request(
        self, connector_name: str, extra_warnings: Optional[Iterable[str]] = None
    ) -> PermissionRequest:
        connector = self.get_connector(connector_name)
        warnings: List[str] = list(extra_warnings or [])
        if not connector.enabled:
            warnings.append(
                connector.reason_disabled
                or "This connector is disabled until you review compliance requirements."
            )
        if connector.supports_external_requests:
            warnings.append("This may visit public webpages only after your confirmation.")
        return PermissionRequest(
            connector_name=connector.name,
            display_name=connector.display_name,
            source_type=connector.source_type,
            allowed_method=connector.allowed_method,
            data_to_collect=connector.data_fields or BUSINESS_FIELDS,
            compliance_notes=connector.compliance_notes,
            warnings=warnings,
            requires_external_action=connector.supports_external_requests,
        )

    def assert_source_allowed(self, connector_name: str, confirmed: bool) -> SourceConnector:
        connector = self.get_connector(connector_name)
        if not connector.enabled:
            log_activity(
                self.conn,
                "blocked_source",
                f"Blocked disabled connector: {connector.display_name}",
                source=connector.name,
                metadata={"reason": connector.reason_disabled},
            )
            raise PermissionError(
                f"{connector.display_name} is disabled. Reason: {connector.reason_disabled}"
            )
        if connector.requires_confirmation and not confirmed:
            raise PermissionError("Human confirmation is required before this source can run.")
        log_activity(
            self.conn,
            "permission_confirmed",
            f"Permission confirmed for {connector.display_name}",
            source=connector.name,
            metadata={"allowed_method": connector.allowed_method},
        )
        return connector

    def assert_no_forbidden_action(self, action_description: str) -> None:
        lowered = action_description.lower()
        for action in FORBIDDEN_ACTIONS:
            if action in lowered:
                raise PermissionError(f"Blocked forbidden action: {action}")

    def normalize_public_url(self, url: str) -> str:
        value = (url or "").strip()
        if not value:
            raise ValueError("Missing URL.")
        if not value.startswith(("http://", "https://")):
            value = f"https://{value}"
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid public URL: {url}")
        lowered_path = value.lower()
        for keyword in FORBIDDEN_URL_KEYWORDS:
            if keyword in lowered_path:
                raise PermissionError(
                    f"Blocked URL because it appears to be login/captcha/paywall/admin related: {url}"
                )
        return value

    def is_same_domain(self, base_url: str, target_url: str) -> bool:
        base = urlparse(self.normalize_public_url(base_url)).netloc.lower().replace("www.", "")
        target = urlparse(urljoin(base_url, target_url)).netloc.lower().replace("www.", "")
        return base == target

    def check_robots_txt(self, url: str) -> RobotsDecision:
        normalized_url = self.normalize_public_url(url)
        parsed = urlparse(normalized_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)
        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}) as client:
                response = client.get(robots_url)
            if response.status_code >= 400:
                return RobotsDecision(
                    allowed=True,
                    robots_url=robots_url,
                    reason="robots.txt was not available; continuing with single-page cautious access.",
                )
            parser.parse(response.text.splitlines())
            allowed = parser.can_fetch(USER_AGENT, normalized_url)
            return RobotsDecision(
                allowed=allowed,
                robots_url=robots_url,
                reason="Allowed by robots.txt" if allowed else "Blocked by robots.txt",
            )
        except Exception as exc:  # Network failures should not crash the app.
            return RobotsDecision(
                allowed=True,
                robots_url=robots_url,
                reason=f"robots.txt check failed ({exc}); continuing with cautious single-page access.",
            )

    def assert_public_page_allowed(self, url: str, confirmed: bool = True) -> str:
        if not confirmed:
            raise PermissionError("Human confirmation is required before visiting a website.")
        normalized = self.normalize_public_url(url)
        decision = self.check_robots_txt(normalized)
        log_activity(
            self.conn,
            "robots_check",
            decision.reason,
            source=normalized,
            metadata={"robots_url": decision.robots_url, "allowed": decision.allowed},
        )
        if not decision.allowed:
            raise PermissionError(f"robots.txt blocks access to {normalized}")
        return normalized

    def sanitize_social_links(self, social_links: Dict[str, str]) -> Dict[str, str]:
        clean: Dict[str, str] = {}
        for label, link in (social_links or {}).items():
            lowered = (link or "").lower()
            if "linkedin.com/in/" in lowered:
                continue
            if any(keyword in lowered for keyword in FORBIDDEN_URL_KEYWORDS):
                continue
            clean[label] = link
        return clean

    def redact_risky_text(self, value: str | None) -> str | None:
        if not value:
            return value
        # Avoid storing accidental government IDs or long numeric identifiers.
        return re.sub(r"\b\d{12,}\b", "[redacted-long-number]", value)

