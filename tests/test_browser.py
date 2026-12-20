"""The browser provider: session request, answer checks, ending, errors. HTTP is faked."""

from __future__ import annotations

import httpx
import pytest

from conftest import KEY

SESSION = {
    "id": "s_8f2a91c0",
    "state": "running",
    "country": "us",
    "engine": "chrome",
    "ws_url": "wss://connect.serpbit.com/tok123/devtools/browser/abc",
    "cdp_url": "https://connect.serpbit.com/tok123",
    "live_url": "https://connect.serpbit.com/tok123/live",
    "expires_at": "2026-12-20T18:15:00Z",
}


@pytest.fixture
def provider(browser_module):
    return browser_module.SerpbitBrowserProvider()


def test_name_and_availability(provider, monkeypatch):
    assert provider.name == "serpbit"
    assert provider.display_name == "Serpbit"
    assert provider.is_available() is False
    monkeypatch.setenv("SERPBIT_API_KEY", KEY)
    assert provider.is_available() is True


def test_setup_schema_asks_for_the_key(provider):
    schema = provider.get_setup_schema()
    assert schema["env_vars"][0]["key"] == "SERPBIT_API_KEY"
    assert schema["env_vars"][0]["url"].startswith("https://app.serpbit.com/")


def test_create_without_key_raises_value_error(provider, api):
    with pytest.raises(ValueError, match="SERPBIT_API_KEY is not set"):
        provider.create_session("t1")
    assert api.calls == []


def test_create_opens_a_chrome_session(provider, api, with_key):
    api.reply(201, SESSION)
    info = provider.create_session("t1")
    call = api.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://api.serpbit.com/v1/browser/sessions"
    assert call["json"] == {"client": "cdp", "engine": "chrome", "solve_captchas": True}
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"
    assert call["headers"]["User-Agent"].startswith("hermes-plugin-serpbit/")
    assert info == {
        "session_name": "s_8f2a91c0",
        "bb_session_id": "s_8f2a91c0",
        "cdp_url": SESSION["ws_url"],
        "expires_at": "2026-12-20T18:15:00Z",
        "features": {"serpbit": True},
    }


def test_create_sends_the_options(provider, api, with_key, monkeypatch):
    monkeypatch.setenv("SERPBIT_COUNTRY", "DE")
    monkeypatch.setenv("SERPBIT_PLATFORM", "Windows")
    monkeypatch.setenv("SERPBIT_PROFILE", "p_7Kq2")
    monkeypatch.setenv("SERPBIT_TTL", "900")
    monkeypatch.setenv("SERPBIT_API_URL", "https://api.example.test/")
    api.reply(201, SESSION)
    provider.create_session("t1")
    call = api.calls[0]
    assert call["url"] == "https://api.example.test/v1/browser/sessions"
    assert call["json"] == {"client": "cdp", "engine": "chrome", "solve_captchas": True, "country": "de",
                            "platform": "windows", "profile": "p_7Kq2", "persist": False, "ttl_s": 900}


@pytest.mark.parametrize("captchas,save,expected", [
    ("false", "", {"solve_captchas": False, "persist": False}),
    ("TRUE", "true", {"solve_captchas": True, "persist": True}),
    ("", "False", {"solve_captchas": True, "persist": False}),
])
def test_captchas_and_profile_save_are_sent(provider, api, with_key, monkeypatch, captchas, save, expected):
    monkeypatch.setenv("SERPBIT_PROFILE", "p_7Kq2")
    monkeypatch.setenv("SERPBIT_SOLVE_CAPTCHAS", captchas)
    monkeypatch.setenv("SERPBIT_PROFILE_SAVE", save)
    api.reply(201, SESSION)
    provider.create_session("t1")
    body = api.calls[0]["json"]
    assert {k: body[k] for k in expected} == expected


def test_no_persist_without_a_profile(provider, api, with_key):
    api.reply(201, SESSION)
    provider.create_session("t1")
    assert "persist" not in api.calls[0]["json"]


