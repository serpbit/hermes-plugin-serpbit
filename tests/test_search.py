"""The search provider: request, result rows, errors. HTTP is faked."""

from __future__ import annotations

import httpx
import pytest

from conftest import KEY

ANSWER = {
    "request_id": "4d34c8ec",
    "organic": [
        {"position": 1, "title": "Best Espresso Machines", "url": "https://www.example.com/best",
         "domain": "example.com", "snippet": "We tested 42 machines."},
        {"position": 2, "title": "Still on Google's redirect", "url": "https://www.google.com/goto?url=CAESZQ"},
        {"position": 3, "title": "Buying guide", "url": "https://coffee.example.org/guide"},
        {"position": 4, "title": "No address"},
        "not-a-dict",
        {"position": 5, "title": "AI Overview source", "url": "https://google.com/url?q=x"},
        {"position": 6, "title": "Forum", "url": "https://www.reddit.com/r/espresso/abc/", "snippet": "Thread"},
    ],
    "meta": {"credits": 1},
}


@pytest.fixture
def provider(search_module):
    return search_module.SerpbitWebSearchProvider()


def test_name_and_capabilities(provider, monkeypatch):
    assert provider.name == "serpbit"
    assert provider.display_name == "Serpbit"
    assert provider.supports_search() is True
    assert provider.supports_extract() is False
    assert provider.is_available() is False
    monkeypatch.setenv("SERPBIT_API_KEY", KEY)
    assert provider.is_available() is True


def test_search_without_key_makes_no_call(provider, api):
    result = provider.search("espresso")
    assert result["success"] is False
    assert "SERPBIT_API_KEY is not set" in result["error"]
    assert api.calls == []


def test_empty_query_makes_no_call(provider, api, with_key):
    assert provider.search("   ")["success"] is False
    assert api.calls == []


def test_search_asks_for_googles_phone_page(provider, api, with_key):
    api.reply(200, ANSWER)
    provider.search("espresso machine")
    call = api.calls[0]
    assert call["method"] == "GET"
    assert call["url"] == "https://api.serpbit.com/v1/search"
    assert call["params"] == {"q": "espresso machine", "device": "mobile"}
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"


def test_country_and_language_go_to_google(provider, api, with_key, monkeypatch):
    monkeypatch.setenv("SERPBIT_COUNTRY", "DE")
    monkeypatch.setenv("SERPBIT_LANGUAGE", "de")
    api.reply(200, ANSWER)
    provider.search("espresso")
    assert api.calls[0]["params"] == {"q": "espresso", "device": "mobile", "gl": "de", "hl": "de"}


def test_rows_skip_redirects_and_broken_items(provider, api, with_key):
    api.reply(200, ANSWER)
    result = provider.search("espresso", limit=10)
    assert result["success"] is True
    assert result["data"]["web"] == [
        {"title": "Best Espresso Machines", "url": "https://www.example.com/best",
         "description": "We tested 42 machines.", "position": 1},
        {"title": "Buying guide", "url": "https://coffee.example.org/guide", "description": "", "position": 2},
        {"title": "Forum", "url": "https://www.reddit.com/r/espresso/abc/", "description": "Thread", "position": 3},
    ]


@pytest.mark.parametrize("limit,count", [(1, 1), (2, 2), (0, 1), (-3, 1), (50, 3), ("x", 3)])
def test_limit_is_clamped_to_one_page(provider, api, with_key, limit, count):
    api.reply(200, ANSWER)
    rows = provider.search("espresso", limit=limit)["data"]["web"]
    assert len(rows) == count
    assert "num" not in api.calls[0]["params"]


def test_limit_never_goes_past_ten(provider, api, with_key):
    many = [{"title": f"r{i}", "url": f"https://example.com/{i}"} for i in range(15)]
    api.reply(200, {"organic": many})
    assert len(provider.search("espresso", limit=50)["data"]["web"]) == 10


def test_answer_without_results_is_an_empty_list(provider, api, with_key):
    api.reply(200, {"request_id": "r", "organic": []})
    assert provider.search("zzzzqqqq") == {"success": True, "data": {"web": []}}


@pytest.mark.parametrize("status,body,expected", [
    (401, {"error": "unauthorized", "message": "invalid key"}, "Set SERPBIT_API_KEY"),
    (402, {"error": "out_of_credits", "message": "no credits left", "request_id": "r9"}, "request_id r9"),
    (429, {"error": "rate_limited", "message": "slow down"}, "Wait a moment"),
    (502, {"error": "upstream_error", "message": "Google did not answer"}, "Google did not answer"),
])
def test_errors_come_back_as_failures(provider, api, with_key, status, body, expected):
    api.reply(status, body)
    result = provider.search("espresso")
    assert result["success"] is False
    assert expected in result["error"]
    assert KEY not in result["error"]


def test_a_key_of_any_shape_stays_out_of_errors(provider, api, monkeypatch):
    monkeypatch.setenv("SERPBIT_API_KEY", "my-custom-key-123")
    api.reply(401, {"error": "unauthorized", "message": "key my-custom-key-123 is not valid"})
    result = provider.search("espresso")
    assert "my-custom-key-123" not in result["error"]
    assert "[key]" in result["error"]


def test_network_failure_is_a_failure(provider, api, with_key):
    api.fail(httpx.ReadTimeout("slow"))
    result = provider.search("espresso")
    assert result == {"success": False, "error": "Serpbit API connection failed (ReadTimeout)."}


def test_answer_that_is_not_json_is_a_failure(provider, api, with_key):
    api.reply(200, text="<html>")
    assert provider.search("espresso")["success"] is False


@pytest.mark.parametrize("name,value", [("SERPBIT_COUNTRY", "germany"), ("SERPBIT_LANGUAGE", "english!"),
                                        ("SERPBIT_API_URL", "ftp://x")])
def test_bad_settings_fail_without_a_call(provider, api, with_key, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    result = provider.search("espresso")
    assert result["success"] is False
    assert name in result["error"]
    assert api.calls == []


def test_setup_schema_asks_for_the_key(provider):
    assert provider.get_setup_schema()["env_vars"][0]["key"] == "SERPBIT_API_KEY"
