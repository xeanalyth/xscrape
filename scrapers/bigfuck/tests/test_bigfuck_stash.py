import datetime as dt
import importlib.util
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "bigfuck_scraper.py"
SPEC = importlib.util.spec_from_file_location("bigfuck_scraper", SCRAPER)
bigfuck = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bigfuck)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://bigfuck.tv/video/352600/"
    "punishgals-fetish-hard-ramming-in-company-with-sydney-cole/"
)
EMBED_URL = (
    "https://bigfuck.tv/embed/352600/"
    "punishgals-fetish-hard-ramming-in-company-with-sydney-cole"
)
PERFORMER_URL = "https://bigfuck.tv/stars/sydney-cole/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_manifest_and_site_urls():
    manifest = (PACKAGE / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: bigfuck$", manifest, re.M)
    assert "bigfuck.yml" in manifest
    assert "bigfuck_scraper.py" in manifest
    assert bigfuck.scene_url_from(SCENE_URL) == SCENE_URL
    assert bigfuck.scene_url_from(EMBED_URL) == EMBED_URL
    assert bigfuck.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert bigfuck.performer_url_from("Sydney Cole") == PERFORMER_URL


def test_parse_scene():
    scene = bigfuck.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "PunishGals - Fetish hard ramming in company with Sydney Cole")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2018-07-06"
    assert scene["duration"] == 480
    assert scene["code"] == "352600"
    assert scene["image"].startswith("https://dicdn.bigfuck.tv/")
    assert scene["studio"] == {
        "name": "TeamSkeet",
        "url": "https://bigfuck.tv/channels/teamskeet/",
    }
    assert scene["performers"] == [
        {"name": "Sydney Cole", "url": PERFORMER_URL}]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Hardcore", "Threesome", "HD Porn", "Fucking", "Girl", "Porn",
        "Destroyed", "18", "Sex",
    ]
    assert "details" not in scene


def test_parse_embed_scene_uses_canonical_url():
    scene = bigfuck.parse_scene(fixture("embed.html"), EMBED_URL)

    assert scene["title"] == (
        "PunishGals - Fetish hard ramming in company with Sydney Cole")
    assert scene["url"] == SCENE_URL
    assert scene["duration"] == 480
    assert scene["image"].startswith("https://dicdn.bigfuck.tv/")
    assert "performers" not in scene
    assert "date" not in scene


def test_parse_search_list():
    scenes = bigfuck.parse_scene_list(fixture("search.html"), limit=10)

    assert [scene["title"] for scene in scenes] == [
        "PunishGals - Rough sex with blonde haired Sierra Nicole",
        "PunishGals - Fetish hard ramming in company with Sydney Cole",
    ]
    assert scenes[0]["url"] == (
        "https://bigfuck.tv/video/326282/"
        "punishgals-rough-sex-with-blonde-haired-sierra-nicole/")
    assert scenes[0]["duration"] == 470
    assert scenes[0]["date"] == "2018-05-28"
    assert scenes[1]["url"] == SCENE_URL
    assert scenes[1]["duration"] == 480


def test_parse_performer():
    performer = bigfuck.parse_performer(
        fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Sydney Cole"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"].endswith(
        "/pornstar/312/6a861a1a87e9e8cca392ea0f43e4f7ad.jpg")
    assert performer["aliases"] == "Molly Maurin Fitzsimmons"
    assert performer["gender"] == "Female"
    assert performer["birthdate"] == "1995-11-02"
    assert performer["country"] == "US"
    assert performer["height"] == "157"
    assert performer["weight"] == "47"
    assert performer["details"].startswith("One look at Sydney Cole")


def test_scene_by_fragment_uses_search(monkeypatch):
    scene_html = fixture("scene.html")
    search_html = fixture("search.html")

    def fake_http(url, proxy=None):
        if "/s/" in url:
            return search_html
        return scene_html

    monkeypatch.setattr(bigfuck, "http_text", fake_http)
    scene = bigfuck.stash_action("sceneByFragment", {
        "files": [{
            "path": (
                "/media/PunishGals - Fetish hard ramming in company with "
                "Sydney Cole.mp4")}],
    })

    assert scene["code"] == "352600"
    assert scene["title"].startswith("PunishGals - Fetish hard ramming")


def test_stash_scene_normalises_tags(monkeypatch):
    monkeypatch.setattr(
        bigfuck, "http_text", lambda url, proxy=None: fixture("scene.html"))
    result = bigfuck._stash_result(
        bigfuck.stash_action("sceneByURL", {"url": SCENE_URL}))
    assert result["urls"] == [SCENE_URL]
    assert [tag["name"] for tag in result["tags"]][:3] == [
        "Hardcore", "Threesome", "HD Porn"]


@pytest.mark.parametrize("value,expected", [
    ("PT8M", 480),
    ("PT1H2M3S", 3723),
    ("06:07", 367),
    ("", None),
])
def test_parse_duration(value, expected):
    assert bigfuck._parse_duration(value) == expected


def test_relative_date():
    assert bigfuck._parse_relative_date(
        "10 years ago", dt.date(2026, 12, 19)) == "2016-12-21"
