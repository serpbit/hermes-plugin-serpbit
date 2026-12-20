"""Load the plugin the way Hermes does, as a package, and fake Serpbit's API.

Run inside a Hermes environment (``agent.browser_provider`` must import), or set ``HERMES_AGENT_PATH`` to a
hermes-agent checkout. No test touches the network.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1]
if str(Path(__file__).parent) not in sys.path:  # lets test files import the constants below
    sys.path.insert(0, str(Path(__file__).parent))
PACKAGE = "hermes_plugin_serpbit"

_hermes = os.environ.get("HERMES_AGENT_PATH")
if _hermes and _hermes not in sys.path:
    sys.path.insert(0, _hermes)

try:
    import agent.browser_provider  # noqa: F401
    import agent.web_search_provider  # noqa: F401
except ImportError:  # pragma: no cover - environment guidance only
    pytest.exit("Hermes is not importable: run inside a Hermes environment or set HERMES_AGENT_PATH", returncode=2)

KEY = "sb_live_" + "a" * 32
ENV = ("SERPBIT_API_KEY", "SERPBIT_COUNTRY", "SERPBIT_LANGUAGE", "SERPBIT_PLATFORM", "SERPBIT_PROFILE",
       "SERPBIT_PROFILE_SAVE", "SERPBIT_SOLVE_CAPTCHAS", "SERPBIT_TTL", "SERPBIT_API_URL")


def _load_package():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]
    spec = importlib.util.spec_from_file_location(
        PACKAGE, PLUGIN_DIR / "__init__.py", submodule_search_locations=[str(PLUGIN_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def plugin():
    return _load_package()


@pytest.fixture
def browser_module(plugin):
    import importlib
    return importlib.import_module(f"{PACKAGE}.browser")


@pytest.fixture
def search_module(plugin):
    import importlib
    return importlib.import_module(f"{PACKAGE}.search")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    """No key or option set unless a test sets it, and an empty Hermes home, so a developer's real key can
    never reach a test."""
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv("SERPBIT_API_KEY", KEY)


class FakeAPI:
    """Stands in for httpx.get/post/delete: records each call and answers with the next queued reply."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.replies: list[Any] = []

    def reply(self, status: int, body: Any = None, *, text: Optional[str] = None) -> None:
        self.replies.append((status, body, text))

    def fail(self, exc: Exception) -> None:
        self.replies.append(exc)

    def _answer(self, method: str) -> Callable[..., httpx.Response]:
        def call(url: str, **kwargs: Any) -> httpx.Response:
            self.calls.append({"method": method, "url": url, **kwargs})
            if not self.replies:
                raise AssertionError(f"unexpected {method} {url}")
            nxt = self.replies.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            status, body, text = nxt
            content = text if text is not None else json.dumps(body if body is not None else {})
            return httpx.Response(status, content=content.encode(), request=httpx.Request(method, url))
        return call


@pytest.fixture
def api(monkeypatch):
    fake = FakeAPI()
    monkeypatch.setattr(httpx, "get", fake._answer("GET"))
    monkeypatch.setattr(httpx, "post", fake._answer("POST"))
    monkeypatch.setattr(httpx, "delete", fake._answer("DELETE"))
    return fake
