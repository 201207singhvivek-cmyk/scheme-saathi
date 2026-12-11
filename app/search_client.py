"""Tavily search adapter for official Indian government scheme sources."""

from __future__ import annotations

from urllib.parse import urlparse

from . import config


class SearchNotConfigured(RuntimeError):
    """Raised when the server has no Tavily API key."""


class SearchRateLimited(RuntimeError):
    """Raised when Tavily has rejected a request due to its usage limits."""


class SearchUnavailable(RuntimeError):
    """Raised when the search provider cannot return usable results."""


def _official_gov_url(value: object) -> str:
    if not isinstance(value, str):
        return ""
    url = value.strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and (host == "gov.in" or host.endswith(".gov.in"))
    ):
        return url
    return ""


def search_official_sources(query: str, limit: int = 8) -> list[dict[str, str]]:
    """Search Tavily and return only HTTPS results hosted on .gov.in domains."""
    if not config.TAVILY_API_KEY:
        raise SearchNotConfigured

    try:
        from tavily import TavilyClient
        from tavily.errors import ForbiddenError, InvalidAPIKeyError, UsageLimitExceededError
    except ImportError as exc:
        raise SearchUnavailable("Tavily SDK is not installed") from exc

    try:
        with TavilyClient(api_key=config.TAVILY_API_KEY) as client:
            result = client.search(
                query=query[:399],
                search_depth="basic",
                max_results=max(1, min(limit, 8)),
                include_domains=["gov.in", "*.gov.in"],
                include_answer=False,
                include_raw_content=False,
                timeout=15,
            )
    except UsageLimitExceededError as exc:
        raise SearchRateLimited("Tavily search usage limit reached") from exc
    except (InvalidAPIKeyError, ForbiddenError) as exc:
        raise SearchUnavailable("Tavily credentials are invalid or not permitted") from exc
    except Exception as exc:
        raise SearchUnavailable("Tavily search request failed") from exc

    if not isinstance(result, dict):
        raise SearchUnavailable("Tavily returned an invalid response")

    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in result.get("results", []):
        if not isinstance(item, dict):
            continue
        url = _official_gov_url(item.get("url"))
        title = item.get("title")
        content = item.get("content")
        if not url or url in seen or not isinstance(content, str) or not content.strip():
            continue
        seen.add(url)
        host = urlparse(url).hostname or "gov.in"
        source = {
            "title": str(title or host)[:240],
            "url": url,
            "content": content.strip()[:1800],
        }
        published_date = item.get("published_date")
        if isinstance(published_date, str) and published_date.strip():
            source["published_date"] = published_date.strip()[:40]
        normalized.append(source)
        if len(normalized) >= max(1, min(limit, 8)):
            break
    return normalized
