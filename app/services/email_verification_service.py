from __future__ import annotations

import asyncio
import json
import re
import socket
import threading
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parseaddr
from typing import Any, Optional

from app.core.config import (
    EMAIL_VERIFICATION_ENABLED,
    EMAIL_VERIFICATION_MAX_CONCURRENT,
    EMAIL_VERIFICATION_TIMEOUT_SECONDS,
)

try:  # pragma: no cover - dependency availability is environment-specific
    from email_validator import EmailNotValidError, validate_email
except Exception:  # pragma: no cover
    EmailNotValidError = Exception
    validate_email = None

try:  # pragma: no cover - dependency availability is environment-specific
    import dns.resolver
except Exception:  # pragma: no cover
    dns = None  # type: ignore[assignment]

try:  # pragma: no cover - dependency availability is environment-specific
    import aiosmtplib
except Exception:  # pragma: no cover
    aiosmtplib = None  # type: ignore[assignment]


BAD_EMAIL_STATUSES = {"undeliverable", "invalid_syntax", "no_mx"}
UNVERIFIABLE_EMAIL_STATUSES = {"unverifiable", "mx_ok", "unknown_smtp_refused", "timeout", "error"}
RISKY_EMAIL_STATUSES = {"risky_catchall"}
GOOD_EMAIL_STATUSES = {"deliverable", "mx_ok", "unverifiable"}
UNVERIFIABLE_EMAIL_NOTE = "Domain valid, accepts mail - deliverability not confirmed from this network."


