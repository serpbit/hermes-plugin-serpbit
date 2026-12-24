"""Serpbit Google search for Hermes' ``web_search`` (``web.search_backend: serpbit``).

One call reads one Google results page, about ten results, and costs 3 Serpbit credits; failed calls are
free. The page is Google's phone page: its links come as the sites' own addresses, where the desktop page
now gives signed-out visitors many links through Google's redirect.

    GET /v1/search?q=...&device=mobile&gl=..&hl=..
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

import httpx

from agent.ssl_verify import resolve_httpx_verify
from agent.web_search_provider import WebSearchProvider, get_provider_env

from . import _api

logger = logging.getLogger(__name__)

# Google gives at most ten results a page, and Serpbit bills each page, so one page is all a call asks for.
_RESULT_LIMIT_CAP = 10
_SEARCH_TIMEOUT_SECONDS = 60


def _is_google_redirect(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return host.startswith(("google.", "www.google.")) and parts.path in ("/goto", "/url")


def _rows(organic: Any, limit: int) -> list[dict[str, Any]]:
    """Serpbit's ``organic[]`` as Hermes' search rows. A result still on Google's redirect is left out: an
    agent can't open it."""
    if not isinstance(organic, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in organic:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        if not url.startswith(("https://", "http://")) or _is_google_redirect(url):
            continue
        rows.append({
            "title": str(item.get("title") or ""),
            "url": url,
            "description": str(item.get("snippet") or ""),
            "position": len(rows) + 1,
        })
        if len(rows) >= limit:
            break
    return rows


class SerpbitWebSearchProvider(WebSearchProvider):
    """Serpbit: Google's results for ``web_search``. Search only; extract stays with another backend."""

    @property
    def name(self) -> str:
        return "serpbit"

    @property
    def display_name(self) -> str:
        return "Serpbit"

    def is_available(self) -> bool:
        return bool(get_provider_env(_api.KEY_ENV))

    def supports_search(self) -> bool:
        return True

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        key = get_provider_env(_api.KEY_ENV)
        if not key:
            return {"success": False, "error": _api.missing_key_error()}
        query = (query or "").strip()
        if not query:
            return {"success": False, "error": "Serpbit search needs a non-empty query."}
        try:
            wanted = max(1, min(int(limit), _RESULT_LIMIT_CAP))
        except (TypeError, ValueError):
            wanted = 5
        try:
            base_url = _api.api_url(get_provider_env("SERPBIT_API_URL"))
            params = {"q": query, "device": "mobile"}
            country = _api.country(get_provider_env("SERPBIT_COUNTRY"))
            if country:
                params["gl"] = country
            language = _api.language(get_provider_env("SERPBIT_LANGUAGE"))
            if language:
                params["hl"] = language
        except ValueError as exc:
            return {"success": False, "error": str(exc)}

        # The query is not logged; its length is enough to debug.
        logger.info("Serpbit search (%d chars, limit %d)", len(query), wanted)
        try:
            response = httpx.get(
                f"{base_url}/v1/search",
                params=params,
                headers=_api.headers(key),
                timeout=_SEARCH_TIMEOUT_SECONDS,
                verify=resolve_httpx_verify(),
            )
        except httpx.HTTPError as exc:
            return {"success": False, "error": f"Serpbit API connection failed ({type(exc).__name__})."}
        if not response.is_success:
            return {"success": False, "error": _api.error_text(response, key, "search")}
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return {"success": False, "error": "Serpbit returned a search answer that is not a JSON object."}
        rows = _rows(data.get("organic"), wanted)
        logger.info("Serpbit search: %d results", len(rows))
        return {"success": True, "data": {"web": rows}}

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "paid · free credits",
            "tag": "Google results, 3 credits a page. Free plan: 3,000 credits a month.",
            "env_vars": [{"key": _api.KEY_ENV, "prompt": "Serpbit API key", "url": _api.KEYS_URL}],
        }
