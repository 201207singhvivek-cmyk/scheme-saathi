"""Gemini access. Two processors share one interface: the real one and the offline stub."""

from __future__ import annotations

import json
import re
from typing import Protocol

from . import config
from .prompts import (
    CRITIC_SYSTEM,
    EXTRACTION_SYSTEM,
    EXTRACTION_USER,
    INDEPENDENT_READ_SYSTEM,
    INDEPENDENT_READ_USER,
    critic_user,
)
from .schemas import Claim, ClaimItem, CriticResponse, DocumentItem, SchemeExtraction
from .verifier import claims_payload


class ProcessorError(RuntimeError):
    """Carries a message that is safe to show the user, plus the upstream status."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Processor(Protocol):
    def extract(self, *, text: str, data: bytes | None, mime: str | None, language: str) -> SchemeExtraction: ...
    def critique(self, source_text: str, claims: list[Claim]) -> list: ...
    def independent_read(self, *, data: bytes, mime: str | None) -> str: ...


class GeminiProcessor:
    def __init__(self, api_key: str, model: str = config.GEMINI_MODEL):
        from google import genai  # imported lazily so mock mode needs no SDK

        self.model = model
        self.client = genai.Client(api_key=api_key)

    def extract(self, *, text: str, data: bytes | None, mime: str | None, language: str) -> SchemeExtraction:
        from google.genai import types

        parts: list = []
        if data:
            parts.append(types.Part.from_bytes(data=data, mime_type=mime or "application/octet-stream"))
        instruction = EXTRACTION_USER
        if text:
            instruction += "\n\nThe pasted message is:\n---\n" + text + "\n---"
        parts.append(types.Part.from_text(text=instruction))

        cfg = types.GenerateContentConfig(
            system_instruction=EXTRACTION_SYSTEM.format(language=language),
            response_mime_type="application/json",
            response_schema=SchemeExtraction,
            temperature=0.0,
            max_output_tokens=config.MAX_OUTPUT_TOKENS_EXTRACT,
        )
        try:
            response = self.client.models.generate_content(model=self.model, contents=parts, config=cfg)
        except Exception as exc:  # surface the upstream status, never swallow it
            raise ProcessorError(_describe(exc, self.model), _status_of(exc)) from exc

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, SchemeExtraction):
            return parsed
        raw = getattr(response, "text", None)
        if not raw:
            raise ProcessorError("Gemini returned an empty response. Please try again.")
        try:
            return SchemeExtraction.model_validate_json(raw)
        except Exception as exc:
            raise ProcessorError("Gemini returned JSON that did not match the schema. Please try again.") from exc

    def independent_read(self, *, data: bytes, mime: str | None) -> str:
        """Second independent OCR/ASR pass using a plain transcription prompt."""
        from google.genai import types

        parts = [
            types.Part.from_bytes(data=data, mime_type=mime or "application/octet-stream"),
            types.Part.from_text(text=INDEPENDENT_READ_USER),
        ]
        cfg = types.GenerateContentConfig(
            system_instruction=INDEPENDENT_READ_SYSTEM,
            temperature=0.0,
            max_output_tokens=config.MAX_OUTPUT_TOKENS_READ2,
        )
        try:
            response = self.client.models.generate_content(model=self.model, contents=parts, config=cfg)
        except Exception as exc:
            raise ProcessorError(_describe(exc, self.model), _status_of(exc)) from exc
        return (getattr(response, "text", None) or "").strip()

    def critique(self, source_text: str, claims: list[Claim]) -> list:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            system_instruction=CRITIC_SYSTEM,
            response_mime_type="application/json",
            response_schema=CriticResponse,
            temperature=0.0,
            max_output_tokens=config.MAX_OUTPUT_TOKENS_CRITIC,
        )
        prompt = critic_user(source_text, claims_payload(claims))
        try:
            response = self.client.models.generate_content(model=self.model, contents=[prompt], config=cfg)
        except Exception as exc:
            raise ProcessorError(_describe(exc, self.model), _status_of(exc)) from exc
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, CriticResponse):
            return parsed.verdicts
        raw = getattr(response, "text", "") or ""
        return CriticResponse.model_validate_json(raw).verdicts


def _status_of(exc: Exception) -> int | None:
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _describe(exc: Exception, model: str = config.GEMINI_MODEL) -> str:
    status = _status_of(exc)
    text = str(exc).strip().replace("\n", " ")[:300]
    if status == 400:
        return f"Gemini could not read this request or file format (HTTP 400). Try a clearer photo or shorter input."
    if status in (401, 403):
        return f"Gemini rejected the API key or permission for '{model}' (HTTP {status}). Check GEMINI_API_KEY and API restrictions."
    if status == 429:
        return "Gemini rate limit or quota reached (HTTP 429). Please wait a minute or raise the project quota."
    if status == 404:
        return f"Gemini could not find the model '{model}' (HTTP 404). Set GEMINI_MODEL to a current Flash model id."
    return f"Gemini call failed ({status or 'no status'}): {text}"


def validate_model_at_startup(api_key: str, model: str = config.GEMINI_MODEL, client=None) -> str:
    """Verify GEMINI_API_KEY and GEMINI_MODEL once at boot instead of failing on a user request."""
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set and SAATHI_MOCK is disabled. "
            "Set GEMINI_API_KEY (or set SAATHI_MOCK=1 for offline demo mode)."
        )
    if client is None:
        from google import genai
        client = genai.Client(api_key=api_key)
    try:
        info = client.models.get(model=model)
    except Exception as exc:
        raise RuntimeError(f"Startup model check failed: {_describe(exc, model)}") from exc
    return str(getattr(info, "name", None) or model)


# --- Offline stub -----------------------------------------------------------
# Deterministic, no network. Lets the verifier, the UI and the tests run without
# a key, and it keeps every extracted claim grounded in the supplied text.

_DOC_WORDS = (
    "aadhaar", "aadhar", "bank", "ration", "land", "khasra", "income", "caste",
    "domicile", "photo", "passbook", "certificate", "mool", "niwas", "aay", "kagaz",
    # Indic script variants so the offline stub is usable in a multilingual demo
    "\u0906\u0927\u093e\u0930", "\u092c\u0948\u0902\u0915", "\u092c\u0948\u0902\u0915", "\u0930\u093e\u0936\u0928", "\u0930\u0947\u0936\u0928",
    "\u092d\u0942\u092e\u093f", "\u0916\u0938\u0930\u093e", "\u0906\u092f", "\u0906\u0935\u0915", "\u091c\u093e\u0924\u093f", "\u092a\u093e\u0938\u092c\u0941\u0915",
    "\u092a\u094d\u0930\u092e\u093e\u0923", "\u0928\u093f\u0935\u093e\u0938", "\u0930\u0939\u093f\u0935\u093e\u0938\u0940", "\u0926\u093e\u0916\u0932\u093e", "\u0915\u093e\u0917\u0926", "\u092a\u0941\u0930\u093e\u0935\u093e",
    "\u0b86\u0ba4\u0bbe\u0bb0\u0bcd", "\u0bb5\u0b99\u0bcd\u0b95\u0bbf", "\u0bb0\u0bc7\u0bb7\u0ba9\u0bcd", "\u0ba8\u0bbf\u0bb2\u0bae\u0bcd", "\u0b9a\u0bbe\u0ba9\u0bcd\u0bb1\u0bc1", "\u0bb5\u0bb0\u0bc1\u0bae\u0bbe\u0ba9\u0bae\u0bcd",
    "\u0baa\u0bbe\u0bb8\u0bcd\u0baa\u0bc1\u0b95\u0bcd", "\u0b9a\u0bbe\u0ba4\u0bbf", "\u0bae\u0bbe\u0bb0\u0bcd\u0b95\u0bcd",
    "\u0a86\u0aa7\u0abe\u0ab0", "\u0aac\u0ac7\u0a82\u0a95", "\u0ab0\u0abe\u0ab6\u0aa8", "\u0a9c\u0aae\u0ac0\u0aa8", "\u0a86\u0ab5\u0a95", "\u0aa6\u0abe\u0a96\u0ab2\u0acb",
    "\u0aa6\u0ab8\u0acd\u0aa4\u0abe\u0ab5\u0ac7\u0a9c", "\u0a95\u0abe\u0a97\u0ab3", "\u0aaa\u0ac1\u0ab0\u0abe\u0ab5\u0acb",
)

_DOC_LINE_MARKERS = (
    "document", "documents", "papers", "kagaz",
    "\u0926\u0938\u094d\u0924\u093e\u0935\u0947\u091c", "\u0915\u093e\u0917\u0926\u092a\u0924\u094d\u0930", "\u0915\u093e\u0917\u0926\u092a\u0924\u094d\u0930\u0947",
    "\u0b86\u0bb5\u0ba3", "\u0aa6\u0ab8\u0acd\u0aa4\u0abe\u0ab5\u0ac7\u0a9c",
)


_MOCK_MEDIA_TEXT = (
    "Scheme: PM-KISAN Samman Nidhi (PM-KISAN)\n"
    "Benefit: Rs 6000 per year per farmer family, paid in three equal instalments.\n"
    "Eligibility: Landholding farmer families with cultivable land recorded in their name, subject to exclusions in the official guidelines.\n"
    "Documents and enrollment information: Aadhaar number, bank account details, land records.\n"
    "Check the official portal for current state requirements.\n"
    "Official information and registration: https://pmkisan.gov.in/"
)


class MockProcessor:
    def __init__(self, model: str = "mock"):
        self.model = model

    def independent_read(self, *, data: bytes, mime: str | None) -> str:
        return _MOCK_MEDIA_TEXT if data else ""

    def extract(self, *, text: str, data: bytes | None, mime: str | None, language: str) -> SchemeExtraction:
        source = (text or "").strip()
        if not source:
            if data:
                source = _MOCK_MEDIA_TEXT
            else:
                return SchemeExtraction(
                    source_text="", language="en-IN", scheme_name="", scheme_name_quote="",
                    summary="", summary_quote="", benefits=[], eligibility=[], documents=[],
                    deadline="", deadline_quote="", apply_url="", apply_url_quote="",
                    helpline="", helpline_quote="", missing_info=["No input was received."],
                )

        lines = [ln.strip() for ln in source.splitlines() if ln.strip()]
        lower = source.lower()

        name = ""
        name_quote = ""
        for ln in lines:
            if re.search(
                r"yojana|scheme|mission|abhiyan|scholarship|pension|bima|awas"
                r"|\u092f\u094b\u091c\u0928\u093e|\u092f\u094b\u091c\u0928\u0947|\u0905\u0928\u094d\u0928|\u0ba4\u0bbf\u0b9f\u0bcd\u0b9f\u0bae\u0bcd|\u0aaf\u0acb\u0a9c\u0aa8\u0abe",
                ln,
                re.I,
            ):
                name = re.sub(r"^scheme\s*:\s*", "", ln, flags=re.I)[:120]
                name_quote = ln
                break

        docs: list[DocumentItem] = []
        doc_line = next((ln for ln in lines if any(m in ln.lower() for m in _DOC_LINE_MARKERS)), "")
        if doc_line:
            body = re.split(r":|\uff1a", doc_line, maxsplit=1)[-1]
            for chunk in re.split(r",| and | aur | \u0914\u0930 |\u0bae\u0bb1\u0bcd\u0bb1\u0bc1\u0bae\u0bcd |\u0a85\u0aa8\u0ac7 ", body):
                chunk = chunk.strip(" .-\u0964")
                if chunk and any(w in chunk.lower() for w in _DOC_WORDS) and len(chunk) < 60:
                    docs.append(DocumentItem(name=chunk, mandatory=True, source_quote=chunk))
        docs = docs[:6]

        eligibility: list[ClaimItem] = []
        for ln in lines:
            if re.search(r"eligib|patra|qualif|hectare|income|age", ln, re.I):
                eligibility.append(ClaimItem(text=ln[:160], source_quote=ln))

        benefits: list[ClaimItem] = []
        for ln in lines:
            if re.search(r"benefit|\u20b9|\brs\.?\s*\d|\brupees?\b|\bamount\b|\bget\b|\bmilega\b", ln, re.I):
                benefits.append(ClaimItem(text=ln[:160], source_quote=ln))

        deadline = ""
        deadline_quote = ""
        m = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})", source)
        if m:
            deadline_quote = m.group(1)
            parts = re.split(r"[/-]", deadline_quote)
            if len(parts[0]) == 4:
                deadline = deadline_quote
            else:
                deadline = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"

        url = ""
        url_quote = ""
        m = re.search(r"https?://[^\s]+", source)
        if m:
            url, url_quote = m.group(0).rstrip(".,"), m.group(0).rstrip(".,")

        helpline = ""
        helpline_quote = ""
        m = re.search(r"(\+?91[-\s]?)?(1800[-\s]?\d{3}[-\s]?\d{4}|[6-9]\d{9})", source)
        if m:
            helpline, helpline_quote = m.group(0), m.group(0)

        return SchemeExtraction(
            source_text=source,
            language="hi-IN" if re.search(r"[\u0900-\u097F]", source) else "en-IN",
            scheme_name=name or "Scheme (name not printed)",
            scheme_name_quote=name_quote,
            summary=(benefits[0].text if benefits else (lines[0][:200] if lines else "")),
            summary_quote=(benefits[0].source_quote if benefits else (lines[0] if lines else "")),
            benefits=benefits[:4],
            eligibility=eligibility[:4],
            documents=docs,
            deadline=deadline,
            deadline_quote=deadline_quote,
            apply_url=url,
            apply_url_quote=url_quote,
            helpline=helpline,
            helpline_quote=helpline_quote,
            missing_info=["Office address is not printed in this notice."] if "address" not in lower else [],
        )

    def critique(self, source_text: str, claims: list[Claim]) -> list:
        """Heuristic stand-in for the adversarial pass: no quote -> unsupported,
        a number that is absent from the source -> contradicted."""
        from .schemas import CriticVerdict

        out: list[CriticVerdict] = []
        source_numbers = set(re.findall(r"\d+", source_text))
        for claim in claims:
            if not claim.source_quote.strip():
                out.append(CriticVerdict(claim_id=claim.claim_id, verdict="unsupported",
                                         reason="The input never states this."))
                continue
            missing = set(re.findall(r"\d+", claim.value)) - source_numbers
            if missing and not set(re.findall(r"\d+", claim.source_quote)) >= missing:
                out.append(CriticVerdict(claim_id=claim.claim_id, verdict="contradicted",
                                         reason=f"The number {sorted(missing)[0]} does not appear in the input."))
                continue
            out.append(CriticVerdict(claim_id=claim.claim_id, verdict="supported",
                                     reason="Stated in the quoted line."))
        return out


def get_processor() -> Processor:
    if config.mock_mode():
        return MockProcessor()
    return GeminiProcessor(config.api_key())


def describe_mode() -> dict:
    return {
        "mock": config.mock_mode(),
        "model": "mock" if config.mock_mode() else config.GEMINI_MODEL,
        "version": config.BUILD_VERSION,
        "build": config.BUILD_STAMP,
    }
