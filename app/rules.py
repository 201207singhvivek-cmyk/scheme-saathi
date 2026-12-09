"""Deterministic checks. Rules catch what a language model states politely and wrongly."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from .schemas import SchemeExtraction

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
)

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


@dataclass
class RuleFinding:
    claim_id: str
    ok: bool
    reason: str


def parse_date(raw: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    # Last resort: "31 March 2026" written with a stray suffix like "31st"
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", raw)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _official_domain(url: str) -> bool:
    host = re.sub(r"^https?://", "", url, flags=re.I).split("/")[0].lower()
    return host.endswith(".gov.in") or host.endswith(".nic.in") or host.endswith(".gov")


def check(extraction: SchemeExtraction, today: date | None = None) -> list[RuleFinding]:
    today = today or date.today()
    out: list[RuleFinding] = []

    if extraction.deadline:
        parsed = parse_date(extraction.deadline)
        if parsed is None:
            out.append(RuleFinding("deadline", False, "The deadline is not a date I can read, so it needs a human check."))
        elif parsed < today:
            out.append(RuleFinding("deadline", False, f"The deadline ({parsed.isoformat()}) has already passed."))
        else:
            out.append(RuleFinding("deadline", True, f"Deadline {parsed.isoformat()} is in the future."))

    if extraction.apply_url:
        if not extraction.apply_url.lower().startswith("https://"):
            out.append(RuleFinding("apply_url", False, "The application link is not HTTPS, so it is unsafe to open."))
        elif not _official_domain(extraction.apply_url):
            out.append(
                RuleFinding(
                    "apply_url",
                    False,
                    "The link is not on a .gov.in / .nic.in domain, so treat it as unconfirmed.",
                )
            )
        else:
            out.append(RuleFinding("apply_url", True, "Link is on an official government domain."))

    if extraction.helpline:
        digits = re.sub(r"\D", "", extraction.helpline)
        if len(digits) < 10 or len(digits) > 12:
            out.append(RuleFinding("helpline", False, "The helpline number does not look like a full number."))
        else:
            out.append(RuleFinding("helpline", True, "Helpline number has a valid length."))

    if not extraction.documents:
        out.append(RuleFinding("documents", False, "No documents were found in the input. Do not travel to an office yet."))

    if not extraction.eligibility:
        out.append(RuleFinding("eligibility", False, "No eligibility conditions were found in the input."))

    for i, item in enumerate(extraction.documents):
        if not item.name.strip():
            out.append(RuleFinding(f"document:{i}", False, "Empty document entry."))

    return out
