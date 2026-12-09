"""Pydantic models. These double as the Gemini response schema and the API contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ClaimItem(BaseModel):
    text: str = Field(description="One benefit or one eligibility condition, in the output language.")
    source_quote: str = Field(
        description="Verbatim substring of source_text that states this. Empty string if the input does not state it."
    )


class DocumentItem(BaseModel):
    name: str = Field(description="One document the applicant must bring.")
    mandatory: bool = Field(description="True if the input says it is required, false if only suggested.")
    source_quote: str = Field(description="Verbatim substring of source_text naming this document. Empty string if not stated.")


class SchemeExtraction(BaseModel):
    """What the model read out of one messy input."""

    source_text: str = Field(
        description="Exact transcription of the input in its original language (OCR or speech-to-text). Never translate or summarise here."
    )
    language: str = Field(description="BCP-47 code of the input, for example hi-IN, en-IN, ta-IN.")
    scheme_name: str = Field(description="Name of the scheme or entitlement. Empty string if the input does not name one.")
    scheme_name_quote: str = Field(description="Verbatim substring of source_text naming the scheme.")
    summary: str = Field(description="Two sentences on what the scheme gives and to whom.")
    summary_quote: str = Field(description="Verbatim substring of source_text that supports the summary.")
    benefits: list[ClaimItem]
    eligibility: list[ClaimItem]
    documents: list[DocumentItem]
    deadline: str = Field(description="Last date to apply as YYYY-MM-DD. Empty string if no date is stated.")
    deadline_quote: str = Field(description="Verbatim substring of source_text containing the date.")
    apply_url: str = Field(description="Application URL as printed in the input. Empty string if none.")
    apply_url_quote: str = Field(description="Verbatim substring of source_text containing the URL.")
    helpline: str = Field(description="Helpline number as printed. Empty string if none.")
    helpline_quote: str = Field(description="Verbatim substring of source_text containing the helpline.")
    missing_info: list[str] = Field(
        description="Things a citizen would need that this input does not say (office address, fee, etc.)."
    )


class CriticVerdict(BaseModel):
    claim_id: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    reason: str


class CriticResponse(BaseModel):
    verdicts: list[CriticVerdict]


class Claim(BaseModel):
    """Flattened field, the unit the verifier judges."""

    claim_id: str
    label: str
    value: str
    source_quote: str = ""


Status = Literal["verified", "unsupported", "contradicted", "rule_failed"]


class FieldCheck(BaseModel):
    claim_id: str
    label: str
    value: str
    status: Status
    reason: str
    source_quote: str = ""
    grounding: float = 0.0


class VerificationReport(BaseModel):
    decision: Literal["ready", "needs_confirmation", "blocked"]
    headline: str
    checks: list[FieldCheck]
    counts: dict[str, int]
    checks_run: list[str]


class ActionPlan(BaseModel):
    allowed: bool
    message: str
    unresolved: list[str]
    steps: list[str]


class AnalyzeResponse(BaseModel):
    session_id: str
    extraction: SchemeExtraction
    report: VerificationReport
    actions: ActionPlan
    meta: dict
