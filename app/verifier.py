"""The verification layer: four gates before any action is suggested.

Gate 1  schema      - the model's JSON must parse into SchemeExtraction (done by the caller)
Gate 2  grounding   - every claim must quote the source, and the quote must exist in it
Gate 3  critic      - a second Gemini call, adversarial prompt, judges each claim
Gate 4  rules       - deterministic checks (past deadlines, unsafe links, ...)

Only claims that clear all four reach the "next steps" panel.
"""

from __future__ import annotations

import json
import re
from collections import Counter

from . import config, rules
from .schemas import (
    ActionPlan,
    Claim,
    CriticVerdict,
    FieldCheck,
    SchemeExtraction,
    VerificationReport,
)

_SEVERITY = {"verified": 0, "unsupported": 1, "rule_failed": 2, "contradicted": 3}


# --- Gate 2 helpers ---------------------------------------------------------

_MONTH_WORDS = {
    1: ("jan", "january"), 2: ("feb", "february"), 3: ("mar", "march"),
    4: ("apr", "april"), 5: ("may",), 6: ("jun", "june"),
    7: ("jul", "july"), 8: ("aug", "august"), 9: ("sep", "sept", "september"),
    10: ("oct", "october"), 11: ("nov", "november"), 12: ("dec", "december"),
}


def _ascii_digits(text: str) -> str:
    """Convert Unicode decimal digits (e.g. Devanagari ०-९) to ASCII 0-9."""
    return "".join(str(int(ch)) if ch.isdigit() else ch for ch in (text or ""))


def _extract_numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", _ascii_digits(text))}


def _second_read_snippet(claim: Claim, independent_text: str) -> str:
    lines = [ln.strip() for ln in (independent_text or "").splitlines() if ln.strip()]
    if not lines:
        return "(nothing legible)"
    q_words = set(normalize(claim.source_quote or claim.value).split())
    best = max(lines, key=lambda ln: len(q_words & set(normalize(ln).split())))
    if not (q_words & set(normalize(best).split())):
        best = lines[0]
    return best[:120] + ("..." if len(best) > 120 else "")


def _corroborated_by_second_read(claim: Claim, independent_text: str) -> tuple[bool, str]:
    """Require agreement between extraction source_text and an independent OCR/ASR read
    on numbers, dates, and document names before a media claim may be verified."""
    if not normalize(independent_text):
        return False, "Second independent read could not transcribe legible text; confirm against the original notice."

    ind_nums = _extract_numbers(independent_text)
    read1_snippet = (claim.source_quote or claim.value)[:120]
    read2_snippet = _second_read_snippet(claim, independent_text)

    if claim.claim_id == "deadline":
        parsed = rules.parse_date(claim.value)
        if parsed is not None:
            day_ok = str(parsed.day) in ind_nums
            year_ok = str(parsed.year) in ind_nums
            month_ok = str(parsed.month) in ind_nums or any(
                m in normalize(independent_text).split() for m in _MONTH_WORDS[parsed.month]
            )
            if not (day_ok and month_ok and year_ok):
                return (
                    False,
                    f"Two independent reads disagreed on the date (Read 1: '{read1_snippet}'; Read 2: '{read2_snippet}'). Confirm against the original notice.",
                )
            return True, ""

    claim_nums = _extract_numbers(claim.value) | _extract_numbers(claim.source_quote)
    if claim_nums and not claim_nums.issubset(ind_nums):
        return (
            False,
            f"Two independent reads disagreed on numbers (Read 1: '{read1_snippet}'; Read 2: '{read2_snippet}'). Confirm against the original notice.",
        )

    if claim.claim_id.startswith("document:"):
        quote_ok = bool(claim.source_quote) and quote_support(claim.source_quote, independent_text) >= config.GROUNDING_THRESHOLD
        name_ok = quote_support(claim.value, independent_text) >= 0.70
        if not (quote_ok or name_ok):
            return (
                False,
                f"Two independent reads disagreed on this document (Read 1: '{read1_snippet}'; Read 2: '{read2_snippet}'). Confirm against the original notice.",
            )

    return True, ""


def normalize(text: str) -> str:
    out = (text or "").lower()
    out = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in out)
    return " ".join(out.split())


