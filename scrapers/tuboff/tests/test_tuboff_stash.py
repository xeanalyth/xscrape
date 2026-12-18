import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "tuboff_scraper.py"
SPEC = importlib.util.spec_from_file_location("tuboff_scraper", SCRAPER)
tuboff = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tuboff)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.tuboff.com/12198/"
PERFORMER_URL = "https://www.tuboff.com/pornstars/izi-ashley/"
SEARCH_URL = "https://www.tuboff.com/search/?q=horny+ladies"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = tuboff.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Horny ladies are sharing long penis"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2016-06-08"
    assert scene["duration"] == 600
    assert scene["image"] == (
        "https://www.tuboff.com/videos/12000/12198/video.jpg")
    assert scene["details"] == (
        "Elegant lesbians having perfect bodies are enjoying passionate "
        "threesome with this lucky fellow. They are kissing passionately and "
        "getting penetrated deep.")
    assert scene["studio"] == {
        "name": "The Art Porn",
        "url": "https://www.tuboff.com/channels/theartporn/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Izi Ashley", "Silvia Jons"]
    assert scene["performers"][0]["url"] == PERFORMER_URL
    assert [tag["name"] for tag in scene["tags"]] == [
        "Brunette", "Big Tits", "Threesome", "Lesbian", "Blowjob",
        "Lingerie", "Stockings", "Licking",
    ]


def test_parse_scene_falls_back_to_json_ld():
    html = fixture("scene.html")
    html = html.replace(
        '<div class="player-title">\n          '
        '<h1>Horny ladies are sharing long penis</h1>\n        </div>', "")
    html = html.replace(
        "<h3>Elegant lesbians having perfect bodies are enjoying passionate "
        "threesome with this lucky fellow. They are kissing passionately and "
        "getting penetrated deep.</h3>", "")
    scene = tuboff.parse_scene(html, SCENE_URL)

    assert scene["title"] == "Horny ladies are sharing long penis"
    assert scene["details"].startswith("Elegant lesbians")


@pytest.mark.parametrize("value,expected", [
    ("08 Jun 2016", "2016-06-08"),
    ("2016-06-08T10:00:01-05:00", "2016-06-08"),
    ("", None),
])
def test_parse_date(value, expected):
    assert tuboff._parse_date(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("10:00", 600),
    ("1:02:03", 3723),
    ("PT00H10M00S", 600),
    ("600", 600),
    ("", None),
])
def test_parse_duration(value, expected):
    assert tuboff._parse_duration(value) == expected


def test_url_detection():
    assert tuboff.is_scene_url(SCENE_URL)
    assert tuboff.is_scene_url("https://tuboff.com/12198")
    assert not tuboff.is_scene_url("https://www.tuboff.com/pornstars/izi-ashley/")
    assert not tuboff.is_scene_url("https://example.com/12198/")
    assert tuboff.is_performer_url(PERFORMER_URL)
    assert tuboff.is_performer_url("https://tuboff.com/pornstars/izi-ashley")
    assert not tuboff.is_performer_url("https://www.tuboff.com/pornstars/")
    assert not tuboff.is_performer_url("https://www.tuboff.com/pornstars/page2/")
    assert not tuboff.is_performer_url(SCENE_URL)


def test_parse_scene_list():
    scenes = tuboff.parse_scene_list(fixture("search.html"), SEARCH_URL)

    assert len(scenes) == 3
    assert scenes[0]["title"] == "Horny ladies eat each other out"
    assert scenes[0]["url"] == "https://www.tuboff.com/38833/"
    assert scenes[0]["image"] == (
        "https://www.tuboff.com/videos/38000/38833/470x265.jpg")


def test_parse_performer():
    performer = tuboff.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert performer == {"name": "Izi Ashley", "url": PERFORMER_URL}


def test_clean_title_removes_site_noise():
    assert tuboff.clean_title(
        "Horny ladies are sharing long penis - Tuboff.com.mp4") == (
            "Horny ladies are sharing long penis")


def test_search_uses_search_route(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(tuboff, "http_text", fake_http_text)

    scenes = tuboff.search_scenes("Horny ladies", limit=2)

    assert requested == ["https://www.tuboff.com/search/?q=Horny+ladies"]
    assert len(scenes) == 2


def test_scene_by_url_stash_action(monkeypatch):
    monkeypatch.setattr(
        tuboff, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = tuboff.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Horny ladies are sharing long penis"
    assert scene["date"] == "2016-06-08"
    assert scene["performers"][0]["name"] == "Izi Ashley"


def test_scene_from_fragment_searches_by_title(monkeypatch):
    def fake_http_text(url, proxy=None):
        if "/search/" in url:
            return fixture("search.html")
        if "38833" in url:
            return fixture("scene.html")
        raise AssertionError(url)

    monkeypatch.setattr(tuboff, "http_text", fake_http_text)
    monkeypatch.setattr(
        tuboff, "fetch_scene",
        lambda url: {"title": "Horny ladies eat each other out", "url": url})

    scene = tuboff.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Horny ladies eat each other out.mp4"}],
    })

    assert scene["title"] == "Horny ladies eat each other out"


def test_performer_actions(monkeypatch):
    monkeypatch.setattr(
        tuboff, "http_text", lambda url, proxy=None: fixture("performer.html"))

    performer = tuboff.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Izi Ashley"

    results = tuboff.stash_action(
        "performerByName", {"name": "Izi Ashley"})
    assert results == [{"name": "Izi Ashley", "url": PERFORMER_URL}]

    fragment = tuboff.stash_action(
        "performerByFragment", {"name": "Izi Ashley"})
    assert fragment["name"] == "Izi Ashley"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(tuboff, "_proxy_override", None)
    monkeypatch.setenv("TUBOFF_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert tuboff._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("TUBOFF_PROXY")
    assert tuboff._proxy() == "http://standard-proxy:3128"