@dataclass
class EmailVerificationResult:
    email: str
    status: str
    mx_host: Optional[str] = None
    smtp_response_code: Optional[int] = None
    checked_at: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_dt(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def plain_email_status(status: str) -> str:
    normalized = str(status or "").strip().lower()
    if normalized == "deliverable":
        return "Deliverable"
    if normalized in UNVERIFIABLE_EMAIL_STATUSES:
        return "Unverifiable"
    if normalized == "risky_catchall":
        return "Risky"
    if normalized in BAD_EMAIL_STATUSES:
        return "Bad"
    if normalized == "not_checked":
        return "Unknown - not verified"
    return "Not Checked"


def normalize_email_verification_status(status: str) -> str:
    normalized = str(status or "").strip().lower()
    if normalized in {"unknown_smtp_refused", "timeout", "error"}:
        return "unverifiable"
    return normalized


class EmailVerificationService:
    _smtp_gate = threading.BoundedSemaphore(max(1, EMAIL_VERIFICATION_MAX_CONCURRENT))

    def __init__(
        self,
        *,
        enabled: bool = EMAIL_VERIFICATION_ENABLED,
        timeout_seconds: int = EMAIL_VERIFICATION_TIMEOUT_SECONDS,
        max_concurrent: int = EMAIL_VERIFICATION_MAX_CONCURRENT,
    ) -> None:
        self.enabled = bool(enabled)
        self.timeout_seconds = max(1, int(timeout_seconds or 10))
        self.max_concurrent = max(1, int(max_concurrent or 5))

    async def verify(
        self,
        email: str,
        *,
        conn: Any | None = None,
        lead_id: int | None = None,
        force: bool = False,
    ) -> EmailVerificationResult:
        normalized = self._normalize_email(email)
        if not normalized:
            return self._result(email, "invalid_syntax", notes="Email address syntax is invalid.")

        if conn is not None and lead_id is not None and not force:
            cached = self.get_cached_result(conn, lead_id, normalized)
            if cached:
                return cached

        syntax_error = self._syntax_error(normalized)
        if syntax_error:
            return self._result(normalized, "invalid_syntax", notes=syntax_error)

        domain = normalized.rsplit("@", 1)[-1].lower()
        mx_host = await self._resolve_mx(domain)
        if not mx_host:
            return self._result(normalized, "no_mx", notes="Email domain has no usable MX record.")

        if not self.enabled:
            return self._result(
                normalized,
                "unverifiable",
                mx_host=mx_host,
                notes=UNVERIFIABLE_EMAIL_NOTE,
            )

        if aiosmtplib is None:
            return self._result(
                normalized,
                "unverifiable",
                mx_host=mx_host,
                notes=UNVERIFIABLE_EMAIL_NOTE,
            )

        try:
            acquired = await asyncio.wait_for(
                asyncio.to_thread(EmailVerificationService._smtp_gate.acquire, True, self.timeout_seconds),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return self._result(normalized, "unverifiable", mx_host=mx_host, notes=UNVERIFIABLE_EMAIL_NOTE)

        if not acquired:
            return self._result(normalized, "unverifiable", mx_host=mx_host, notes=UNVERIFIABLE_EMAIL_NOTE)

        try:
            return await asyncio.wait_for(
                self._smtp_check(normalized, mx_host),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return self._result(normalized, "unverifiable", mx_host=mx_host, notes=UNVERIFIABLE_EMAIL_NOTE)
        except (OSError, socket.error) as exc:
            return self._result(
                normalized,
                "unverifiable",
                mx_host=mx_host,
                notes=UNVERIFIABLE_EMAIL_NOTE,
            )
        except Exception as exc:
            return self._result(
                normalized,
                "unverifiable",
                mx_host=mx_host,
                notes=UNVERIFIABLE_EMAIL_NOTE,
            )
        finally:
            EmailVerificationService._smtp_gate.release()

    def verify_sync(self, email: str, *, conn: Any | None = None, lead_id: int | None = None, force: bool = False) -> EmailVerificationResult:
        coro = self.verify(email, conn=conn, lead_id=lead_id, force=force)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coro)

        result_box: dict[str, EmailVerificationResult] = {}
        error_box: dict[str, BaseException] = {}

        def runner() -> None:
            try:
                result_box["result"] = asyncio.run(coro)
            except BaseException as exc:  # pragma: no cover - defensive bridge
                error_box["error"] = exc

        thread = threading.Thread(target=runner, daemon=True)
        thread.start()
        thread.join(self.timeout_seconds + 2)
        if thread.is_alive():
            return self._result(email, "unverifiable", notes="Email verification did not complete from this network.")
        if error_box:
            raise error_box["error"]
        return result_box["result"]

    def get_cached_result(self, conn: Any, lead_id: int, email: str, max_age_days: int = 30) -> Optional[EmailVerificationResult]:
        rows = conn.execute(
            """
            SELECT value, collected_at
            FROM lead_evidence
            WHERE lead_id = ? AND field_name = 'email_verification'
            ORDER BY collected_at DESC, id DESC
            """,
            (lead_id,),
        ).fetchall()
        now = datetime.now(timezone.utc)
        for row in rows:
            try:
                data = json.loads(row["value"] or "{}")
            except (TypeError, json.JSONDecodeError):
                continue
            if str(data.get("email") or "").lower() != email.lower():
                continue
            checked_at = _parse_dt(str(data.get("checked_at") or row["collected_at"] or ""))
            if not checked_at:
                continue
            if (now - checked_at).days <= max_age_days:
                return EmailVerificationResult(
                    email=str(data.get("email") or email),
                    status=normalize_email_verification_status(str(data.get("status") or "error")),
                    mx_host=data.get("mx_host"),
                    smtp_response_code=data.get("smtp_response_code"),
                    checked_at=str(data.get("checked_at") or checked_at.isoformat()),
                    notes=str(data.get("notes") or "Cached email verification result reused."),
                )
        return None

    def record_result(
        self,
        conn: Any,
        lead_id: int,
        result: EmailVerificationResult,
        *,
        source_url: str | None = None,
    ) -> None:
        if not lead_id or not result.email:
            return
        result.status = normalize_email_verification_status(result.status)
        if result.status == "unverifiable" and not result.notes:
            result.notes = UNVERIFIABLE_EMAIL_NOTE
        payload = result.to_dict()
        conn.execute(
            """
            INSERT INTO lead_evidence(
                lead_id, field_name, value, source_url, evidence_snippet, confidence_score, evidence_type, pages_observed, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                "email_verification",
                json.dumps(payload, ensure_ascii=False),
                source_url or "",
                result.notes,
                self._status_confidence(result.status),
                "email_verification",
                "[]",
                result.checked_at or _utc_now(),
            ),
        )
        conn.commit()

    async def _resolve_mx(self, domain: str) -> Optional[str]:
        if not domain:
            return None
        if dns is None:
            return None

        def query() -> Optional[str]:
            try:
                answers = dns.resolver.resolve(domain, "MX", lifetime=self.timeout_seconds)  # type: ignore[union-attr]
            except Exception:
                return None
            records = sorted(answers, key=lambda item: int(getattr(item, "preference", 0)))
            if not records:
                return None
            return str(records[0].exchange).rstrip(".")

        return await asyncio.to_thread(query)

    async def _smtp_check(self, email: str, mx_host: str) -> EmailVerificationResult:
        smtp = aiosmtplib.SMTP(hostname=mx_host, port=25, timeout=self.timeout_seconds, use_tls=False, start_tls=False)
        await smtp.connect(timeout=self.timeout_seconds)
        try:
            await smtp.helo(hostname="localhost")
            await smtp.mail("verify@example.com")
            code, message = await smtp.rcpt(email)
            response_code = int(code or 0)
            response_text = self._response_text(message)
            if response_code in {250, 251}:
                catchall = await self._looks_catchall(smtp, email)
                if catchall:
                    return self._result(
                        email,
                        "risky_catchall",
                        mx_host=mx_host,
                        smtp_response_code=response_code,
                        notes="Mailbox accepted the address, but the domain appears to accept random addresses too.",
                    )
                return self._result(
                    email,
                    "deliverable",
                    mx_host=mx_host,
                    smtp_response_code=response_code,
                    notes="Mailbox accepted the address during SMTP verification.",
                )
            if response_code in {550, 551, 553}:
                return self._result(
                    email,
                    "undeliverable",
                    mx_host=mx_host,
                    smtp_response_code=response_code,
                    notes="Mailbox was rejected by the mail server.",
                )
            return self._result(
                email,
                "unverifiable",
                mx_host=mx_host,
                smtp_response_code=response_code,
                notes=UNVERIFIABLE_EMAIL_NOTE,
            )
        finally:
            try:
                await smtp.quit()
            except Exception:
                pass

    async def _looks_catchall(self, smtp: Any, email: str) -> bool:
        domain = email.rsplit("@", 1)[-1]
        random_email = f"verify-{uuid.uuid4().hex[:16]}@{domain}"
        try:
            await smtp.rset()
            await smtp.mail("verify@example.com")
            code, _message = await smtp.rcpt(random_email)
            return int(code or 0) in {250, 251}
        except Exception:
            return False

    def _syntax_error(self, email: str) -> str:
        if validate_email is not None:
            try:
                validate_email(email, check_deliverability=False)
                return ""
            except EmailNotValidError as exc:
                return f"Email address syntax is invalid: {exc}"
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            return "Email address syntax is invalid."
        return ""

    def _normalize_email(self, email: str) -> str:
        _name, parsed = parseaddr(str(email or "").strip())
        return parsed.lower()

    def _result(
        self,
        email: str,
        status: str,
        *,
        mx_host: str | None = None,
        smtp_response_code: int | None = None,
        notes: str = "",
    ) -> EmailVerificationResult:
        return EmailVerificationResult(
            email=self._normalize_email(email) or str(email or "").strip(),
            status=status,
            mx_host=mx_host,
            smtp_response_code=smtp_response_code,
            checked_at=_utc_now(),
            notes=notes,
        )

    def _status_confidence(self, status: str) -> int:
        normalized = str(status or "").lower()
        if normalized == "deliverable":
            return 95
        if normalized == "risky_catchall":
            return 65
        if normalized in BAD_EMAIL_STATUSES:
            return 90
        if normalized in UNVERIFIABLE_EMAIL_STATUSES:
            return 55
        return 30

    def _response_text(self, message: Any) -> str:
        if isinstance(message, bytes):
            return message.decode("utf-8", errors="replace")
        return str(message or "").strip()


def _get_contact_value(contact: Any, field: str, default: Any = None) -> Any:
    if isinstance(contact, dict):
        return contact.get(field, default)
    return getattr(contact, field, default)


def _set_contact_value(contact: Any, field: str, value: Any) -> None:
    if isinstance(contact, dict):
        contact[field] = value
    else:
        setattr(contact, field, value)


def apply_email_verification_to_contact(contact: Any, result: EmailVerificationResult) -> None:
    result.status = normalize_email_verification_status(result.status)
    if result.status == "unverifiable" and not result.notes:
        result.notes = UNVERIFIABLE_EMAIL_NOTE
    if result.status in BAD_EMAIL_STATUSES:
        _set_contact_value(contact, "public_email", None)
        _set_contact_value(contact, "email_confidence_score", 0)
        _set_contact_value(contact, "email_contact_intent", "weak_contact")
        _set_contact_value(contact, "email_status", result.status)
    _set_contact_value(contact, "email_verification_status", result.status)
    _set_contact_value(contact, "email_verification_checked_at", result.checked_at)
    _set_contact_value(contact, "email_verification_notes", result.notes)
    _set_contact_value(contact, "email_verification_mx_host", result.mx_host)
    _set_contact_value(contact, "email_verification_smtp_code", result.smtp_response_code)


def record_contact_email_verification(conn: Any, lead_id: int, contact: Any) -> None:
    email = _get_contact_value(contact, "public_email")
    if not email:
        return

    service = EmailVerificationService()
    status = str(_get_contact_value(contact, "email_verification_status") or "").strip().lower()
    if not status or status == "not_checked":
        try:
            result = service.verify_sync(str(email), conn=conn, lead_id=lead_id)
        except Exception as exc:  # Defensive: persistence must not leave an email silently unverified.
            result = service._result(
                str(email),
                "error",
                notes=f"Email verification failed safely while saving the lead: {type(exc).__name__}.",
            )
        apply_email_verification_to_contact(contact, result)
    else:
        checked_at = _get_contact_value(contact, "email_verification_checked_at") or _utc_now()
        result = EmailVerificationResult(
            email=str(email),
            status=status,
            mx_host=_get_contact_value(contact, "email_verification_mx_host"),
            smtp_response_code=_get_contact_value(contact, "email_verification_smtp_code"),
            checked_at=checked_at,
            notes=_get_contact_value(contact, "email_verification_notes") or "",
        )
        apply_email_verification_to_contact(contact, result)

    service.record_result(
        conn,
        lead_id,
        result,
        source_url=_get_contact_value(contact, "email_source_url") or _get_contact_value(contact, "best_contact_source_url"),
    )

    try:
        from app.core.database import update_lead_fields

        update_lead_fields(
            conn,
            lead_id,
            {
                **(
                    {
                        "public_email": "",
                        "email_confidence_score": 0,
                        "email_contact_intent": "weak_contact",
                        "email_status": result.status,
                    }
                    if result.status in BAD_EMAIL_STATUSES
                    else {}
                ),
                "email_verification_status": result.status,
                "email_verification_checked_at": result.checked_at,
                "email_verification_notes": result.notes,
                "email_verification_mx_host": result.mx_host,
                "email_verification_smtp_code": result.smtp_response_code,
            },
        )
    except Exception:
        # Evidence is already recorded. Do not crash the run if a legacy row cannot be updated.
        pass
