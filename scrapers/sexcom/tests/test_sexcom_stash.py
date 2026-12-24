import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "sexcom_scraper.py"
SPEC = importlib.util.spec_from_file_location("sexcom_scraper", SCRAPER)
sexcom = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sexcom)

PACKAGE = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.sex.com/en/videos/748202"
PERFORMER_URL = "https://www.sex.com/en/pornstars/8796"
TITLE = (
    "Nataly Engages in a Wild Threesome Featuring Double Penetration")
IMAGE = (
    "https://images.sxccdn.com/videos/748202/908/"
    "thumbnail.0000064.jpg.jpeg")
PERFORMER_IMAGE = (
    "https://images.sxccdn.com/actors/8796/120/"
    "standing_202311091209.jpeg")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_url_helpers():
    assert sexcom.normalize_url("sex.com/en/videos/748202/") == (
        "https://www.sex.com/en/videos/748202/")
    assert sexcom.normalize_url("https://sex.com/de/pornstars/8796") == (
        "https://www.sex.com/de/pornstars/8796")
    assert sexcom.is_scene_url(SCENE_URL)
    assert sexcom.is_scene_url("https://www.sex.com/de/videos/748202")
    assert sexcom.is_scene_url("https://www.sex.com/videos/748202")
    assert not sexcom.is_scene_url("https://www.sex.com/en/videos?search=x")
    assert not sexcom.is_scene_url("https://example.com/en/videos/748202")
    assert sexcom.is_performer_url(PERFORMER_URL)
    assert sexcom.is_performer_url("https://www.sex.com/pornstars/8796")
    assert not sexcom.is_performer_url("https://www.sex.com/en/pornstars")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(sexcom, "_proxy_override", None)
    monkeypatch.setenv("SEXCOM_PROXY", "socks5://user:pass@proxy:1080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard:3128")
    assert sexcom._proxy() == "socks5h://user:pass@proxy:1080"
    monkeypatch.delenv("SEXCOM_PROXY")
    assert sexcom._proxy() == "http://standard:3128"


def test_clean_title():
    assert sexcom.clean_title(
        "Nataly Engages... 1080p | Sex.com") == (
            "Nataly Engages")


def test_parse_scene():
    scene = sexcom.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == TITLE
    assert scene["urls"] == [SCENE_URL]
    assert scene["image"] == IMAGE
    assert scene["duration"] == 354
    assert scene["date"] == "2025-01-28"
    assert scene["studio"] == {
        "name": "Harmony Vision",
        "url": "https://www.sex.com/en/channels/530",
    }
    assert scene["performers"] == [{
        "name": "Nataly Von",
        "urls": ["https://www.sex.com/en/pornstars/8796"],
    }]
    assert scene["tags"] == [
        {"name": "Anal"},
        {"name": "Big Ass"},
        {"name": "Big Cock"},
        {"name": "Doggy Style"},
        {"name": "Threesome"},
    ]


def test_parse_scene_uses_flight_fallbacks():
    html = (
        '<html><body>'
        '<script>self.__next_f.push([1,"'
        '8:{\\"video\\":{\\"id\\":748202,\\"title\\":\\"A Scene\\",'
        '\\"durationSec\\":120,\\"posterImage\\":\\"poster.jpg\\",'
        '\\"channel\\":{\\"id\\":7,\\"name\\":\\"Studio\\"},'
        '\\"publishedAt\\":\\"2024-02-03T10:00:00Z\\"}}'
        '"])</script>'
        '<script>self.__next_f.push([1,"'
        'p:{\\"pornstars\\":[{\\"id\\":9,\\"name\\":\\"Jane Doe\\"}]}'
        '"])</script>'
        '</body></html>'
    )
    scene = sexcom.parse_scene(html, SCENE_URL)
    assert scene["title"] == "A Scene"
    assert scene["image"].endswith("/videos/748202/908/poster.jpg.jpeg")
    assert scene["duration"] == 120
    assert scene["date"] == "2024-02-03"
    assert scene["studio"]["name"] == "Studio"
    assert scene["performers"][0]["name"] == "Jane Doe"


def test_parse_search_list():
    scenes = sexcom.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 2
    assert scenes[0]["title"] == TITLE
    assert scenes[0]["urls"] == [SCENE_URL]
    assert scenes[0]["duration"] == 354
    assert scenes[0]["date"] == "2025-01-28"
    assert scenes[0]["image"] == IMAGE
    assert scenes[0]["studio"]["name"] == "Harmony Vision"
    assert scenes[1]["urls"] == ["https://www.sex.com/en/videos/1048813"]


def test_fetch_scene_embeds_artwork(monkeypatch):
    monkeypatch.setattr(sexcom, "http_text",
                        lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        sexcom, "_image_data_url",
        lambda url, page_url: "data:image/jpeg;base64,AAAA")
    scene = sexcom.fetch_scene("sex.com/en/videos/748202")
    assert scene["image"] == "data:image/jpeg;base64,AAAA"