def quote_support(quote: str, source: str) -> float:
    """Share of the quote's words that really appear in the source (0..1)."""
    q_tokens = normalize(quote).split()
    s_tokens = normalize(source).split()
    if not q_tokens or not s_tokens:
        return 0.0
    if len(q_tokens) <= 6 and normalize(quote) in normalize(source):
        return 1.0
    src_counts = Counter(s_tokens)
    matched = sum(min(count, src_counts[word]) for word, count in Counter(q_tokens).items())
    return round(matched / len(q_tokens), 3)


def collect_claims(extraction: SchemeExtraction) -> list[Claim]:
    claims: list[Claim] = []
    if extraction.scheme_name:
        claims.append(Claim(claim_id="scheme_name", label="Scheme name",
                            value=extraction.scheme_name, source_quote=extraction.scheme_name_quote))
    if extraction.summary:
        claims.append(Claim(claim_id="summary", label="What it gives",
                            value=extraction.summary, source_quote=extraction.summary_quote))
    for i, item in enumerate(extraction.benefits):
        claims.append(Claim(claim_id=f"benefit:{i}", label="Benefit", value=item.text, source_quote=item.source_quote))
    for i, item in enumerate(extraction.eligibility):
        claims.append(Claim(claim_id=f"eligibility:{i}", label="Who qualifies", value=item.text, source_quote=item.source_quote))
    for i, item in enumerate(extraction.documents):
        suffix = "" if item.mandatory else " (suggested)"
        claims.append(Claim(claim_id=f"document:{i}", label=f"Document{suffix}",
                            value=item.name, source_quote=item.source_quote))
    if extraction.deadline:
        claims.append(Claim(claim_id="deadline", label="Last date",
                            value=extraction.deadline, source_quote=extraction.deadline_quote))
    if extraction.apply_url:
        claims.append(Claim(claim_id="apply_url", label="Application link",
                            value=extraction.apply_url, source_quote=extraction.apply_url_quote))
    if extraction.helpline:
        claims.append(Claim(claim_id="helpline", label="Helpline",
                            value=extraction.helpline, source_quote=extraction.helpline_quote))
    return claims


# --- The four gates ---------------------------------------------------------

def verify(
    extraction: SchemeExtraction,
    processor,
    today=None,
    independent_text: str | None = None,
) -> VerificationReport:
    claims = collect_claims(extraction)
    checks_run = ["schema"]

    # Gate 2: grounding against the model's own transcription.
    grounding: dict[str, float] = {}
    for claim in claims:
        grounding[claim.claim_id] = quote_support(claim.source_quote, extraction.source_text)
    checks_run.append("grounding")

    # Gate 3: adversarial critic.
    verdicts: dict[str, CriticVerdict] = {}
    if claims:
        try:
            verdicts = {v.claim_id: v for v in processor.critique(extraction.source_text, claims[: config.MAX_CLAIMS_FOR_CRITIC])}
            checks_run.append("critic")
        except Exception as exc:  # a critic outage must degrade, not crash
            verdicts = {}
            checks_run.append(f"critic_unavailable:{type(exc).__name__}")

    # Gate 4: deterministic rules.
    findings = {f.claim_id: f for f in rules.check(extraction, today=today)}
    checks_run.append("rules")

    if independent_text is not None:
        checks_run.append("independent_read")

    results: list[FieldCheck] = []
    for claim in claims:
        status = "verified"
        reason = "Quoted from the input and confirmed by the checker."

        score = grounding[claim.claim_id]
        if score < config.GROUNDING_THRESHOLD:
            status = "unsupported"
            reason = (
                "The quoted line does not appear in the input."
                if claim.source_quote
                else "No line in the input supports this, so it may be invented."
            )

        finding = findings.get(claim.claim_id)
        if finding and not finding.ok and _SEVERITY["rule_failed"] >= _SEVERITY[status]:
            status = "rule_failed"
            reason = finding.reason

        verdict = verdicts.get(claim.claim_id)
        if verdict and verdict.verdict in {"unsupported", "contradicted"}:
            if _SEVERITY[verdict.verdict] >= _SEVERITY[status]:
                status = verdict.verdict  # type: ignore[assignment]
                reason = f"Checker: {verdict.reason}"

        if status == "verified" and independent_text is not None:
            agreed, disagree_reason = _corroborated_by_second_read(claim, independent_text)
            if not agreed:
                status = "unsupported"
                reason = disagree_reason

        results.append(
            FieldCheck(
                claim_id=claim.claim_id,
                label=claim.label,
                value=claim.value,
                status=status,  # type: ignore[arg-type]
                reason=reason,
                source_quote=claim.source_quote,
                grounding=score,
            )
        )

    # Structural findings that belong to no single claim.
    structural = [f for f in findings.values() if f.claim_id in {"documents", "eligibility"}]
    for finding in structural:
        results.append(
            FieldCheck(
                claim_id=finding.claim_id,
                label="Checklist completeness",
                value="",
                status="rule_failed",
                reason=finding.reason,
                grounding=0.0,
            )
        )

    counts = Counter(r.status for r in results)
    counts_dict = {k: counts.get(k, 0) for k in ("verified", "unsupported", "contradicted", "rule_failed")}

    if len(normalize(extraction.source_text)) < config.MIN_SOURCE_CHARS:
        decision = "blocked"
        headline = "I could not read enough text from this input to check anything. Try a clearer photo, a longer recording, or paste the text."
    elif counts_dict["verified"] == 0:
        decision = "blocked"
        headline = "Nothing in this input could be verified. Do not act on it yet."
    elif counts_dict["unsupported"] or counts_dict["contradicted"] or counts_dict["rule_failed"]:
        decision = "needs_confirmation"
        total_flagged = counts_dict["unsupported"] + counts_dict["contradicted"] + counts_dict["rule_failed"]
        headline = f"{counts_dict['verified']} of {len(results)} items verified. {total_flagged} need your confirmation before you act."
    else:
        decision = "ready"
        headline = f"All {len(results)} items were checked against the input and hold up."

    return VerificationReport(
        decision=decision,  # type: ignore[arg-type]
        headline=headline,
        checks=results,
        counts=counts_dict,
        checks_run=checks_run,
    )


