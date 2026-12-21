import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "worldphq_scraper.py"
SPEC = importlib.util.spec_from_file_location("worldphq_scraper", SCRAPER)
wp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wp)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.worldphq.com/?video=jozwkgN4bvz&category=hardcore"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = wp.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "xxxteenworld - free teenie porn video 25"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://pix.worldphq.com/vs/37058228.jpg"
    assert [tag["name"] for tag in scene["tags"]] == [
        "Hardcore", "Doggystyle", "Blonde"]


def test_parse_scene_list():
    scenes = wp.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Miami Certified D Bosoms With Skyla"
    assert scenes[0]["url"] == (
        "https://www.worldphq.com/?video=jncHippAGr2&category=ass")
    assert scenes[0]["image"] == "https://pix.worldphq.com/t2/35187888.jpg"
    assert scenes[0]["duration"] == 420
    assert len(scenes) == 20


def test_is_scene_url():
    assert wp.is_scene_url(SCENE_URL)
    assert wp.is_scene_url("https://worldphq.com/?video=jozwkgN4bvz")
    assert not wp.is_scene_url("https://www.worldphq.com/?k=skyla")
    assert not wp.is_scene_url("https://example.com/?video=jozwkgN4bvz")


def test_clean_title():
    assert wp.clean_title("Skyla Novea In Hot Doggy-style") == (
        "Skyla Novea In Hot Doggy style")


def test_pick_best():
    items = [{"title": "Skyla Novea HD"}, {"title": "Skyla Novea"}]
    assert wp.pick_best(items, "Skyla Novea") is items[1]


def test_search_queries_shorten_long_titles():
    queries = wp._search_queries("Skyla Novea In Hot Doggy-style")
    assert queries[:2] == [
        "Skyla Novea In Hot Doggy style", "Skyla Novea In Hot Doggy"]
    assert queries[-1] == "Skyla Novea"


def test_search_scenes_retries_with_shorter_query(monkeypatch):
    seen = []

    def fake_http(url):
        seen.append(url)
        if "Hot+Doggy" in url:
            return "<html><div class=thumb data-vp='1' " \
                   "data-video-duration='100'><a href='/?video=wrong'>" \
                   "<span><p></p>Unrelated Title</span></a></div></html>"
        return "<html><div class=thumb data-vp='2' " \
               "data-video-duration='200'><a href='/?video=right'>" \
               "<span><p></p>Skyla Novea In Hot Doggy-style</span>" \
               "</a></div></html>"

    monkeypatch.setattr(wp, "http_text", fake_http)
    results = wp.search_scenes("Skyla Novea In Hot Doggy-style")
    assert results[0]["url"].endswith("video=right")
    assert len(seen) > 1


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(wp, "_proxy_override", None)
    monkeypatch.setenv("WORLDPHQ_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert wp._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("WORLDPHQ_PROXY")
    assert wp._proxy() == "http://standard-proxy:3128"


def test_http_text_retries_directly_after_proxy_challenge(monkeypatch):
    monkeypatch.setattr(wp, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_text(url, proxy):
        calls.append(proxy)
        if proxy:
            raise wp.ScraperError("HTTP 403", status=403)
        return "<html>ok</html>"

    monkeypatch.setattr(wp, "_impersonated_text", fake_text)
    assert wp.http_text(SCENE_URL) == "<html>ok</html>"
    assert calls == ["http://proxy:3128", None]


def test_http_text_uses_flaresolverr_after_challenge(monkeypatch):
    monkeypatch.setattr(wp, "_proxy", lambda: None)
    monkeypatch.setattr(
        wp, "_impersonated_text", lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        wp, "_flaresolverr_text", lambda url, proxy, timeout_ms=None: "<html>solved</html>")
    assert wp.http_text(SCENE_URL) == "<html>solved</html>"


def test_http_text_raises_blocked_error_when_solver_is_unavailable(monkeypatch):
    monkeypatch.setattr(wp, "_proxy", lambda: None)
    monkeypatch.setattr(
        wp, "_impersonated_text", lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        wp, "_flaresolverr_text", lambda *args, **kwargs: None)
    with pytest.raises(wp.BlockedError):
        wp.http_text(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    def blocked(action, payload):
        raise wp.BlockedError("challenge did not clear")

    monkeypatch.setattr(wp, "stash_action", blocked)
    monkeypatch.setattr(wp, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert wp.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"


def test_stash_scene_by_url_reads_payload(monkeypatch, capsys):
    monkeypatch.setattr(wp, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(wp, "fetch_scene", lambda url: {"title": "T", "url": url})
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert wp.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "T"
    assert result["urls"] == [SCENE_URL]


def test_flaresolverr_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(wp, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(wp, "request_with_session", fake_request)
    assert wp._flaresolverr_text(SCENE_URL, "http://proxy:3128") == "<html/>"
    assert calls["kwargs"]["session"] == wp.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "http://proxy:3128"
