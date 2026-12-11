import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "tporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("tporn_scraper", SCRAPER)
tporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tporn)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://tporn.xxx/en/video/49291410/"
    "deliverance-hot-wife-interrogation-episode-872/"
)
MODEL_URL = (
    "https://tporn.xxx/en/pornstars/rocco-siffredi/popular-now/1/")


def test_parse_video():
    scene = tporn.parse_video(VIDEO_HTML, VIDEO_URL)
    assert scene["title"] == "Deliverance Hot Wife Interrogation Episode 87"
    assert scene["code"] == "49291410"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["date"] == "2026-12-07"
    assert scene["duration"] == 360
    assert scene["studio"] == {"name": "Dirty Games"}
    assert scene["tags"] == [{"name": "Cartoon"}]
    assert scene["image"].endswith("49291410_3.webp")


def test_parse_video_falls_back_to_site_for_studio():
    markup = VIDEO_HTML.replace(
        '<span>Source:</span>\n'
        '          <a target="_blank" href="/en/sites/dirty-games/best-now/1/">'
        'Dirty Games</a>', "")
    scene = tporn.parse_video(markup, VIDEO_URL)
    assert scene["studio"] == {"name": "PornL"}


def test_parse_scene_list():
    scenes = tporn.parse_scene_list(SEARCH_HTML)
    assert len(scenes) == 2
    assert scenes[0]["code"] == "49291410"
    assert scenes[0]["title"] == "Deliverance Hot Wife Interrogation Episode 87"
    assert scenes[0]["duration"] == 360
    assert scenes[1]["code"] == "39256615"


def test_parse_performer():
    performer = tporn.parse_performer(MODEL_HTML, MODEL_URL)
    assert performer["name"] == "Rocco Siffredi"
    assert performer["url"] == MODEL_URL
    assert "4823" in performer["details"]


def test_scene_from_filename_uses_search(monkeypatch):
    monkeypatch.setattr(tporn, "http_text", lambda url, proxy=None: SEARCH_HTML)
    scene = tporn.stash_action("sceneByFragment", {
        "files": [{"path":
                   "/media/Deliverance Hot Wife Interrogation Episode 87.mp4"}],
    })
    assert scene["code"] == "49291410"


def test_scene_from_filename_enriches_best_match(monkeypatch):
    def fake_http(url, proxy=None):
        if "/video/" in url:
            return VIDEO_HTML
        return SEARCH_HTML

    monkeypatch.setattr(tporn, "http_text", fake_http)
    scene = tporn.stash_action("sceneByFragment", {
        "files": [{"path":
                   "/media/Deliverance Hot Wife Interrogation Episode 87.mp4"}],
    })
    assert scene["code"] == "49291410"
    assert scene["tags"] == [{"name": "Cartoon"}]
    assert scene["studio"] == {"name": "Dirty Games"}
    assert scene["date"] == "2026-12-07"
    assert "Deliverance" in scene["details"]


def test_scene_by_name_enriches_best_match(monkeypatch):
    def fake_http(url, proxy=None):
        if "/video/" in url:
            return VIDEO_HTML
        return SEARCH_HTML

    monkeypatch.setattr(tporn, "http_text", fake_http)
    scenes = tporn.stash_action(
        "sceneByName", {"name": "Deliverance Hot Wife Interrogation Episode 87"})
    assert scenes[0]["tags"] == [{"name": "Cartoon"}]
    assert scenes[0]["studio"] == {"name": "Dirty Games"}
    # Other cards still work and are not fetched.
    assert scenes[1]["code"] == "39256615"
    assert "tags" not in scenes[1]


def test_http_text_retries_transient_404(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(url)
        if len(calls) == 1:
            raise tporn.ScraperError(
                "Request failed for https://tporn.xxx/x: "
                "curl: (22) The requested URL returned error: 404")
        return "ok"

    monkeypatch.setattr(tporn, "_proxy", lambda: None)
    monkeypatch.setattr(tporn, "_urllib_text", fake_fetch)
    monkeypatch.setattr(tporn.time, "sleep", lambda _seconds: None)

    assert tporn.http_text("https://tporn.xxx/x") == "ok"
    assert len(calls) == 2


def test_http_text_does_not_retry_a_bad_request(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(url)
        raise tporn.ScraperError(
            "Request failed for https://tporn.xxx/x: "
            "curl: (22) The requested URL returned error: 400")

    monkeypatch.setattr(tporn, "_proxy", lambda: None)
    monkeypatch.setattr(tporn, "_urllib_text", fake_fetch)

    with pytest.raises(tporn.ScraperError):
        tporn.http_text("https://tporn.xxx/x")
    assert len(calls) == 1

