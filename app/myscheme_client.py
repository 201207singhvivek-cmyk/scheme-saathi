"""Server-side adapter for the search endpoint used by the official myScheme site."""

from __future__ import annotations

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from urllib.request import Request, urlopen

from . import config


class CatalogueNotConfigured(RuntimeError):
    """Raised when a custom subscribed API Setu endpoint has no credentials."""


class CatalogueUnavailable(RuntimeError):
    """Raised when the official catalogue cannot answer a search request."""


def _items(payload):
    """Yield possible suggestion records from the documented response envelope."""
    if isinstance(payload, list):
        for entry in payload:
            yield from _items(entry)
        return
    if isinstance(payload, dict):
        name_keys = {"schemename", "scheme_name", "name", "title", "label", "suggestion"}
        if any(str(key).lower() in name_keys for key in payload):
            yield payload
            return
        for value in payload.values():
            if isinstance(value, (dict, list)):
                yield from _items(value)
        return
    if isinstance(payload, str):
        value = payload.strip()
        if not value:
            return
        if value.startswith(("[", "{")):
            try:
                yield from _items(json.loads(value))
                return
            except (json.JSONDecodeError, TypeError):
                pass
        yield value


def _find_value(value, names: set[str], depth: int = 0):
    if depth > 6:
        return ""
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in names and isinstance(child, (str, int)):
                result = str(child).strip()
                if result:
                    return result
        for child in value.values():
            found = _find_value(child, names, depth + 1)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_value(child, names, depth + 1)
            if found:
                return found
    return ""


def _official_url(record) -> str:
    direct = _find_value(record, {"url", "schemeurl", "scheme_url", "href", "officialurl"})
    if direct:
        parsed = urlparse(direct)
        host = (parsed.hostname or "").lower()
        if parsed.scheme == "https" and host in {"myscheme.gov.in", "www.myscheme.gov.in", "search.myscheme.gov.in"}:
            return direct
    slug = _find_value(record, {"slug", "schemeslug", "scheme_slug"})
    if slug and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", slug):
        return f"https://search.myscheme.gov.in/schemes/{slug}"
    return "https://search.myscheme.gov.in/search"


def normalize_suggestions(payload, limit: int = 10) -> list[dict[str, str]]:
    """Return safe, display-ready names and official links from API responses."""
    root = payload
    if isinstance(root, dict) and isinstance(root.get("data"), dict):
        data = root["data"]
        # The live response includes facets with many `label` fields. Only
        # scheme records belong in the suggestion list.
        hits = data.get("hits")
        if isinstance(hits, dict) and isinstance(hits.get("items"), list):
            root = hits["items"]
        elif isinstance(data.get("results"), list):
            root = data["results"]
        else:
            root = data
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    name_keys = {"schemename", "scheme_name", "name", "title", "label", "suggestion"}
    for item in _items(root):
        name = item.strip() if isinstance(item, str) else _find_value(item, name_keys)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"name": name[:240], "url": _official_url(item)})
        if len(normalized) >= max(1, min(limit, 12)):
            break
    return normalized


def autocomplete(query: str, language: str = "en", limit: int = 10) -> list[dict[str, str]]:
    endpoint = config.MYSCHEME_AUTOCOMPLETE_URL
    client_id = config.MYSCHEME_CLIENT_ID
    api_key = config.MYSCHEME_API_KEY
    if not endpoint:
        raise CatalogueNotConfigured

    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise CatalogueNotConfigured
    is_site_search = (
        parsed.hostname.lower() == "search.myscheme.gov.in"
        and parsed.path.rstrip("/") == "/api/apisetu/search/schemes"
    )
    if not is_site_search and (not client_id or not api_key):
        raise CatalogueNotConfigured

    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if is_site_search:
        params.update({
            "lang": language,
            "q": "[]",
            "keyword": query,
            "sort": "",
            "from": "0",
            "size": str(max(1, min(limit, 10))),
        })
    else:
        params.update({"suggest": query, "size": str(max(1, min(limit, 12))), "lang": language})
    request_url = urlunparse(parsed._replace(query=urlencode(params)))
    headers = {"Accept": "application/json, text/plain, */*"}
    if is_site_search:
        # The site rejects urllib's default user agent. This Chrome UA worked
        # for the direct GET; no browser cookies are sent.
        headers["User-Agent"] = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
        )
    else:
        headers.update({
            "X-APISETU-CLIENTID": client_id,
            "X-APISETU-APIKEY": api_key,
        })
    request = Request(
        request_url,
        headers=headers,
        method="GET",
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise CatalogueUnavailable(f"official catalogue returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise CatalogueUnavailable("official catalogue request failed") from exc

    return normalize_suggestions(payload, limit=limit)