@pytest.mark.parametrize("name,value,message", [
    ("SERPBIT_COUNTRY", "usa", "two-letter"),
    ("SERPBIT_PLATFORM", "android", "linux, windows or macos"),
    ("SERPBIT_PROFILE", "p/../x", "profile"),
    ("SERPBIT_TTL", "0", "SERPBIT_TTL"),
    ("SERPBIT_TTL", "ten", "SERPBIT_TTL"),
    ("SERPBIT_TTL", "86401", "SERPBIT_TTL"),
    ("SERPBIT_API_URL", "http://api.serpbit.com", "https"),
    ("SERPBIT_API_URL", "https://user:pw@api.serpbit.com", "credentials"),
    ("SERPBIT_API_URL", "https://:pw@api.serpbit.com", "credentials"),
    ("SERPBIT_API_URL", "https://@api.serpbit.com", "credentials"),
    ("SERPBIT_SOLVE_CAPTCHAS", "off", "SERPBIT_SOLVE_CAPTCHAS must be true or false"),
    ("SERPBIT_PROFILE_SAVE", "yes", "SERPBIT_PROFILE_SAVE must be true or false"),
    ("SERPBIT_PROFILE_SAVE", "true", "needs SERPBIT_PROFILE"),
])
def test_bad_options_fail_before_any_call(provider, api, with_key, monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=message):
        provider.create_session("t1")
    assert api.calls == []


@pytest.mark.parametrize("status,body,expected", [
    (401, {"error": "unauthorized", "message": "invalid key"}, "Set SERPBIT_API_KEY"),
    (402, {"error": "out_of_traffic", "message": "no browser traffic left", "request_id": "r1"}, "request_id r1"),
    (429, {"error": "rate_limited", "message": "too many sessions"}, "Wait a moment"),
    (503, None, "HTTP 503"),
])
def test_refused_session_raises_runtime_error(provider, api, with_key, status, body, expected):
    if body is None:
        api.reply(status, text="Service Unavailable")
    else:
        api.reply(status, body)
    with pytest.raises(RuntimeError, match=expected):
        provider.create_session("t1")


def test_error_text_never_holds_the_key(provider, api, with_key):
    api.reply(400, {"error": "validation_error", "message": f"bad key {KEY} and sb_live_otherkey123"})
    with pytest.raises(RuntimeError) as err:
        provider.create_session("t1")
    assert KEY not in str(err.value)
    assert "sb_live_" not in str(err.value)


def test_network_failure_is_a_runtime_error(provider, api, with_key):
    api.fail(httpx.ConnectError("boom"))
    with pytest.raises(RuntimeError, match="connection failed"):
        provider.create_session("t1")


def test_answer_without_a_secure_socket_ends_the_session(provider, api, with_key):
    api.reply(201, {**SESSION, "ws_url": "ws://insecure/x"})
    api.reply(204)
    with pytest.raises(RuntimeError, match="secure CDP socket"):
        provider.create_session("t1")
    assert api.calls[1]["method"] == "DELETE"
    assert api.calls[1]["url"].endswith("/v1/browser/sessions/s_8f2a91c0")


def test_longest_ttl_is_accepted(provider, api, with_key, monkeypatch):
    monkeypatch.setenv("SERPBIT_TTL", "86400")
    api.reply(201, SESSION)
    provider.create_session("t1")
    assert api.calls[0]["json"]["ttl_s"] == 86400


@pytest.mark.parametrize("bad_id", [None, "", "../x", "a" * 65])
def test_answer_without_a_valid_id_raises(provider, api, with_key, bad_id):
    api.reply(201, {**SESSION, "id": bad_id})
    with pytest.raises(RuntimeError, match="session id"):
        provider.create_session("t1")


def test_answer_that_is_not_json_raises(provider, api, with_key):
    api.reply(201, text="<html>")
    with pytest.raises(RuntimeError, match="not a JSON object"):
        provider.create_session("t1")


@pytest.mark.parametrize("status,ok", [(200, True), (204, True), (404, True), (410, True), (500, False)])
def test_close_session(provider, api, with_key, status, ok):
    api.reply(status, {"id": "s_1", "state": "ended"})
    assert provider.close_session("s_1") is ok
    assert api.calls[0]["method"] == "DELETE"
    assert api.calls[0]["url"] == "https://api.serpbit.com/v1/browser/sessions/s_1"
    assert api.calls[0]["timeout"] == 10


def test_close_never_raises(provider, api, with_key):
    api.fail(httpx.ReadTimeout("slow"))
    assert provider.close_session("s_1") is False


def test_close_rejects_an_odd_id_without_a_call(provider, api, with_key):
    assert provider.close_session("../../v1/account") is False
    assert api.calls == []


def test_close_without_key_returns_false(provider, api):
    assert provider.close_session("s_1") is False
    assert api.calls == []


def test_emergency_cleanup_is_quiet(provider, api, with_key):
    api.fail(httpx.ConnectError("down"))
    assert provider.emergency_cleanup("s_1") is None
    provider.emergency_cleanup("s_1")  # no reply queued: must not raise either
