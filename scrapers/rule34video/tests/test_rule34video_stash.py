import importlib.util
import json
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "rule34video_scraper.py"
SPEC = importlib.util.spec_from_file_location(
    "rule34video_scraper", SCRAPER)
rule34video = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rule34video)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")
FLASHVARS_HTML = (FIXTURES / "scene_flashvars.html").read_text(
    encoding="utf-8")

SCENE_URL = "https://rule34video.com/video/3126435/test-scene/"
FLASHVARS_URL = "https://rule34video.com/video/4231186/redesigned-scene/"
MODEL_URL = "https://rule34video.com/models/test-artist/"


def test_scene_url_matching():
    assert rule34video.is_scene_url(SCENE_URL)
    assert rule34video.is_scene_url(
        "https://rule34video.com/videos/3126435/test-scene/")
    assert not rule34video.is_scene_url(
        "https://rule34video.com/models/test-artist/")


def test_parse_scene():
    scene = rule34video.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Test Scene"
    assert scene["urls"] == [SCENE_URL]
    assert scene["image"] == "https://cdn.example.test/r34-thumb.jpg"
    assert scene["details"] == "A test scene description."
    assert scene["date"] == "2026-01-02"
    assert scene["duration"] == 90
    assert scene["studio"] == {
        "name": "Test Artist",
        "parent": {"name": "Rule34Video"},
    }
    assert [tag["name"] for tag in scene["tags"]] == [
        "3D", "Anal", "Blender"]


def test_parse_redesigned_scene_from_flashvars():
    scene = rule34video.parse_scene(FLASHVARS_HTML, FLASHVARS_URL)

    assert scene["title"] == "Redesigned Scene"
    assert scene["image"] == "https://cdn.example.test/flash.jpg"
    assert scene["details"] == "Description from flashvars."
    assert scene["date"] == "2026-01-01"
    assert scene["duration"] == 125
    assert scene["studio"] == {
        "name": "New Artist",
        "parent": {"name": "Rule34Video"},
    }
    assert [tag["name"] for tag in scene["tags"]] == [
        "3D", "MMD", "Blender", "Animation"]


def test_parse_search_cards():
    scenes = rule34video.parse_scene_cards(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "Test Scene"
    assert scenes[0]["urls"] == [SCENE_URL]
    assert scenes[0]["image"] == "https://cdn.example.test/r34-thumb.jpg"
    assert scenes[0]["duration"] == 90


def test_parse_performer():
    performer = rule34video.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer == {
        "name": "Test Artist",
        "urls": [MODEL_URL],
        "image": "https://cdn.example.test/artist.jpg",
        "details": "A test 3D artist.",
    }


def test_scene_by_query_fragment_searches_title(monkeypatch):
    def fake_http(url, proxy=None):
        if "/search/" in url:
            return SEARCH_HTML
        if "/video/" in url:
            return SCENE_HTML
        raise AssertionError(url)

    monkeypatch.setattr(rule34video, "http_text", fake_http)

    scene = rule34video.stash_action(
        "sceneByQueryFragment", {"title": "Test Scene"})

    assert scene["title"] == "Test Scene"
    assert scene["studio"]["name"] == "Test Artist"


def test_scene_by_fragment_numeric_filename(monkeypatch):
    seen = []

    def fake_scene(url):
        seen.append(url)
        return {"title": "From id", "urls": [url]}

    monkeypatch.setattr(rule34video, "scene_from_url", fake_scene)

    scene = rule34video.scene_from_fragment(
        {"filename": "3126435_test-scene.mp4"})

    assert scene["title"] == "From id"
    assert seen == ["https://rule34video.com/video/3126435/"]


def test_scene_by_fragment_title_with_trailing_number_searches(monkeypatch):
    seen = []

    def fake_scene(url):
        seen.append(url)
        return {"title": "From id", "urls": [url]}

    def fake_search(title):
        seen.append(f"search:{title}")
        return {"title": title, "urls": ["https://rule34video.com/video/1/"]}

    monkeypatch.setattr(rule34video, "scene_from_url", fake_scene)
    monkeypatch.setattr(rule34video, "scene_for_title", fake_search)

    scene = rule34video.scene_from_fragment(
        {"title": "Threeway facefucked sub gags on maledom cock 8382530"})

    assert scene["title"] == "Threeway facefucked sub gags on maledom cock 8382530"
    assert seen == [
        "search:Threeway facefucked sub gags on maledom cock 8382530"
    ]


def test_scene_by_fragment_bare_numeric_title(monkeypatch):
    seen = []

    def fake_scene(url):
        seen.append(url)
        return {"title": "From id", "urls": [url]}

    monkeypatch.setattr(rule34video, "scene_from_url", fake_scene)

    rule34video.scene_from_fragment({"title": "3126435"})

    assert seen == ["https://rule34video.com/video/3126435/"]


def test_scene_by_fragment_miss_returns_empty(monkeypatch):
    monkeypatch.setattr(
        rule34video, "scene_search", lambda *a, **k: [])

    assert rule34video.scene_from_fragment(
        {"title": "zzzz no match"}) == {}


def test_stash_scene_by_url(monkeypatch, capsys):
    monkeypatch.setattr(
        rule34video, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        "sys.stdin",
        __import__("io").StringIO(json.dumps({"url": SCENE_URL})))

    assert rule34video.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "Test Scene"


def _capture_solver_payload(monkeypatch, module, proxy):
    captured = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return (b'{"status": "ok", "solution": {"status": 200, '
                    b'"response": "<html/>", "cookies": []}}')

    class _Opener:
        def open(self, request, timeout=None):
            captured.update(json.loads(request.data.decode("utf-8")))
            return _Response()

    monkeypatch.setattr(module, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(module, "_proxy", lambda: proxy)
    monkeypatch.setattr(module, "_bypass_proxy", lambda url: False)
    monkeypatch.setattr(
        module.urllib.request, "build_opener", lambda *a, **k: _Opener())
    return captured


def test_flaresolverr_payload_forwards_proxy(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, rule34video, "http://user:p%40ss@proxy.example:3128")

    assert rule34video._flaresolverr_text(SCENE_URL) == "<html/>"
    assert captured["proxy"] == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["session"] == rule34video.FLARESOLVERR_SESSION


def test_flaresolverr_payload_skips_bypassed_hosts(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, rule34video, "http://proxy.example:3128")
    monkeypatch.setattr(rule34video, "_bypass_proxy", lambda url: True)

    assert rule34video._flaresolverr_text(SCENE_URL) == "<html/>"
    assert "proxy" not in captured
    assert captured["session"] == rule34video.FLARESOLVERR_SESSION
