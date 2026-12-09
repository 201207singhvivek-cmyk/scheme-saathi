"""Invariant, safety, multi-instance, privacy, and quota tests."""

from __future__ import annotations

import io
import logging
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import config, gemini_client, main, security, sessions, verifier
from app.gemini_client import MockProcessor
from app.schemas import CriticVerdict
from tests.test_verifier import NOTICE, build_extraction

client = TestClient(main.app)


def test_assistant_is_explicitly_unavailable_without_live_gemini_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("SAATHI_MOCK", "1")
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["assistant_ready"] is False
    response = client.post("/api/assistant", json={"question": "Which scholarship can I apply for?", "language": "en", "consent": True})
    assert response.status_code == 503
    assert "offline demo mode" in response.json()["detail"]


def test_live_mode_without_key_does_not_fall_back_to_mock(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("SAATHI_MOCK", "0")
    assert config.mock_mode() is False
    res = client.post("/api/analyze", data={"text": NOTICE, "language": "en", "consent": "true"})
    assert res.status_code == 503
    assert "not configured" in res.json()["detail"]


def test_live_ai_badge_requires_a_successful_model_connection_check(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("SAATHI_MOCK", "0")
    monkeypatch.setattr(main.gemini_client, "validate_model_at_startup", lambda *_args, **_kwargs: "models/test-flash")
    with TestClient(main.app) as live_client:
        healthy = live_client.get("/api/health").json()
        assert healthy["gemini_configured"] is True
        assert healthy["live_ai"] is True
        assert healthy["assistant_ready"] is True
    assert main._gemini_connection["ready"] is False


def test_analysis_requires_explicit_privacy_consent(monkeypatch):
    monkeypatch.setenv("SAATHI_MOCK", "1")
    response = client.post("/api/analyze", data={"text": NOTICE, "language": "en"})
    assert response.status_code == 400
    assert "confirm" in response.json()["detail"]


def test_assistant_requires_explicit_privacy_consent(monkeypatch):
    response = client.post("/api/assistant", json={"question": "Find farmer support schemes", "language": "en"})
    assert response.status_code == 400
    assert "confirm" in response.json()["detail"]


def test_critic_call_is_required_and_cannot_be_skipped():
    calls = {"n": 0}

    class SpyProcessor(MockProcessor):
        def critique(self, source_text, claims):
            calls["n"] += 1
            return [
                CriticVerdict(
                    claim_id=c.claim_id,
                    verdict="unsupported" if c.claim_id == "scheme_name" else "supported",
                    reason="Missing in source" if c.claim_id == "scheme_name" else "ok",
                )
                for c in claims
            ]

    report = verifier.verify(build_extraction(), SpyProcessor(), today=date(2026, 12, 9))
    assert calls["n"] == 1, "Gate 3 adversarial critic must always run when claims exist"
    scheme_check = next(c for c in report.checks if c.claim_id == "scheme_name")
    assert scheme_check.status == "unsupported"
    assert "critic" in report.checks_run


def test_unquoted_claim_never_verified_even_if_critic_approves():
    class RubberStampProcessor(MockProcessor):
        def critique(self, source_text, claims):
            return [CriticVerdict(claim_id=c.claim_id, verdict="supported", reason="ok") for c in claims]

    extraction = build_extraction()
    extraction.documents[0].source_quote = ""  # unquoted document
    report = verifier.verify(extraction, RubberStampProcessor(), today=date(2026, 12, 9))
    doc_check = next(c for c in report.checks if c.claim_id == "document:0")
    assert doc_check.status == "unsupported"
    assert report.decision == "needs_confirmation"


def test_action_gate_is_enforced_server_side():
    # An external application domain must stay unverified until the user checks it.
    notice_with_untrusted_link = NOTICE.replace("https://example.gov.in", "https://example.com")
    res = client.post("/api/analyze", data={"text": notice_with_untrusted_link, "language": "en", "consent": "true"})
    assert res.status_code == 200
    body = res.json()
    assert body["actions"]["allowed"] is False
    flagged = [c["claim_id"] for c in body["report"]["checks"] if c["status"] != "verified"]
    assert flagged

    # Empty ack keeps lock
    r_empty = client.post("/api/acknowledge", json={"session_id": body["session_id"], "claim_ids": []})
    assert r_empty.status_code == 200
    assert r_empty.json()["actions"]["allowed"] is False

    # Unknown claim_id keeps lock
    r_bogus = client.post("/api/acknowledge", json={"session_id": body["session_id"], "claim_ids": ["document:999"]})
    assert r_bogus.status_code == 200
    assert r_bogus.json()["actions"]["allowed"] is False

    # Tampered token rejected
    tampered = body["session_id"][:-4] + "XXXX"
    r_tampered = client.post("/api/acknowledge", json={"session_id": tampered, "claim_ids": flagged})
    assert r_tampered.status_code == 404

    # Full ack unlocks
    r_ok = client.post("/api/acknowledge", json={"session_id": body["session_id"], "claim_ids": flagged})
    assert r_ok.status_code == 200
    assert r_ok.json()["actions"]["allowed"] is True


def test_stateless_hmac_token_works_across_instances():
    ex = build_extraction()
    proc = MockProcessor()
    rep = verifier.verify(ex, proc, today=date(2026, 12, 9))
    token = sessions.SessionStore().create(ex, rep, "en")

    # Separate SessionStore instance (simulating another Cloud Run container)
    other_instance = sessions.SessionStore()
    flagged = [c.claim_id for c in rep.checks if c.status != "verified"]
    sess = other_instance.acknowledge(token, flagged)
    assert sess is not None
    actions = verifier.build_actions(sess.extraction, sess.report, sess.acknowledged)
    assert actions.allowed is True


def test_no_api_key_or_google_url_in_static_files():
    for path in config.STATIC_DIR.iterdir():
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        assert "AIza" not in content, f"API key pattern found in {path.name}"
        assert "GEMINI_API_KEY" not in content, f"Key var name found in {path.name}"
        assert "generativelanguage.googleapis.com" not in content, f"Direct Google endpoint in {path.name}"
        if path.suffix == ".html":
            inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", content, flags=re.I)
            assert not inline_scripts, f"Inline <script> violates CSP in {path.name}"


def test_second_read_disagreement_downgrades_to_needs_confirmation():
    class AgreeableCritic(MockProcessor):
        def critique(self, source_text, claims):
            return [CriticVerdict(claim_id=c.claim_id, verdict="supported", reason="ok") for c in claims]

    disagreeing_read2 = (
        "MUKHYAMANTRI KISAN SAHAYATA YOJANA 2026-27\n"
        "Benefit: Rs 5000 per year, paid in two instalments.\n"
        "Eligibility: small and marginal farmers with land up to 2 hectare.\n"
        "Documents required: Aadhaar card, birth certificate.\n"
        "Last date: 15/04/2027\n"
        "Apply: https://example.gov.in/kisan-sahayata\n"
        "Helpline: 1800-123-4567"
    )
    report = verifier.verify(
        build_extraction(),
        AgreeableCritic(),
        today=date(2026, 12, 9),
        independent_text=disagreeing_read2,
    )
    assert "independent_read" in report.checks_run
    assert report.decision == "needs_confirmation"

    by_id = {c.claim_id: c for c in report.checks}
    assert by_id["benefit:0"].status == "unsupported"
    assert "Read 1:" in by_id["benefit:0"].reason and "Read 2:" in by_id["benefit:0"].reason
    assert by_id["deadline"].status == "unsupported"
    assert by_id["helpline"].status == "verified"  # 1800-123-4567 agreed in both reads!


def test_media_upload_runs_second_read_in_api(monkeypatch):
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    res = client.post(
        "/api/analyze",
        files={"file": ("notice.png", io.BytesIO(png), "image/png")},
        data={"language": "en", "consent": "true"},
    )
    assert res.status_code == 200
    body = res.json()
    assert "independent_read" in body["report"]["checks_run"]


def test_kill_switch_and_daily_cap(monkeypatch):
    monkeypatch.setenv("SAATHI_DISABLED", "1")
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "maintenance"

    r = client.post("/api/analyze", data={"text": NOTICE, "language": "en", "consent": "true"})
    assert r.status_code == 503

    monkeypatch.delenv("SAATHI_DISABLED", raising=False)
    monkeypatch.setattr(main, "daily_quota", security.DailyQuota(cap=1))
    assert client.post("/api/analyze", data={"text": NOTICE, "language": "en", "consent": "true"}).status_code == 200
    assert client.post("/api/analyze", data={"text": NOTICE, "language": "en", "consent": "true"}).status_code == 429


def test_no_pii_or_document_content_in_logs(caplog):
    secret_notice = NOTICE + "\nApplicant Aadhaar: 1234 5678 9012\nPhone: 9876543210\nEmail: kisan@example.com"
    with caplog.at_level(logging.INFO, logger="scheme_saathi"):
        res = client.post("/api/analyze", data={"text": secret_notice, "language": "en", "consent": "true"})
    assert res.status_code == 200
    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "1234 5678 9012" not in joined
    assert "9876543210" not in joined
    assert "kisan@example.com" not in joined
    assert "MUKHYAMANTRI" not in joined


def test_startup_model_validation_and_error_mapping():
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        gemini_client.validate_model_at_startup("", "gemini-3.8-flash")

    class FakeErr(Exception):
        def __init__(self, code):
            super().__init__(f"status {code}")
            self.code = code

    class FakeModels:
        def get(self, model):
            raise FakeErr(404)

    class FakeClient:
        models = FakeModels()

    with pytest.raises(RuntimeError, match="404"):
        gemini_client.validate_model_at_startup("fake-key", "gemini-missing", client=FakeClient())

    assert "HTTP 400" in gemini_client._describe(FakeErr(400), "m")
    assert "HTTP 403" in gemini_client._describe(FakeErr(403), "m")
    assert "HTTP 404" in gemini_client._describe(FakeErr(404), "m")
    assert "HTTP 429" in gemini_client._describe(FakeErr(429), "m")


def test_privacy_page_and_report_endpoint():
    p = client.get("/privacy")
    assert p.status_code == 200
    assert "Scheme Saathi gives information, not a government decision" in p.text
    assert "default-src 'self'" in p.headers["content-security-policy"]

    ok = client.post("/api/report", json={"claim_id": "deadline", "reason": "wrong_date"})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    bad = client.post("/api/report", json={"claim_id": "deadline", "reason": "my aadhaar is 1234"})
    assert bad.status_code == 400
