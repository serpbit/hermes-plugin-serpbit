"""Serpbit for Hermes: Google search for ``web_search`` and hosted Chrome for the browser tools."""

from __future__ import annotations


def register(ctx) -> None:
    from .browser import SerpbitBrowserProvider
    from .search import SerpbitWebSearchProvider

    ctx.register_browser_provider(SerpbitBrowserProvider())
    ctx.register_web_search_provider(SerpbitWebSearchProvider())
