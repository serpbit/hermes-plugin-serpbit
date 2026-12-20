"""What the browser and search providers share: the API address, request headers, option checks and
error text."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlsplit

import httpx

__version__ = "0.1.1"

KEY_ENV = "SERPBIT_API_KEY"
KEYS_URL = "https://app.serpbit.com/keys"
DEFAULT_API_URL = "https://api.serpbit.com"

# Sent on calls to Serpbit's own API (never by the browser), so Serpbit can count calls from this plugin.
USER_AGENT = f"hermes-plugin-serpbit/{__version__}"

_KEY_PATTERN = re.compile(r"sb_live_[A-Za-z0-9]+")
_COUNTRY = re.compile(r"[a-z]{2}")
_LANGUAGE = re.compile(r"[a-z]{2,3}(-[a-z0-9]{2,4})?")

# What Serpbit's status codes mean for the user, by status.
_HINTS = {
    401: f"Serpbit refused the key. Set {KEY_ENV} to a key from {KEYS_URL}.",
    402: "This Serpbit account has nothing left for this call. Add credits or browser traffic at app.serpbit.com.",
    429: "Too many Serpbit calls or sessions at once for this key. Wait a moment and retry.",
}


def missing_key_error() -> str:
    return f"{KEY_ENV} is not set. Create a key at {KEYS_URL} and add it with `hermes tools` or to ~/.hermes/.env."


def api_url(raw: Optional[str]) -> str:
    """The API base: ``SERPBIT_API_URL`` when set (an https URL with no credentials, query or fragment)."""
    value = (raw or "").strip().rstrip("/") or DEFAULT_API_URL
    try:
        parts = urlsplit(value)
    except ValueError:
        raise ValueError("SERPBIT_API_URL must be an https URL.") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None
            or parts.query or parts.fragment):
        raise ValueError("SERPBIT_API_URL must be an https URL without credentials, a query or a fragment.")
    return value


def headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": USER_AGENT}


def country(raw: Optional[str]) -> Optional[str]:
    """``SERPBIT_COUNTRY``: two letters, or None when unset."""
    value = (raw or "").strip().lower()
    if not value:
        return None
    if not _COUNTRY.fullmatch(value):
        raise ValueError("SERPBIT_COUNTRY must be a two-letter country code, such as us or de.")
    return value


def language(raw: Optional[str]) -> Optional[str]:
    """``SERPBIT_LANGUAGE``: a language code such as en, de or pt-br, or None when unset."""
    value = (raw or "").strip().lower()
    if not value:
        return None
    if not _LANGUAGE.fullmatch(value):
        raise ValueError("SERPBIT_LANGUAGE must be a language code, such as en, de or pt-br.")
    return value


def error_text(response: httpx.Response, key: str, action: str) -> str:
    """One line for a failed call: what failed, Serpbit's code and message, what to do, and the request id
    to quote to support. Serpbit answers errors as ``{"error": code, "message": text, "request_id": id}``.
    The key is never in the line, even if a body echoes it."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        body = {}
    code, message, request_id = (str(body.get(k) or "") for k in ("error", "message", "request_id"))
    text = f"Serpbit could not {action}: HTTP {response.status_code}"
    if code:
        text += f" {code}"
    text += f": {message.rstrip('.')}." if message else "."
    hint = _HINTS.get(response.status_code)
    if hint:
        text += f" {hint}"
    if request_id:
        text += f" (request_id {request_id})"
    if key:
        text = text.replace(key, "[key]")
    return _KEY_PATTERN.sub("[key]", text)[:500]
