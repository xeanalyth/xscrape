import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "classicretrosex_scraper.py"
SPEC = importlib.util.spec_from_file_location(
    "classicretrosex_scraper", SCRAPER)
cr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cr)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.classicretrosex.com/?v=CYSGQxpWVEG&cat=babes")
RELATED_URL = (
    "https://www.classicretrosex.com/c/?"
    "g=example&t=41326&i=74425235&c=babes")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = cr.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Xxxteenworld - Free Teen Pornography Movie 27")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://pic.classicretrosex.com/vs/58578868.jpg")
    assert scene["duration"] == 468
    assert [tag["name"] for tag in scene["tags"]] == [
        "Babes", "Blowjob", "Babe", "Brunette", "Cumshot"]


def test_parse_scene_list():
    scenes = cr.parse_scene_list(fixture("search.html"))
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["image"] == (
        "https://pic.classicretrosex.com/t2/58578868.jpg")
    assert scenes[0]["duration"] == 468
    assert scenes[1]["url"] == (
        "https://www.classicretrosex.com/?v=CRwR48BndaI&cat=blowjob")
    assert scenes[2]["url"] == RELATED_URL
    assert scenes[2]["image"] == (
        "https://pic.classicretrosex.com/a/cache1893/413/41326.jpg")
    assert "title" not in scenes[0]
    assert len(scenes) == 3


def test_is_scene_url():
    assert cr.is_scene_url(SCENE_URL)
    assert cr.is_scene_url(
        "https://www.classicretrosex.com/c/?g=example&t=41326&c=babes")
    assert not cr.is_scene_url(
        "https://www.classicretrosex.com/?search=teen")
    assert not cr.is_scene_url(
        "https://example.com/?v=CYSGQxpWVEG")


def test_clean_title():
    assert cr.clean_title("Xxxteenworld - Free Teen Pornography Movie 27") == (
        "Xxxteenworld Free Teen Pornography Movie 27")


def test_pick_best():
    items = [{"title": "Other Scene"}, {"title": "Exact Scene"}]
    assert cr.pick_best(items, "Exact Scene") is items[1]


def test_search_queries_shorten_long_titles():
    queries = cr._search_queries(
        "Xxxteenworld - Free Teen Pornography Movie 27")
    assert queries[0] == (
        "Xxxteenworld Free Teen Pornography Movie 27")
    assert len(queries) <= cr.MAX_SEARCH_QUERIES


def test_search_scenes_hydrates_matching_card(monkeypatch):
    search_page = fixture("search.html")
    seen = []

    def fake_http(url):
        seen.append(url)
        if "search=" in url:
            return search_page
        return fixture("scene.html")

    monkeypatch.setattr(cr, "http_text", fake_http)
    results = cr.search_scenes("Xxxteenworld - Free Teen Pornography Movie 27")
    assert results[0]["title"] == (
        "Xxxteenworld - Free Teen Pornography Movie 27")
    assert results[0]["url"] == SCENE_URL
    assert any("search=" in url for url in seen)


def test_scene_for_title_returns_hydrated_scene(monkeypatch):
    monkeypatch.setattr(
        cr, "search_scenes",
        lambda title, limit=20: [{"title": title, "url": SCENE_URL}])
    scene = cr.scene_for_title(
        "Xxxteenworld - Free Teen Pornography Movie 27")
    assert scene["title"] == (
        "Xxxteenworld Free Teen Pornography Movie 27")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(cr, "_proxy_override", None)
    monkeypatch.setenv(
        "CLASSICRETROSEX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert cr._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("CLASSICRETROSEX_PROXY")
    assert cr._proxy() == "http://standard-proxy:3128"


def test_http_text_retries_directly_after_proxy_challenge(monkeypatch):
    monkeypatch.setattr(cr, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_text(url, proxy):
        calls.append(proxy)
        if proxy:
            raise cr.ScraperError("HTTP 403", status=403)
        return "<html>ok</html>"

    monkeypatch.setattr(cr, "_impersonated_text", fake_text)
    assert cr.http_text(SCENE_URL) == "<html>ok</html>"
    assert calls == ["http://proxy:3128", None]


def test_http_text_uses_flaresolverr_after_challenge(monkeypatch):
    monkeypatch.setattr(cr, "_proxy", lambda: None)
    monkeypatch.setattr(
        cr, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        cr, "_flaresolverr_text",
        lambda url, proxy, timeout_ms=None: "<html>solved</html>")
    assert cr.http_text(SCENE_URL) == "<html>solved</html>"


def test_http_text_raises_blocked_error_when_solver_is_unavailable(
        monkeypatch):
    monkeypatch.setattr(cr, "_proxy", lambda: None)
    monkeypatch.setattr(
        cr, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        cr, "_flaresolverr_text", lambda *args, **kwargs: None)
    with pytest.raises(cr.BlockedError):
        cr.http_text(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    def blocked(action, payload):
        raise cr.BlockedError("challenge did not clear")

    monkeypatch.setattr(cr, "stash_action", blocked)
    monkeypatch.setattr(cr, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert cr.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"


def test_stash_scene_by_url_reads_payload(monkeypatch, capsys):
    monkeypatch.setattr(cr, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        cr, "fetch_scene", lambda url: {"title": "T", "url": url})
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert cr.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "T"
    assert result["urls"] == [SCENE_URL]


def test_flaresolverr_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(cr, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(cr, "request_with_session", fake_request)
    assert cr._flaresolverr_text(SCENE_URL, "http://proxy:3128") == "<html/>"
    assert calls["kwargs"]["session"] == cr.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "http://proxy:3128"
