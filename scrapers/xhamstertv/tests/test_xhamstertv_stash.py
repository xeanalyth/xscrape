"""Parser, Stash protocol and search tests for the xHamster TV scraper."""

import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).resolve().parents[1] / "xhamstertv_scraper.py"
SPEC = importlib.util.spec_from_file_location("xhamstertv_scraper", SCRAPER)
xhamstertv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xhamstertv)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

VIDEO_URL = "https://xhamster.tv/video/sample-scene/"
PERFORMER_URL = "https://xhamster.tv/model/laina-lancer/"


def test_parse_scene():
    scene = xhamstertv.parse_scene(VIDEO_HTML, VIDEO_URL)

    assert scene["title"] == "Sample Scene"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["date"] == "2019-04-27"
    assert scene["duration"] == 3650
    assert scene["image"] == (
        "https://xhamster.tv/thumbs/4506/038_sample.jpg")
    assert scene["performers"] == [
        {
            "name": "Erica Lightspeed",
            "urls": ["https://xhamster.tv/model/erica-lightspeed/"],
        },
        {
            "name": "Indira Popov",
            "urls": ["https://xhamster.tv/model/indira-popov/"],
        },
    ]
    assert scene["tags"] == [
        {"name": "Indian"},
        {"name": "Amateur"},
        {"name": "For A Couple"},
        {"name": "Real"},
    ]
    assert "details" not in scene
    assert "studio" not in scene


def test_parse_search():
    results = xhamstertv.parse_search(SEARCH_HTML, limit=5)

    assert len(results) == 2
    assert results[0] == {
        "title": "Sample Scene",
        "urls": ["https://xhamster.tv/video/sample-scene/"],
        "image": "https://xhamster.tv/thumbs/4506/038_sample.jpg",
        "duration": 3650,
    }
    assert results[1]["title"] == "Another Scene & More"
    assert results[1]["urls"] == [
        "https://xhamster.tv/video/another-scene/"]
    assert results[1]["duration"] == 640


def test_parse_performer():
    performer = xhamstertv.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Laina Lancer",
        "urls": [PERFORMER_URL],
    }


@pytest.mark.parametrize("value,expected", [
    (VIDEO_URL, VIDEO_URL),
    ("https://www.xhamster.tv/video/sample-scene", VIDEO_URL),
    ("https://xhamster.tv/de/video/sample-scene/", VIDEO_URL),
    ("https://xhamster.tv/gay/video/sample-scene/",
     "https://xhamster.tv/gay/video/sample-scene/"),
    ("https://xhamster.tv/de/shemale/video/sample-scene/",
     "https://xhamster.tv/shemale/video/sample-scene/"),
    ("sample-scene", VIDEO_URL),
    ("/video/sample-scene/", VIDEO_URL),
])
def test_scene_url_from(value, expected):
    assert xhamstertv.scene_url_from(value) == expected


@pytest.mark.parametrize("value,expected", [
    (PERFORMER_URL, PERFORMER_URL),
    ("https://xhamster.tv/de/model/laina-lancer/", PERFORMER_URL),
    ("https://xhamster.tv/gay/model/laina-lancer/",
     "https://xhamster.tv/gay/model/laina-lancer/"),
    ("laina-lancer", PERFORMER_URL),
])
def test_performer_url_from(value, expected):
    assert xhamstertv.performer_url_from(value) == expected


def test_url_validation_rejects_other_hosts_and_paths():
    assert not xhamstertv.is_scene_url(
        "https://xhamster.com/videos/sample-scene-123")
    assert not xhamstertv.is_scene_url(PERFORMER_URL)
    assert not xhamstertv.is_performer_url(VIDEO_URL)
    with pytest.raises(xhamstertv.ScraperError):
        xhamstertv.scene_url_from("https://example.com/video/sample-scene/")
    with pytest.raises(xhamstertv.ScraperError):
        xhamstertv.performer_url_from(VIDEO_URL)


@pytest.mark.parametrize("value,expected", [
    ("Sample Scene - xHamster.TV.mp4", "Sample Scene"),
    ("Sample Scene [xhamstertv].mp4", "Sample Scene"),
    ("Sample.Scene.1080p.mp4", "Sample Scene"),
    ("/downloads/Sample Scene - xHamster TV.mp4", "Sample Scene"),
])
def test_clean_title(value, expected):
    assert xhamstertv.clean_title(value) == expected


def test_search_slug_matches_site_form():
    assert xhamstertv.build_search_url("Sample Scene") == (
        "https://xhamster.tv/search/sample-scene/")
    assert xhamstertv.build_search_url("Real Indian: Couple's Scene!") == (
        "https://xhamster.tv/search/real-indian-couples-scene/")


