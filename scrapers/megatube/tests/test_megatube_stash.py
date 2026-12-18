import datetime
import importlib.util
import json
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "megatube_scraper.py"
SPEC = importlib.util.spec_from_file_location("megatube_scraper", SCRAPER)
megatube = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(megatube)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.megatube.xxx/videos/115817/"
    "hard-fuck-for-petite-autumn-briggs-and-orgasm/"
)
PERFORMER_URL = "https://www.megatube.xxx/autumn-briggs.pornstar"
SEARCH_URL = "https://www.megatube.xxx/search/?q=Autumn+Briggs"
TODAY = datetime.date(2026, 12, 19)


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv("MEGATUBE_PROXY", "socks5://user:pass@proxy:1080")
    assert megatube._proxy() == "socks5h://user:pass@proxy:1080"


@pytest.mark.parametrize("value,expected", [
    ("29min 35sec", 1775),
    ("29 minutes 35 seconds", 1775),
    ("29m:35s", 1775),
    ("1h:02m:03s", 3723),
    ("29:35", 1775),
    ("11 016", None),
    ("", None),
])
def test_parse_duration(value, expected):
    assert megatube._parse_duration(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("3 years ago", "2023-12-20"),
    ("2 weeks ago", "2026-12-05"),
    ("yesterday", "2026-12-18"),
    ("today", "2026-12-19"),
    ("1 year ago", "2025-12-19"),
    ("", None),
])
def test_parse_relative_date(value, expected):
    assert megatube._parse_relative_date(value, TODAY) == expected


def test_parse_scene():
    scene = megatube.parse_scene(SCENE_HTML, SCENE_URL, today=TODAY)

    assert scene["title"] == "Hard fuck for Petite Autumn Briggs and orgasm"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://www.megatube.xxx/contents/videos_sources/"
        "115000/115817/screenshots/9.jpg")
    assert scene["duration"] == 1775
    assert scene["date"] == "2023-12-20"
    assert scene["studio"] == {
        "name": "Bangbros",
        "url": "https://www.megatube.xxx/bangbros.porn-review",
    }
    assert scene["performers"] == [{
        "name": "Autumn Briggs",
        "url": PERFORMER_URL,
    }]
    assert "Autumn Briggs did the damn thing" in scene["details"]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names[:4] == ["Game", "Public", "Babe", "Shy"]
    assert "Natural Tits" in tag_names
    assert "White" in tag_names
    assert tag_names.count("Hardcore") == 1


def test_parse_scene_falls_back_to_og_and_player_brand():
    html = SCENE_HTML
    html = html.replace(
        '<div class="headline-breadcrumbs p-ig">\n'
        "\t\t\t<h1>Hard fuck for Petite Autumn Briggs and orgasm </h1>\n"
        "\n\t\t</div>", "")
    html = html.replace(
        '<meta property="og:title" content="Hard fuck for Petite Autumn '
        'Briggs and orgasm"/>',
        '<meta property="og:title" content="Fallback Title"/>')
    html = re.sub(
        r'<div class="item">\s*Paysite:.*?</div>', "", html, flags=re.S)
    scene = megatube.parse_scene(html, SCENE_URL, today=TODAY)

    assert scene["title"] == "Fallback Title"
    assert scene["studio"] == {"name": "Bangbros"}


def test_parse_scene_list():
    scenes = megatube.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == "Autumn Briggs makes wonders with her feet"
    assert first["url"] == (
        "https://www.megatube.xxx/videos/47305/"
        "autumn-briggs-makes-wonders-with-her-feet/")
    assert first["duration"] == 1023
    assert first["image"] == (
        "https://img01.mt-static.com/vth/47000/47305/400x225/6.jpg")
    assert first["studio"]["name"] == "Bangbros"
    assert first["performers"][0]["name"] == "Autumn Briggs"
    assert scenes[1]["duration"] == 1407


def test_parse_performer():
    performer = megatube.parse_performer(PERFORMER_HTML, PERFORMER_URL)
    assert performer == {"name": "Autumn Briggs", "url": PERFORMER_URL}


def test_parse_performer_with_image_and_description():
    html = PERFORMER_HTML.replace(
        '<span class="no-thumb">no image</span>',
        '<img src="https://img01.mt-static.com/model/autumn.jpg" alt="Autumn">')
    html = html.replace(
        "<p>No description</p>",
        "<p>Petite blonde performer from the United States.</p>")
    performer = megatube.parse_performer(html, PERFORMER_URL)
    assert performer["image"] == (
        "https://img01.mt-static.com/model/autumn.jpg")
    assert performer["details"] == (
        "Petite blonde performer from the United States.")


def test_url_detection_and_normalisation():
    assert megatube.is_scene_url(SCENE_URL)
    assert megatube.is_scene_url(SCENE_URL.rstrip("/"))
    assert megatube.is_scene_url(
        "https://www.megatube.xxx/videos/115817/embed/")
    assert not megatube.is_scene_url(PERFORMER_URL)
    assert megatube.is_performer_url(PERFORMER_URL)
    assert not megatube.is_performer_url(SCENE_URL)
    assert megatube.performer_url_from("Autumn Briggs") == PERFORMER_URL
    assert megatube.performer_url_from(PERFORMER_URL + "/") == PERFORMER_URL


