"""register() hands Hermes one browser provider and one web search provider, both named serpbit, as
plugin.yaml declares."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from agent.browser_provider import BrowserProvider
from agent.web_search_provider import WebSearchProvider

from conftest import PLUGIN_DIR


def _manifest() -> dict:
    return YAML(typ="safe").load(Path(PLUGIN_DIR, "plugin.yaml").read_text(encoding="utf-8"))


class Ctx:
    def __init__(self) -> None:
        self.browser: list = []
        self.web: list = []

    def register_browser_provider(self, provider) -> None:
        self.browser.append(provider)

    def register_web_search_provider(self, provider) -> None:
        self.web.append(provider)


def test_register_matches_the_manifest(plugin):
    ctx = Ctx()
    plugin.register(ctx)
    manifest = _manifest()
    assert [p.name for p in ctx.browser] == manifest["provides_browser_providers"] == ["serpbit"]
    assert [p.name for p in ctx.web] == manifest["provides_web_providers"] == ["serpbit"]
    assert isinstance(ctx.browser[0], BrowserProvider)
    assert isinstance(ctx.web[0], WebSearchProvider)


def test_manifest_version_matches_the_code(plugin):
    import importlib

    api = importlib.import_module(f"{plugin.__name__}._api")
    manifest = _manifest()
    assert manifest["version"] == api.__version__
    assert manifest["requires_env"][0]["name"] == api.KEY_ENV
