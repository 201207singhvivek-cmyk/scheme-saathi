"""Redact personal identifiers before anything is written to a log.

Uploads are never persisted, but log lines outlive a request, so they are masked.
"""

from __future__ import annotations

import re

_AADHAAR = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
_PHONE = re.compile(r"(?:(?:\+|00)?91[\s-]?)?(?<!\d)[6-9]\d{9}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")
_ACCOUNT = re.compile(r"(?<!\d)\d{9,18}(?!\d)")


def mask(text: str) -> tuple[str, dict[str, int]]:
    """Return (masked_text, counts). Order matters: longest identifiers first."""
    counts: dict[str, int] = {}
    out = text or ""

    out, n = _AADHAAR.subn("[AADHAAR-REDACTED]", out)
    if n:
        counts["aadhaar"] = n
    out, n = _EMAIL.subn("[EMAIL-REDACTED]", out)
    if n:
        counts["email"] = n
    out, n = _PHONE.subn("[PHONE-REDACTED]", out)
    if n:
        counts["phone"] = n
    out, n = _ACCOUNT.subn("[NUMBER-REDACTED]", out)
    if n:
        counts["account"] = n
    return out, counts


def mask_for_log(text: str, limit: int = 200) -> str:
    masked, _ = mask(text)
    masked = " ".join(masked.split())
    return masked[:limit] + ("..." if len(masked) > limit else "")
