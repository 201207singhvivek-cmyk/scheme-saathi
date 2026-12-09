"""Stateless HMAC-signed acknowledgement tokens.

No session state is stored in server memory or a database, so any Cloud Run
instance can verify and recompute an action plan from the signed token alone.
No document text or PII is stored server-side.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from . import config
from .schemas import DocumentItem, FieldCheck, SchemeExtraction, VerificationReport

_EPHEMERAL_SECRET = secrets.token_bytes(32)


def _signing_key() -> bytes:
    explicit = config.session_secret()
    if explicit:
        return hashlib.sha256(explicit.encode("utf-8")).digest()
    api_key = config.api_key()
    if api_key:
        return hmac.new(b"scheme-saathi-session-v1", api_key.encode("utf-8"), hashlib.sha256).digest()
    return _EPHEMERAL_SECRET


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


class _Session:
    __slots__ = ("extraction", "report", "acknowledged", "created", "language")

    def __init__(
        self,
        extraction: SchemeExtraction,
        report: VerificationReport,
        language: str,
        acknowledged: set[str] | None = None,
    ):
        self.extraction = extraction
        self.report = report
        self.acknowledged: set[str] = acknowledged or set()
        self.created = time.time()
        self.language = language


class SessionStore:
    """Issues and verifies HMAC-SHA256 signed tokens containing only the
    minimal action-plan metadata and expiry."""

    def create(self, extraction: SchemeExtraction, report: VerificationReport, language: str) -> str:
        payload = {
            "exp": int(time.time()) + config.SESSION_TTL_S,
            "lang": language,
            "dec": report.decision,
            "flagged": [
                {"id": c.claim_id, "st": c.status}
                for c in report.checks
                if c.status != "verified"
            ],
            "hl": extraction.helpline,
            "url": extraction.apply_url,
            "dl": extraction.deadline,
            "docs": [[d.name, bool(d.mandatory)] for d in extraction.documents],
        }
        body = _b64e(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        sig = _b64e(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
        return f"v1.{body}.{sig}"

    def _decode(self, sid: str) -> dict | None:
        if not isinstance(sid, str):
            return None
        parts = sid.split(".")
        if len(parts) != 3 or parts[0] != "v1":
            return None
        _, body, sig = parts
        expected = _b64e(hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            payload = json.loads(_b64d(body).decode("utf-8"))
        except Exception:
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload

    def get(self, sid: str) -> _Session | None:
        payload = self._decode(sid)
        if payload is None:
            return None
        return self._reconstruct(payload, set())

    def acknowledge(self, sid: str, claim_ids: list[str]) -> _Session | None:
        payload = self._decode(sid)
        if payload is None:
            return None
        valid = {item["id"] for item in payload.get("flagged", [])}
        acked = set(claim_ids) & valid
        return self._reconstruct(payload, acked)

    def _reconstruct(self, payload: dict, acked: set[str]) -> _Session:
        docs = [
            DocumentItem(name=str(d[0]), mandatory=bool(d[1]), source_quote="")
            for d in payload.get("docs", [])
        ]
        extraction = SchemeExtraction(
            source_text="",
            language=str(payload.get("lang", "en")),
            scheme_name="",
            scheme_name_quote="",
            summary="",
            summary_quote="",
            benefits=[],
            eligibility=[],
            documents=docs,
            deadline=str(payload.get("dl", "")),
            deadline_quote="",
            apply_url=str(payload.get("url", "")),
            apply_url_quote="",
            helpline=str(payload.get("hl", "")),
            helpline_quote="",
            missing_info=[],
        )
        checks = [
            FieldCheck(
                claim_id=str(item["id"]),
                label="",
                value="",
                status=str(item["st"]),  # type: ignore[arg-type]
                reason="",
            )
            for item in payload.get("flagged", [])
        ]
        report = VerificationReport(
            decision=payload.get("dec", "blocked"),
            headline="",
            checks=checks,
            counts={"verified": 0, "unsupported": 0, "contradicted": 0, "rule_failed": 0},
            checks_run=[],
        )
        return _Session(extraction, report, str(payload.get("lang", "en")), acknowledged=acked)


STORE = SessionStore()
