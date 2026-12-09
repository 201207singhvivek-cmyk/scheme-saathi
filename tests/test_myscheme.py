"""Official myScheme autocomplete integration tests."""

from __future__ import annotations

import io
import json
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app import config, main, myscheme_client


client = TestClient(main.app)


def test_autocomplete_requires_server_side_api_setu_configuration(monkeypatch):
    monkeypatch.setattr(config, "MYSCHEME_AUTOCOMPLETE_URL", "")
    monkeypatch.setattr(config, "MYSCHEME_CLIENT_ID", "")
    monkeypatch.setattr(config, "MYSCHEME_API_KEY", "")
    monkeypatch.setattr(main.limiter, "allow", lambda _ip: True)

    response = client.get("/api/schemes/autocomplete", params={"q": "farmer"})

    assert response.status_code == 503
    assert "API Setu" in response.json()["detail"]


def test_autocomplete_returns_official_suggestions_without_gemini(monkeypatch):
    monkeypatch.setattr(main.limiter, "allow", lambda _ip: True)
    monkeypatch.setattr(
        main.gemini_client,
        "get_processor",
        lambda: (_ for _ in ()).throw(AssertionError("scheme search must not call Gemini")),
    )
    monkeypatch.setattr(
        main.myscheme_client,
        "autocomplete",
        lambda query, language, limit: [{"name": "PM Kisan Support", "url": "https://search.myscheme.gov.in/schemes/pm-kisan"}],
    )

    response = client.get("/api/schemes/autocomplete", params={"q": "farmer", "lang": "en"})

    assert response.status_code == 200
    assert response.json() == {
        "source": "myScheme",
        "schemes": [{"name": "PM Kisan Support", "url": "https://search.myscheme.gov.in/schemes/pm-kisan"}],
    }


def test_api_setu_request_uses_documented_headers_and_query(monkeypatch):
    monkeypatch.setattr(config, "MYSCHEME_AUTOCOMPLETE_URL", "https://api.example.gov.in/search/v6/autocomplete")
    monkeypatch.setattr(config, "MYSCHEME_CLIENT_ID", "test-client")
    monkeypatch.setattr(config, "MYSCHEME_API_KEY", "test-api-key")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["client_id"] = request.get_header("X-apisetu-clientid")
        captured["api_key"] = request.get_header("X-apisetu-apikey")
        captured["timeout"] = timeout
        return io.BytesIO(json.dumps({
            "status": "Success",
            "statusCode": 200,
            "data": {"suggestions": [{"schemeName": "PM Kisan Support", "slug": "pm-kisan"}]},
        }).encode("utf-8"))

    monkeypatch.setattr(myscheme_client, "urlopen", fake_urlopen)

    result = myscheme_client.autocomplete("farmer support", language="en", limit=8)

    params = parse_qs(urlparse(captured["url"]).query)
    assert params == {"suggest": ["farmer support"], "size": ["8"], "lang": ["en"]}
    assert captured["client_id"] == "test-client"
    assert captured["api_key"] == "test-api-key"
    assert captured["timeout"] == 8
    assert result == [{"name": "PM Kisan Support", "url": "https://search.myscheme.gov.in/schemes/pm-kisan"}]


def test_autocomplete_rejects_non_official_result_links():
    result = myscheme_client.normalize_suggestions({"data": [{"name": "Scholarship", "url": "https://malicious.example/redirect"}]})

    assert result == [{"name": "Scholarship", "url": "https://search.myscheme.gov.in/search"}]
