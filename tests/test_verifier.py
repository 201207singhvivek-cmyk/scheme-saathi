"""Tests for the verification layer and the API surface, all offline."""

from __future__ import annotations

import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import pii, rules, security, verifier
from app.gemini_client import MockProcessor
from app.main import app
from app.schemas import Claim, ClaimItem, DocumentItem, SchemeExtraction

NOTICE = """MUKHYAMANTRI KISAN SAHAYATA YOJANA 2026-27
Benefit: Rs 6000 per year, paid in three instalments of Rs 2000.
Eligibility: small and marginal farmers with land up to 2 hectare.
Documents required: Aadhaar card, land record (khasra), bank passbook.
Last date: 31/03/2027
Apply: https://example.gov.in/kisan-sahayata
Helpline: 1800-123-4567"""


def build_extraction(**overrides) -> SchemeExtraction:
    base = dict(
        source_text=NOTICE,
        language="en-IN",
        scheme_name="MUKHYAMANTRI KISAN SAHAYATA YOJANA 2026-27",
        scheme_name_quote="MUKHYAMANTRI KISAN SAHAYATA YOJANA 2026-27",
        summary="Rs 6000 per year for small farmers.",
        summary_quote="Benefit: Rs 6000 per year, paid in three instalments of Rs 2000.",
        benefits=[ClaimItem(text="Rs 6000 per year", source_quote="Rs 6000 per year")],
        eligibility=[ClaimItem(text="land up to 2 hectare", source_quote="land up to 2 hectare")],
        documents=[DocumentItem(name="Aadhaar card", mandatory=True, source_quote="Aadhaar card")],
        deadline="2027-03-31",
        deadline_quote="31/03/2027",
        apply_url="https://example.gov.in/kisan-sahayata",
        apply_url_quote="https://example.gov.in/kisan-sahayata",
        helpline="1800-123-4567",
        helpline_quote="1800-123-4567",
        missing_info=[],
    )
    base.update(overrides)
    return SchemeExtraction(**base)


# --- gate 2: grounding ------------------------------------------------------

def test_exact_quote_is_fully_grounded():
    assert verifier.quote_support("Aadhaar card", NOTICE) == 1.0


def test_paraphrased_quote_fails_grounding():
    score = verifier.quote_support("Aadhaar card and a self attested photograph", NOTICE)
    assert score < 0.78


def test_devanagari_quote_is_grounded():
    source = "मुख्यमंत्री किसान सहायता योजना के लिए आधार कार्ड आवश्यक है।"
    assert verifier.quote_support("आधार कार्ड आवश्यक है", source) == 1.0


def test_empty_quote_scores_zero():
    assert verifier.quote_support("", NOTICE) == 0.0


# --- gate 4: rules ----------------------------------------------------------

def test_past_deadline_fails():
    findings = rules.check(build_extraction(deadline="2020-01-01"), today=date(2026, 12, 9))
    deadline = [f for f in findings if f.claim_id == "deadline"][0]
    assert deadline.ok is False
    assert "passed" in deadline.reason


def test_future_deadline_passes():
    findings = rules.check(build_extraction(), today=date(2026, 12, 9))
    deadline = [f for f in findings if f.claim_id == "deadline"][0]
    assert deadline.ok is True


def test_unparseable_deadline_fails():
    findings = rules.check(build_extraction(deadline="soon after the monsoon"), today=date(2026, 12, 9))
    deadline = [f for f in findings if f.claim_id == "deadline"][0]
    assert deadline.ok is False


def test_non_official_link_fails():
    findings = rules.check(build_extraction(apply_url="https://kisan-yojana-apply.example.com"))
    link = [f for f in findings if f.claim_id == "apply_url"][0]
    assert link.ok is False


def test_http_link_fails():
    findings = rules.check(build_extraction(apply_url="http://pmkisan.gov.in/apply"))
    link = [f for f in findings if f.claim_id == "apply_url"][0]
    assert link.ok is False


def test_date_parser_handles_indian_formats():
    assert rules.parse_date("31/03/2027") == date(2027, 3, 31)
    assert rules.parse_date("31 March 2027") == date(2027, 3, 31)
    assert rules.parse_date("31st March 2027") == date(2027, 3, 31)
    assert rules.parse_date("2027-03-31") == date(2027, 3, 31)
    assert rules.parse_date("") is None


# --- the whole pipeline -----------------------------------------------------

def test_invented_document_is_caught_and_blocks_action():
    processor = MockProcessor()
    extraction = processor.extract(text=NOTICE, data=None, mime=None, language="English")
    # Model an unsupported claim explicitly. The demo extractor itself must not
    # inject fabricated user-facing requirements just to exercise the gate.
    extraction.documents.append(DocumentItem(name="Ration card copy", mandatory=True, source_quote=""))
    report = verifier.verify(extraction, processor, today=date(2026, 12, 9))

    ungrounded = [c for c in report.checks if c.value == "Ration card copy"]
    assert ungrounded, "an invented document should be present in this test fixture"
    assert ungrounded[0].status != "verified"

    actions = verifier.build_actions(extraction, report, acknowledged=set())
    assert actions.allowed is False
    assert "document" in " ".join(actions.unresolved)


