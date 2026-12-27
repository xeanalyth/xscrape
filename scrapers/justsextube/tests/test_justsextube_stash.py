import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "justsextube_scraper.py"
SPEC = importlib.util.spec_from_file_location("justsextube_scraper", SCRAPER)
jst = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jst)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.justsextube.com/?video=pYEQLRpJFzo&c=bisexual"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = jst.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "young amateur teen bisex threesome - boy stud girl")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://dl.justsextube.com/vs/55448899.jpg"
    assert scene["duration"] == 424
    assert [tag["name"] for tag in scene["tags"]] == [
        "Bisexual", "Small Tits", "Bisexual Male", "Teen",
        "Handjob", "Blowjob", "Threesome", "Czech"]


def test_parse_scene_list():
    scenes = jst.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Acdc Swingers"
    assert scenes[0]["url"] == (
        "https://www.justsextube.com/?video=pwgR668Oqy0&c=anal")
    assert scenes[0]["image"] == (
        "https://dl.justsextube.com/t2/_h_2/88549524.jpg")
    assert scenes[0]["duration"] == 606
    assert len(scenes) == 20


def test_parse_scene_list_prefers_lazy_image():
    html = (
        '<div class="zej"><a class="vqp" href="/?video=pabc123&c=anal">'
        '<div class="eks qz"><img src="//dl.justsextube.com/e.png" '
        'data-src="//dl.justsextube.com/t2/1.jpg" /></div></a>'
        '<div class="fjp"><span class="thumb-duration">04:05</span></div>'
        '<div class="mhx">Example title</div></div>')
    scenes = jst.parse_scene_list(html)
    assert scenes[0]["image"] == "https://dl.justsextube.com/t2/1.jpg"
    assert scenes[0]["duration"] == 245


def test_is_scene_url():
    assert jst.is_scene_url(SCENE_URL)
    assert jst.is_scene_url(
        "https://justsextube.com/?c=bisexual&video=pYEQLRpJFzo")
    assert jst.is_scene_url(
        "https://www.justsextube.com/c/?g=sFWd4V2cpJWPjZCeqlnQ3dXZJ"
        "NEOx1zblRWa29zL&t=239042&i=104136036&c=bisexual")
    assert not jst.is_scene_url("https://www.justsextube.com/?q=young")
    assert not jst.is_scene_url(
        "https://example.com/?video=pYEQLRpJFzo")


def test_clean_title():
    assert jst.clean_title("Skyla Novea In Hot Doggy-style") == (
        "Skyla Novea In Hot Doggy style")


def test_pick_best():
    items = [{"title": "Skyla Novea HD"}, {"title": "Skyla Novea"}]
    assert jst.pick_best(items, "Skyla Novea") is items[1]


def test_search_queries_shorten_long_titles():
    queries = jst._search_queries("Skyla Novea In Hot Doggy-style")
    assert queries[:2] == [
        "Skyla Novea In Hot Doggy style", "Skyla Novea In Hot Doggy"]
    assert queries[-1] == "Skyla Novea"


def test_search_scenes_retries_with_shorter_query(monkeypatch):
    seen = []

    def fake_http(url):
        seen.append(url)
        if "Hot+Doggy" in url:
            return (
                '<div class="zej"><a class="vqp" href="/?video=wrong">'
                '<div class="eks qz"><img src="//dl.justsextube.com/1.jpg" />'
                '</div></a><div class="fjp"><span class="thumb-duration">'
                '01:00</span></div><div class="mhx">Unrelated Title</div></div>'
            )
        return (
            '<div class="zej"><a class="vqp" href="/?video=right">'
            '<div class="eks qz"><img src="//dl.justsextube.com/2.jpg" />'
            '</div></a><div class="fjp"><span class="thumb-duration">'
            '02:00</span></div><div class="mhx">'
            'Skyla Novea In Hot Doggy-style</div></div>'
        )

    monkeypatch.setattr(jst, "http_text", fake_http)
    results = jst.search_scenes("Skyla Novea In Hot Doggy-style")
    assert results[0]["url"].endswith("video=right")
    assert len(seen) > 1
    assert "?q=" in seen[0]


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(jst, "_proxy_override", None)
    monkeypatch.setenv("JUSTSEXTUBE_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert jst._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("JUSTSEXTUBE_PROXY")
    assert jst._proxy() == "http://standard-proxy:3128"


def test_http_text_retries_directly_after_proxy_challenge(monkeypatch):
    monkeypatch.setattr(jst, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_text(url, proxy):
        calls.append(proxy)
        if proxy:
            raise jst.ScraperError("HTTP 403", status=403)
        return "<html>ok</html>"

    monkeypatch.setattr(jst, "_impersonated_text", fake_text)
    assert jst.http_text(SCENE_URL) == "<html>ok</html>"
    assert calls == ["http://proxy:3128", None]


def test_http_text_uses_flaresolverr_after_challenge(monkeypatch):
    monkeypatch.setattr(jst, "_proxy", lambda: None)
    monkeypatch.setattr(
        jst, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        jst, "_flaresolverr_text",
        lambda url, proxy, timeout_ms=None: "<html>solved</html>")
    assert jst.http_text(SCENE_URL) == "<html>solved</html>"


def test_http_text_raises_blocked_error_when_solver_is_unavailable(
        monkeypatch):
    monkeypatch.setattr(jst, "_proxy", lambda: None)
    monkeypatch.setattr(
        jst, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        jst, "_flaresolverr_text", lambda *args, **kwargs: None)
    with pytest.raises(jst.BlockedError):
        jst.http_text(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    def blocked(action, payload):
        raise jst.BlockedError("challenge did not clear")

    monkeypatch.setattr(jst, "stash_action", blocked)
    monkeypatch.setattr(jst, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert jst.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"


def test_stash_scene_by_url_reads_payload(monkeypatch, capsys):
    monkeypatch.setattr(jst, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        jst, "fetch_scene", lambda url: {"title": "T", "url": url})
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert jst.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "T"
    assert result["urls"] == [SCENE_URL]


def test_flaresolverr_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(jst, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(jst, "request_with_session", fake_request)
    assert jst._flaresolverr_text(SCENE_URL, "http://proxy:3128") == "<html/>"
    assert calls["kwargs"]["session"] == jst.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "http://proxy:3128"
