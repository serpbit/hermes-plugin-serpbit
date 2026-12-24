"""Serpbit Browser API sessions for Hermes' browser tools (``browser.cloud_provider: serpbit``).

Each Hermes browser task opens one session: a hosted Chrome on a residential connection in the country
you pick. Hermes drives it over the session's CDP socket and ends it when the task ends. Serpbit bills
the traffic a session moves: at least 1 MB, and at least 10 MB for each hour it is open.

The two options with a cost or a lasting effect are always sent, never left to Serpbit's defaults:
solve_captchas (on unless SERPBIT_SOLVE_CAPTCHAS=false; each solve is billed as 1 MB of traffic) and, with
a saved profile, persist (off unless SERPBIT_PROFILE_SAVE=true, so a session does not change the profile).

    POST   /v1/browser/sessions        {"client": "cdp", "engine": "chrome", "solve_captchas": true, ...}
    DELETE /v1/browser/sessions/{id}
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

import httpx

from agent.browser_provider import BrowserProvider
from agent.secret_scope import get_secret
from agent.ssl_verify import resolve_httpx_verify

from . import _api

logger = logging.getLogger(__name__)

_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PROFILE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PLATFORMS = ("linux", "windows", "macos")
_MAX_TTL_SECONDS = 86400
# 404 and 410: the session had already ended (its time to live, ten idle minutes, or no traffic left).
_ENDED = {200, 202, 204, 404, 410}
# Opening a session starts a browser on a residential connection: a few seconds, rarely more.
_CREATE_TIMEOUT_SECONDS = 60


def _setting(name: str) -> str:
    return (get_secret(name) or "").strip()


def _flag(name: str, default: bool) -> bool:
    value = _setting(name).lower()
    if not value:
        return default
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false.")
    return value == "true"


def _session_body() -> dict[str, Any]:
    """The session to ask for, from the optional SERPBIT_* settings. Bad values raise ValueError."""
    body: dict[str, Any] = {"client": "cdp", "engine": "chrome",
                            "solve_captchas": _flag("SERPBIT_SOLVE_CAPTCHAS", True)}
    country = _api.country(_setting("SERPBIT_COUNTRY"))
    if country:
        body["country"] = country
    platform = _setting("SERPBIT_PLATFORM").lower()
    if platform:
        if platform not in _PLATFORMS:
            raise ValueError("SERPBIT_PLATFORM must be linux, windows or macos.")
        body["platform"] = platform
    profile = _setting("SERPBIT_PROFILE")
    save = _flag("SERPBIT_PROFILE_SAVE", False)
    if profile:
        if not _PROFILE.fullmatch(profile):
            raise ValueError("SERPBIT_PROFILE must be a saved profile's id, such as p_...")
        body["profile"] = profile
        body["persist"] = save
    elif save:
        raise ValueError("SERPBIT_PROFILE_SAVE=true needs SERPBIT_PROFILE, the profile to save to.")
    ttl = _setting("SERPBIT_TTL")
    if ttl:
        seconds = int(ttl) if ttl.isdigit() else 0
        if not 1 <= seconds <= _MAX_TTL_SECONDS:
            raise ValueError(f"SERPBIT_TTL must be a number of seconds from 1 to {_MAX_TTL_SECONDS}.")
        body["ttl_s"] = seconds
    return body


def _config() -> tuple[str, str]:
    key = _setting(_api.KEY_ENV)
    if not key:
        raise ValueError(_api.missing_key_error())
    return _api.api_url(_setting("SERPBIT_API_URL")), key


class SerpbitBrowserProvider(BrowserProvider):
    """Serpbit Browser API: hosted Chrome on residential connections."""

    name = "serpbit"
    display_name = "Serpbit"

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "paid",
            "tag": "Hosted Chrome on residential connections in any country, billed by traffic",
            "env_vars": [{"key": _api.KEY_ENV, "prompt": "Serpbit API key", "url": _api.KEYS_URL}],
        }

    def is_available(self) -> bool:
        return bool(_setting(_api.KEY_ENV))

    def create_session(self, task_id: str) -> dict[str, object]:
        base_url, key = _config()
        body = _session_body()
        try:
            response = httpx.post(
                f"{base_url}/v1/browser/sessions",
                headers=_api.headers(key),
                json=body,
                timeout=_CREATE_TIMEOUT_SECONDS,
                verify=resolve_httpx_verify(),
            )
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Serpbit API connection failed ({type(exc).__name__}).") from None
        if not response.is_success:
            raise RuntimeError(_api.error_text(response, key, "open a browser session"))
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise RuntimeError("Serpbit returned a session answer that is not a JSON object.")
        session_id = data.get("id")
        ws_url = data.get("ws_url")
        if not isinstance(session_id, str) or not _SESSION_ID.fullmatch(session_id):
            raise RuntimeError("Serpbit's session answer has no valid session id.")
        if not isinstance(ws_url, str) or not ws_url.startswith("wss://"):
            self.close_session(session_id)
            raise RuntimeError("Serpbit's session answer has no secure CDP socket (ws_url).")
        # The socket address carries the session's token, so it is never logged.
        logger.info("Opened Serpbit browser session %s (%s)", session_id, data.get("country") or "default country")
        expires_at: Optional[str] = data.get("expires_at") if isinstance(data.get("expires_at"), str) else None
        return {
            "session_name": session_id,
            "bb_session_id": session_id,
            "cdp_url": ws_url,
            "expires_at": expires_at,
            "features": {"serpbit": True},
        }

    def _end(self, session_id: str, *, timeout: int) -> bool:
        if not _SESSION_ID.fullmatch(session_id or ""):
            return False
        try:
            base_url, key = _config()
            response = httpx.delete(
                f"{base_url}/v1/browser/sessions/{session_id}",
                headers=_api.headers(key),
                timeout=timeout,
                verify=resolve_httpx_verify(),
            )
        except Exception as exc:  # cleanup may run while the profile or its TLS setup is torn down
            logger.warning("Ending Serpbit session %s failed (%s)", session_id, type(exc).__name__)
            return False
        if response.status_code in _ENDED:
            return True
        logger.warning("Ending Serpbit session %s failed: HTTP %s", session_id, response.status_code)
        return False

    def close_session(self, session_id: str) -> bool:
        return self._end(session_id, timeout=10)

    def emergency_cleanup(self, session_id: str) -> None:
        self._end(session_id, timeout=5)