def test_fetch_scene_drops_failed_artwork(monkeypatch):
    monkeypatch.setattr(sexcom, "http_text",
                        lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(sexcom, "_image_data_url",
                        lambda url, page_url: None)
    scene = sexcom.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    cards = sexcom.parse_scene_list(fixture("search.html"))
    assert sexcom.pick_best_scene(cards, TITLE) is cards[0]
    assert sexcom.pick_best_scene(cards, "unrelated title") is None

    monkeypatch.setattr(
        sexcom, "search_scenes",
        lambda query, limit=20: cards)
    monkeypatch.setattr(
        sexcom, "fetch_scene",
        lambda url: {"title": TITLE, "urls": [url]})
    scene = sexcom.scene_for_title(TITLE)
    assert scene["urls"] == [SCENE_URL]


def test_scene_by_fragment_uses_url_or_title(monkeypatch):
    monkeypatch.setattr(
        sexcom, "fetch_scene",
        lambda url: {"title": "From URL", "urls": [url]})
    assert sexcom._scene_from_fragment({"url": SCENE_URL})["title"] == (
        "From URL")
    assert sexcom._scene_from_fragment({
        "urls": [SCENE_URL]})["title"] == "From URL"

    monkeypatch.setattr(
        sexcom, "scene_for_title",
        lambda title: {"title": title, "urls": [SCENE_URL]})
    scene = sexcom._scene_from_fragment({
        "files": [{"path": "/downloads/" + TITLE + ".mp4"}]})
    assert scene["title"] == TITLE


def test_parse_performer():
    performer = sexcom.parse_performer(
        fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Nataly Von"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["image"] == PERFORMER_IMAGE
    assert performer["details"] == (
        "Nataly Von is a model from the Russian Federation. "
        "This synthetic biography exists only for parser tests.")
    assert performer["birthdate"] == "1988-05-12"
    assert performer["country"] == "Russian Federation"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Black"
    assert performer["eye_color"] == "Brown"
    assert performer["height"] == "163"
    assert performer["weight"] == "46"
    assert performer["tattoos"] == "Yes"
    assert "piercings" not in performer


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(sexcom, "http_text",
                        lambda url, **kwargs: fixture("performer.html"))
    monkeypatch.setattr(
        sexcom, "_image_data_url",
        lambda url, page_url: "data:image/jpeg;base64,BBBB")
    performer = sexcom.fetch_performer(PERFORMER_URL)
    assert performer["image"] == "data:image/jpeg;base64,BBBB"


def test_auto_suggest_parse_and_search(monkeypatch):
    payload = {
        "pornstars": [
            {"id": 8792, "name": "Nataly Gold",
             "standingThumbnail": "standing_gold"},
            {"id": 8796, "name": "Nataly Von",
             "standingThumbnail": "standing_202311091209"},
        ],
        "creators": [], "channels": [], "tags": [],
    }
    performers = sexcom.parse_auto_suggest(payload)
    assert [item["name"] for item in performers] == [
        "Nataly Gold", "Nataly Von"]
    assert performers[1]["urls"] == [PERFORMER_URL]
    assert performers[1]["image"] == PERFORMER_IMAGE

    calls = []

    def fake_json(url):
        calls.append(url)
        return payload

    monkeypatch.setattr(sexcom, "http_json", fake_json)
    results = sexcom.search_performers("Nataly Von")
    assert results[1]["name"] == "Nataly Von"
    assert "/portal/api/auto-suggest?" in calls[0]
    assert "pornstar-limit=20" in calls[0]
    assert "Nataly+Von" in calls[0]


def test_performer_for_name_prefers_exact_match(monkeypatch):
    monkeypatch.setattr(
        sexcom, "search_performers",
        lambda name, limit=20: [{
            "name": "Nataly Von",
            "urls": [PERFORMER_URL],
        }])
    monkeypatch.setattr(
        sexcom, "fetch_performer",
        lambda url: {"name": "Nataly Von", "urls": [url], "details": "Bio"})
    performer = sexcom.performer_for_name("Nataly Von")
    assert performer["details"] == "Bio"
    assert performer["urls"] == [PERFORMER_URL]


def test_performer_fragment_actions(monkeypatch):
    monkeypatch.setattr(
        sexcom, "fetch_performer",
        lambda url: {"name": "Nataly Von", "urls": [url]})
    assert sexcom._performer_from_fragment({
        "url": PERFORMER_URL})["name"] == "Nataly Von"
    monkeypatch.setattr(
        sexcom, "performer_for_name",
        lambda name: {"name": name, "urls": [PERFORMER_URL]})
    assert sexcom._performer_from_fragment({
        "name": "Nataly Von"})["name"] == "Nataly Von"
    assert sexcom._performer_from_fragment({"name": "Missing"})["name"] == (
        "Missing")


def test_stash_actions(monkeypatch):
    monkeypatch.setattr(
        sexcom, "http_text", lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(sexcom, "_image_data_url", lambda url, page_url: None)
    assert sexcom.stash_action(
        "sceneByURL", {"url": SCENE_URL})["title"] == TITLE
    monkeypatch.setattr(
        sexcom, "search_scenes", lambda query, limit=20: [{"title": TITLE}])
    assert sexcom.stash_action(
        "sceneByName", {"name": TITLE})[0]["title"] == TITLE
    monkeypatch.setattr(
        sexcom, "search_performers",
        lambda name, limit=20: [{"name": "Nataly Von",
                                 "urls": [PERFORMER_URL]}])
    assert sexcom.stash_action(
        "performerByName", {"name": "Nataly Von"})[0]["name"] == "Nataly Von"
    with pytest.raises(sexcom.ScraperError):
        sexcom.stash_action("unknownAction", {})


def test_manifest_and_yaml():
    manifest = (PACKAGE / "manifest").read_text(encoding="utf-8")
    yml = (PACKAGE / "sexcom.yml").read_text(encoding="utf-8")
    assert "id: sexcom" in manifest
    assert 'name: "Sex.com (XS)"' in manifest
    assert "  - sex.com/en/videos/" in manifest
    assert "  - sex.com/en/pornstars/" in manifest
    assert "- sexcom.yml" in manifest
    assert "- sexcom_scraper.py" in manifest
    for action in (
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment"):
        assert action + ":" in yml
    assert "../_xscrape_shared/search_images_scraper.py" in yml
    assert "sex.com/en/videos/" in yml
    assert "sex.com/en/pornstars/" in yml