def test_acknowledging_flagged_items_unlocks_next_steps():
    processor = MockProcessor()
    extraction = processor.extract(text=NOTICE, data=None, mime=None, language="English")
    report = verifier.verify(extraction, processor, today=date(2026, 12, 9))
    flagged = {c.claim_id for c in report.checks if c.status != "verified"}
    actions = verifier.build_actions(extraction, report, acknowledged=flagged)
    assert actions.allowed is True
    assert any("Apply before" in s for s in actions.steps)


def test_contradicted_claim_is_not_verified():
    class ContradictingProcessor(MockProcessor):
        def critique(self, source_text, claims):
            from app.schemas import CriticVerdict
            return [CriticVerdict(claim_id=c.claim_id, verdict="contradicted", reason="Source says otherwise.")
                    for c in claims]

    report = verifier.verify(build_extraction(), ContradictingProcessor(), today=date(2026, 12, 9))
    assert report.counts["contradicted"] > 0
    assert report.counts["verified"] == 0
    assert report.decision == "blocked"  # nothing survived, so nothing may be suggested


def test_one_contradiction_holds_the_rest_for_confirmation():
    class MostlyAgreeable(MockProcessor):
        def critique(self, source_text, claims):
            from app.schemas import CriticVerdict
            out = []
            for c in claims:
                bad = c.claim_id == "document:0"
                out.append(CriticVerdict(claim_id=c.claim_id,
                                         verdict="contradicted" if bad else "supported",
                                         reason="Source names a different document." if bad else "ok"))
            return out

    report = verifier.verify(build_extraction(), MostlyAgreeable(), today=date(2026, 12, 9))
    assert report.decision == "needs_confirmation"
    actions = verifier.build_actions(build_extraction(), report, acknowledged=set())
    assert actions.allowed is False
    assert actions.unresolved == ["document:0"]


def test_unreadable_input_is_blocked():
    processor = MockProcessor()
    extraction = processor.extract(text="hmm", data=None, mime=None, language="English")
    report = verifier.verify(extraction, processor)
    assert report.decision == "blocked"


def test_all_grounded_claims_are_ready():
    class AgreeableProcessor(MockProcessor):
        def critique(self, source_text, claims):
            from app.schemas import CriticVerdict
            return [CriticVerdict(claim_id=c.claim_id, verdict="supported", reason="ok") for c in claims]

    report = verifier.verify(build_extraction(), AgreeableProcessor(), today=date(2026, 12, 9))
    assert report.decision == "ready"
    assert report.counts["verified"] == len(report.checks)


# --- privacy and upload safety ---------------------------------------------

def test_pii_is_masked():
    masked, counts = pii.mask("Aadhaar 1234 5678 9012, call 9876543210 or mail a.b@example.com")
    assert "1234 5678 9012" not in masked
    assert "9876543210" not in masked
    assert "a.b@example.com" not in masked
    assert counts["aadhaar"] == 1 and counts["phone"] == 1 and counts["email"] == 1


def test_sniff_rejects_text_file():
    with pytest.raises(security.UploadError):
        security.validate_upload(b"just some text, not a document", "image/jpeg")


def test_sniff_accepts_png():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    assert security.validate_upload(png, None) == "image/png"


def test_sniff_accepts_pdf():
    assert security.validate_upload(b"%PDF-1.7\n...", "application/pdf") == "application/pdf"


def test_oversized_upload_is_rejected():
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (9 * 1024 * 1024)
    with pytest.raises(security.UploadError) as exc:
        security.validate_upload(big, "image/png")
    assert "too large" in str(exc.value)


# --- API --------------------------------------------------------------------

client = TestClient(app)


def test_health():
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["mock"] is True


def test_analyze_text_roundtrip():
    notice_with_untrusted_link = NOTICE.replace("https://example.gov.in", "https://example.com")
    res = client.post("/api/analyze", data={"text": notice_with_untrusted_link, "language": "en", "consent": "true"})
    assert res.status_code == 200
    body = res.json()
    assert body["report"]["decision"] in {"ready", "needs_confirmation"}
    assert body["actions"]["allowed"] is False
    assert body["session_id"]


def test_acknowledge_unlocks_actions():
    notice_with_untrusted_link = NOTICE.replace("https://example.gov.in", "https://example.com")
    body = client.post("/api/analyze", data={"text": notice_with_untrusted_link, "language": "en", "consent": "true"}).json()
    flagged = [c["claim_id"] for c in body["report"]["checks"] if c["status"] != "verified"]
    res = client.post("/api/acknowledge", json={"session_id": body["session_id"], "claim_ids": flagged})
    assert res.status_code == 200
    assert res.json()["actions"]["allowed"] is True


def test_acknowledge_unknown_session_is_404():
    res = client.post("/api/acknowledge", json={"session_id": "nope", "claim_ids": []})
    assert res.status_code == 404


def test_analyze_rejects_unsupported_file():
    res = client.post("/api/analyze", files={"file": ("note.txt", io.BytesIO(b"hello world, a plain text file"), "text/plain")}, data={"consent": "true"})
    assert res.status_code == 415


def test_analyze_requires_input():
    assert client.post("/api/analyze", data={"text": "", "consent": "true"}).status_code == 400


def test_security_headers_present():
    res = client.get("/")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert res.headers["cache-control"] == "no-store"