@pytest.mark.parametrize("raw,expected", [
    ("Hard.fuck.for.Petite.Autumn.Briggs.mp4",
     "Hard fuck for Petite Autumn Briggs"),
    ("Title - MegaTube.xxx.mp4", "Title"),
    ("Title MegaTube XXX Videos", "Title"),
    ("Title - Porn Tube, Sex Videos - MegaTube.xxx", "Title"),
])
def test_clean_title(raw, expected):
    assert megatube.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = megatube.parse_scene_list(SEARCH_HTML)
    assert megatube.pick_best_scene(
        scenes, "Autumn Briggs makes wonders with her feet") is scenes[0]
    assert megatube.pick_best_scene(scenes, "unrelated title") is scenes[0]
    assert megatube.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        megatube, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        megatube, "fetch_scene",
        lambda url: {"title": "Autumn Briggs makes wonders with her feet",
                     "url": url})
    fragment = megatube.scene_for_title(
        "Autumn Briggs makes wonders with her feet")
    assert fragment["url"] == scenes[0]["url"]


def test_scene_for_title_falls_back_to_card_when_page_fails(monkeypatch):
    scenes = megatube.parse_scene_list(SEARCH_HTML)

    def fail(url):
        raise megatube.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(
        megatube, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(megatube, "fetch_scene", fail)
    fragment = megatube.scene_for_title(
        "Autumn Briggs makes wonders with her feet")
    assert fragment["title"] == "Autumn Briggs makes wonders with her feet"


def test_stash_actions(monkeypatch):
    def fake_http(url, proxy=None):
        if "/videos/" in url:
            return SCENE_HTML
        if ".pornstar" in url:
            return PERFORMER_HTML
        if url.startswith("https://www.megatube.xxx/search/"):
            return SEARCH_HTML
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(megatube, "http_text", fake_http)

    scene = megatube.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "Hard fuck for Petite Autumn Briggs and orgasm"
    assert scene["duration"] == 1775

    results = megatube.stash_action("sceneByName", {"name": "Autumn Briggs"})
    assert [item["url"] for item in results] == [
        "https://www.megatube.xxx/videos/47305/"
        "autumn-briggs-makes-wonders-with-her-feet/",
        "https://www.megatube.xxx/videos/47447/"
        "autumn-briggs-doing-the-proper-oral-workout/",
    ]

    fragment = megatube.stash_action(
        "sceneByFragment", {"title": "Autumn Briggs makes wonders with her feet"})
    assert fragment["url"].startswith("https://www.megatube.xxx/videos/")

    by_url = megatube.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})
    assert by_url["title"] == "Hard fuck for Petite Autumn Briggs and orgasm"

    performer = megatube.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer == {"name": "Autumn Briggs", "url": PERFORMER_URL}

    performer_results = megatube.stash_action(
        "performerByName", {"name": "Autumn Briggs"})
    assert performer_results[0]["name"] == "Autumn Briggs"

    performer_fragment = megatube.stash_action(
        "performerByFragment", {"name": "Autumn Briggs"})
    assert performer_fragment == {"name": "Autumn Briggs", "url": PERFORMER_URL}


def test_performer_for_name_falls_back_to_scene_cast(monkeypatch):
    def fake_http(url, proxy=None):
        if url == "https://www.megatube.xxx/not-direct.pornstar":
            raise megatube.ScraperError("HTTP 404", status=404)
        if ".pornstar" in url:
            return PERFORMER_HTML
        if url.startswith("https://www.megatube.xxx/search/"):
            return SEARCH_HTML
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(megatube, "http_text", fake_http)
    # The slug derived from the name does not match the direct fixture URL,
    # so force the direct attempt to hit the 404 path.
    monkeypatch.setattr(
        megatube, "_slugify", lambda value: "not-direct")
    performer = megatube.performer_for_name("Autumn Briggs")
    assert performer == {"name": "Autumn Briggs", "url": PERFORMER_URL}


def test_scene_fragment_miss_returns_empty(monkeypatch):
    monkeypatch.setattr(
        megatube, "search_scenes", lambda title, limit=20: [])
    assert megatube.stash_action("sceneByFragment", {"title": "unknown"}) == {}
    assert megatube.stash_action(
        "performerByFragment", {"name": "unknown"}) == {}


def test_stash_result_converts_url_and_normalises_tags():
    result = megatube._stash_result({
        "url": SCENE_URL,
        "tags": [{"name": "small-tits"}, {"name": "cum-shot"}],
        "studio": {"name": "Bangbros", "url": "https://example.test/studio"},
        "performers": [{"name": "Autumn Briggs", "url": PERFORMER_URL}],
    })
    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert [tag["name"] for tag in result["tags"]] == [
        "Small Tits", "Cum Shot"]
    assert result["studio"]["urls"] == ["https://example.test/studio"]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]


def test_cli_scene(monkeypatch, capsys):
    monkeypatch.setattr(
        megatube, "fetch_scene", lambda url: {"title": "Scene"})
    assert megatube.main(["scene", SCENE_URL]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Scene"