def _fake_http(url, *args, **kwargs):
    if "/search/" in url:
        return SEARCH_HTML
    if "/model/" in url:
        return PERFORMER_HTML
    if "/video/" in url:
        return VIDEO_HTML
    raise AssertionError(f"unexpected URL: {url}")


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(xhamstertv, "http_text", _fake_http)

    scene = xhamstertv.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"] == "Sample Scene"
    assert scene["duration"] == 3650


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(xhamstertv, "http_text", _fake_http)

    results = xhamstertv.stash_action(
        "sceneByName", {"name": "Sample Scene"})

    assert isinstance(results, list)
    assert results[0]["urls"] == [VIDEO_URL]


def test_stash_scene_fragments(monkeypatch):
    monkeypatch.setattr(xhamstertv, "http_text", _fake_http)

    by_url = xhamstertv.stash_action(
        "sceneByFragment", {"urls": [VIDEO_URL]})
    assert by_url["title"] == "Sample Scene"

    by_title = xhamstertv.stash_action(
        "sceneByQueryFragment", {"title": "Sample Scene"})
    assert by_title["title"] == "Sample Scene"

    by_file = xhamstertv.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/downloads/Sample Scene - xHamster TV.mp4"}]})
    assert by_file["title"] == "Sample Scene"


def test_stash_performer_actions(monkeypatch):
    monkeypatch.setattr(xhamstertv, "http_text", _fake_http)

    by_url = xhamstertv.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert by_url == {"name": "Laina Lancer", "urls": [PERFORMER_URL]}

    by_name = xhamstertv.stash_action(
        "performerByName", {"name": "Laina Lancer"})
    assert by_name == [{"name": "Laina Lancer", "urls": [PERFORMER_URL]}]

    by_fragment = xhamstertv.stash_action(
        "performerByFragment", {"urls": [PERFORMER_URL]})
    assert by_fragment == {"name": "Laina Lancer", "urls": [PERFORMER_URL]}


def test_performer_for_name_falls_back_to_scene_cast(monkeypatch):
    calls = []

    def fake_fetch_performer(value):
        calls.append(value)
        if value == "erica-lightspeed":
            raise xhamstertv.ScraperError("HTTP 404", status=404)
        return {"name": "Erica Lightspeed",
                "urls": ["https://xhamster.tv/model/erica-lightspeed/"]}

    monkeypatch.setattr(xhamstertv, "fetch_performer", fake_fetch_performer)
    monkeypatch.setattr(xhamstertv, "search_scenes",
                        lambda *a, **k: [{"title": "Sample Scene",
                                          "urls": [VIDEO_URL]}])
    monkeypatch.setattr(xhamstertv, "fetch_scene",
                        lambda *a, **k: xhamstertv.parse_scene(
                            VIDEO_HTML, VIDEO_URL))

    performer = xhamstertv.performer_for_name("Erica Lightspeed")

    assert performer["name"] == "Erica Lightspeed"
    assert calls == ["erica-lightspeed",
                     "https://xhamster.tv/model/erica-lightspeed/"]


def test_stash_result_normalises_tags_urls_and_duration():
    result = xhamstertv._stash_result({
        "url": VIDEO_URL,
        "duration": 3650,
        "tags": [{"name": "real couple"}, {"name": "Real Couple"}],
        "performers": [{"name": "Laina Lancer", "url": PERFORMER_URL}],
    })

    assert result["urls"] == [VIDEO_URL]
    assert "url" not in result
    assert result["duration"] == "3650"
    assert result["tags"] == [{"name": "Real Couple"}]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]


def test_cli_stash_error_shapes(monkeypatch, capsys):
    def fail(action, payload):
        raise xhamstertv.ScraperError("boom")

    monkeypatch.setattr(xhamstertv, "stash_action", fail)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    assert xhamstertv.main(["--stash", "sceneByName"]) == 0
    assert capsys.readouterr().out.strip() == "[]"

    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert xhamstertv.main(["--stash", "sceneByURL"]) == 0
    assert capsys.readouterr().out.strip() == "{}"

    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert xhamstertv.main(["--stash", "performerByName"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_cli_stdout_is_json(monkeypatch, capsys):
    monkeypatch.setattr(xhamstertv, "http_text", _fake_http)
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": VIDEO_URL})))

    assert xhamstertv.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["urls"] == [VIDEO_URL]
    assert output["duration"] == "3650"
