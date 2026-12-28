import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornotubeguru_scraper.py"
SPEC = importlib.util.spec_from_file_location(
    "pornotubeguru_scraper", SCRAPER)
pg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pg)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.pornotubeguru.com/?v=OxNG97jD7Ns&c=bisexual")
RELATED_URL = (
    "https://www.pornotubeguru.com/c/?"
    "g=%3DwWY1hXZzlmY9MmJuVnMBh3cyhEOt9UP29zL&t=25800"
    "&i=40231200&c=bisexual&s=0")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_trigger_words_function_and_cli(tmp_path):
    import subprocess
    import sys

    assert pg.trigger_words() == ["PornoTubeguru", "Porn Tubeguru"]
    result = subprocess.run(
        [sys.executable, str(SCRAPER), "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == ["PornoTubeguru", "Porn Tubeguru"]


def test_parse_scene():
    scene = pg.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "young amateur teenage bisex threesome - boy boy girl")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://i.pornotubeguru.com/vs/55448899.jpg"
    assert scene["duration"] == 424
    assert [tag["name"] for tag in scene["tags"]] == [
        "Bisexual", "Teen", "Blowjob"]


def test_parse_scene_list():
    scenes = pg.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == (
        "Older grandpa pulverizes harmless teenager in bathroom and jizzes "
        "in her")
    assert scenes[0]["url"] == (
        "https://www.pornotubeguru.com/?v=Otyr4uT6ALc&c=bathroom")
    assert scenes[0]["image"] == (
        "https://i.pornotubeguru.com/t2/50854929.jpg")
    assert scenes[0]["duration"] == 368
    assert scenes[1]["url"] == (
        "https://www.pornotubeguru.com/?v=OtqnwvYpM1V&c=anal")
    assert scenes[1]["duration"] == 615
    assert len(scenes) == 20


def test_is_scene_url():
    assert pg.is_scene_url(SCENE_URL)
    assert pg.is_scene_url(
        "https://www.pornotubeguru.com/?c=bisexual&v=OxNG97jD7Ns")
    assert pg.is_scene_url(RELATED_URL)
    assert not pg.is_scene_url(
        "https://www.pornotubeguru.com/?search=teen")
    assert not pg.is_scene_url(
        "https://example.com/?v=OxNG97jD7Ns")


def test_clean_title():
    assert pg.clean_title(
        "young amateur teenage bisex threesome - boy boy girl") == (
        "young amateur teenage bisex threesome boy boy girl")


def test_pick_best():
    items = [{"title": "Other Scene"}, {"title": "Exact Scene"}]
    assert pg.pick_best(items, "Exact Scene") is items[1]


def test_search_queries_shorten_long_titles():
    queries = pg._search_queries(
        "young amateur teenage bisex threesome - boy boy girl")
    assert queries[0] == (
        "young amateur teenage bisex threesome boy boy girl")
    assert queries[-1] == "young amateur"
    assert len(queries) <= pg.MAX_SEARCH_QUERIES


def test_search_scenes_retries_with_shorter_query(monkeypatch):
    seen = []

    def fake_http(url):
        seen.append(url)
        if "Hot+Doggy" in url:
            return (
                '<div><span class="zsi">01:00</span>'
                '<a href="/?v=wrong1&amp;c=anal" class="lpo">'
                '<img src="//i.pornotubeguru.com/t2/1.jpg"></a>'
                '<span class="skb">Unrelated Title</span></div>'
            )
        return (
            '<div><span class="zsi">02:00</span>'
            '<a href="/?v=right1&amp;c=ass" class="lpo">'
            '<img src="//i.pornotubeguru.com/t2/2.jpg"></a>'
            '<span class="skb">Skyla Novea In Hot Doggy-style</span></div>'
        )

    monkeypatch.setattr(pg, "http_text", fake_http)
    results = pg.search_scenes("Skyla Novea In Hot Doggy-style")
    assert results[0]["url"].endswith("v=right1&c=ass")
    assert len(seen) > 1


def test_scene_for_title_returns_hydrated_scene(monkeypatch):
    monkeypatch.setattr(
        pg, "search_scenes",
        lambda title, limit=100: [{"title": title, "url": SCENE_URL}])
    monkeypatch.setattr(
        pg, "fetch_scene",
        lambda url: {"title": "Hydrated Title", "url": url})
    scene = pg.scene_for_title(
        "young amateur teenage bisex threesome - boy boy girl")
    assert scene["title"] == "Hydrated Title"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(pg, "_proxy_override", None)
    monkeypatch.setenv(
        "PORNOTUBEGURU_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert pg._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("PORNOTUBEGURU_PROXY")
    assert pg._proxy() == "http://standard-proxy:3128"


def test_http_text_retries_directly_after_proxy_challenge(monkeypatch):
    monkeypatch.setattr(pg, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_text(url, proxy):
        calls.append(proxy)
        if proxy:
            raise pg.ScraperError("HTTP 403", status=403)
        return "<html>ok</html>"

    monkeypatch.setattr(pg, "_impersonated_text", fake_text)
    assert pg.http_text(SCENE_URL) == "<html>ok</html>"
    assert calls == ["http://proxy:3128", None]


def test_http_text_uses_flaresolverr_after_challenge(monkeypatch):
    monkeypatch.setattr(pg, "_proxy", lambda: None)
    monkeypatch.setattr(
        pg, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        pg, "_flaresolverr_text",
        lambda url, proxy, timeout_ms=None: "<html>solved</html>")
    assert pg.http_text(SCENE_URL) == "<html>solved</html>"


def test_http_text_raises_blocked_error_when_solver_is_unavailable(
        monkeypatch):
    monkeypatch.setattr(pg, "_proxy", lambda: None)
    monkeypatch.setattr(
        pg, "_impersonated_text",
        lambda url, proxy: "<html>Just a moment...</html>")
    monkeypatch.setattr(
        pg, "_flaresolverr_text", lambda *args, **kwargs: None)
    with pytest.raises(pg.BlockedError):
        pg.http_text(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    def blocked(action, payload):
        raise pg.BlockedError("challenge did not clear")

    monkeypatch.setattr(pg, "stash_action", blocked)
    monkeypatch.setattr(pg, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert pg.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"


def test_stash_scene_by_url_reads_payload(monkeypatch, capsys):
    monkeypatch.setattr(pg, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        pg, "fetch_scene", lambda url: {"title": "T", "url": url})
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert pg.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "T"
    assert result["urls"] == [SCENE_URL]


def test_flaresolverr_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(pg, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(pg, "request_with_session", fake_request)
    assert pg._flaresolverr_text(SCENE_URL, "http://proxy:3128") == "<html/>"
    assert calls["kwargs"]["session"] == pg.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "http://proxy:3128"