# --- Actions, gated on the report -------------------------------------------

def build_actions(extraction: SchemeExtraction, report: VerificationReport, acknowledged: set[str]) -> ActionPlan:
    flagged = {c.claim_id for c in report.checks if c.status != "verified"}
    unresolved = sorted(flagged - acknowledged)

    safe: list[str] = []
    if extraction.helpline:
        safe.append(f"Call the helpline printed in the notice: {extraction.helpline}")
    safe.append("Ask at your nearest CSC (Common Service Centre) or Block office before travelling.")

    if report.decision == "blocked":
        return ActionPlan(
            allowed=False,
            message="No action can be suggested: the input could not be read or verified.",
            unresolved=unresolved,
            steps=safe,
        )

    if unresolved:
        unresolved_checks = [c for c in report.checks if c.claim_id in unresolved]
        review_labels = ", ".join(
            f"{check.label} ({check.value})" if check.value else check.label
            for check in unresolved_checks
        )
        return ActionPlan(
            allowed=False,
            message=(
                f"Review {review_labels or str(len(unresolved)) + ' item(s)'} against the original notice "
                "or an official source before acting. Tick an item only after you have personally confirmed it."
            ),
            unresolved=unresolved,
            steps=safe,
        )

    steps: list[str] = []
    if extraction.apply_url:
        steps.append(f"Apply at the official link: {extraction.apply_url}")
    else:
        steps.append("Apply at your nearest CSC or the department office - no online link was printed in the notice.")

    # Keep what the checker verified separate from what the user vouched for.
    verified_docs, user_confirmed_docs = [], []
    for i, doc in enumerate(extraction.documents):
        if not doc.mandatory:
            continue
        if f"document:{i}" in flagged:
            user_confirmed_docs.append(doc.name)
        else:
            verified_docs.append(doc.name)
    if verified_docs:
        steps.append("Carry these documents: " + ", ".join(verified_docs))
    if user_confirmed_docs:
        steps.append("Also carry (you confirmed these yourself, the checker could not): " + ", ".join(user_confirmed_docs))
    if extraction.deadline:
        steps.append(f"Apply before {extraction.deadline}.")
    steps.extend(safe)
    if acknowledged & flagged:
        steps.append(f"You personally confirmed {len(acknowledged & flagged)} item(s) that the checker could not verify.")

    return ActionPlan(
        allowed=True,
        message="Every suggested step is backed by a checked claim from your input.",
        unresolved=[],
        steps=steps,
    )


def claims_payload(claims: list[Claim]) -> str:
    return json.dumps(
        [{"claim_id": c.claim_id, "label": c.label, "value": c.value, "quote": c.source_quote} for c in claims],
        ensure_ascii=False,
        indent=2,
    )
