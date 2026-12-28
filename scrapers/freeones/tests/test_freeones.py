import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRAPER = ROOT / "freeones_scraper.py"
SPEC = importlib.util.spec_from_file_location("freeones_scraper", SCRAPER)
freeones = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(freeones)

FIXTURES = Path(__file__).parent / "fixtures"
MOVIE_HTML = (FIXTURES / "movie.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")

SCENE_URL = "https://www.freeones.com/movie/atk-virtual-date-with-riley-reid/"
PERFORMER_URL = "https://www.freeones.com/riley-reid/bio/"


@pytest.fixture(autouse=True)
def _no_image_fetch(monkeypatch):
    monkeypatch.setattr(freeones, "_curl_cffi_available", lambda: False)


def test_trigger_words_function_and_cli(tmp_path):
    assert freeones.trigger_words() == ["Freeones", "Free Ones"]
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(SCRAPER), "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == ["Freeones", "Free Ones"]


def test_parse_scene():
    scene = freeones.parse_scene(MOVIE_HTML, SCENE_URL)
    assert scene["title"] == "ATK Virtual Date With Riley Reid"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2014-04-10"
    assert scene["duration"] == 8760
    assert scene["image"] == "https://thumbs-fsmgo.b-cdn.net/photo/front.jpg"
    assert scene["studio"] == {"name": "ATKingdom"}
    assert scene["performers"] == [{
        "name": "Riley Reid",
        "url": PERFORMER_URL,
    }]
    assert [tag["name"] for tag in scene["tags"]] == [
        "POV", "Small Tits", "Straight"]


def test_parse_group():
    group = freeones.parse_group(MOVIE_HTML, SCENE_URL)
    assert group["name"] == "ATK Virtual Date With Riley Reid"
    assert group["url"] == SCENE_URL
    assert group["date"] == "2014-04-10"
    assert group["duration"] == "8760"
    assert group["studio"] == {"name": "ATKingdom"}
    assert group["front_image"] == (
        "https://thumbs-fsmgo.b-cdn.net/photo/front.jpg")
    assert group["back_image"] == (
        "https://thumbs-fsmgo.b-cdn.net/photo/back.jpg")


def test_parse_performer():
    performer = freeones.parse_performer(PERFORMER_HTML, PERFORMER_URL)
    assert performer["name"] == "Riley Reid"
    assert performer["url"] == PERFORMER_URL
    assert performer["urls"] == [
        PERFORMER_URL,
        "https://twitter.com/rileyreidx3",
        "https://www.instagram.com/letrileylive",
        "https://www.reidmylips.com/",
    ]
    assert performer["birthdate"] == "1991-09-07"
    assert "death_date" not in performer
    assert performer["gender"] == "female"
    assert performer["country"] == "USA"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "brown"
    assert performer["eye_color"] == "green"
    assert performer["height"] == "160"
    assert performer["weight"] == "45"
    assert performer["measurements"] == "32A-23-34"
    assert performer["fake_tits"] == "No"
    assert performer["career_start"] == "2010"
    assert "career_end" not in performer
    assert performer["tattoos"] == (
        "Back Of Right Shoulder; XXX On Left Shoulder Blade")
    assert "piercings" not in performer
    assert performer["details"].startswith("Riley Reid is an award-winning")
    assert performer["image"].startswith(
        "https://thumbs-fsmgo.b-cdn.net/photo/D0dDoRJ2qf0a095Fr-U9/")


def test_parse_scene_list():
    scenes = freeones.parse_scene_list(SEARCH_HTML)
    assert scenes == [
        {"title": "ATK Virtual Date With Riley Reid", "url": SCENE_URL},
        {
            "title": "Riley Reid Is Evil",
            "url": "https://www.freeones.com/movie/riley-reid-is-evil/",
        },
    ]


def test_parse_performer_list():
    performers = freeones.parse_performer_list(SEARCH_HTML)
    assert performers == [{"name": "Riley Reid", "url": PERFORMER_URL}]


def test_url_helpers():
    assert freeones.scene_url_from(
        "https://www.freeones.com/vod/atk-virtual-date-with-riley-reid/") == (
            SCENE_URL)
    assert freeones.scene_url_from(SCENE_URL) == SCENE_URL
    assert freeones.performer_url_from(
        "https://www.freeones.com/riley-reid/") == PERFORMER_URL
    assert freeones.performer_url_from(
        "https://freeones.xxx/riley-reid/bio/") == PERFORMER_URL
    assert freeones.is_scene_url(SCENE_URL)
    assert freeones.is_performer_url(PERFORMER_URL)
    assert not freeones.is_scene_url(PERFORMER_URL)
    assert not freeones.is_performer_url(SCENE_URL)
    with pytest.raises(freeones.ScraperError):
        freeones.scene_url_from("https://example.com/movie/foo/")


def test_stash_scene_and_performer_actions(monkeypatch):
    monkeypatch.setattr(
        freeones, "http_text", lambda url, **kwargs: MOVIE_HTML)
    monkeypatch.setattr(
        freeones, "embed_image",
        lambda url, referer=None: "data:image/jpeg;base64,abc")
    scene = freeones.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "ATK Virtual Date With Riley Reid"
    assert scene["image"] == "data:image/jpeg;base64,abc"

    monkeypatch.setattr(
        freeones, "http_text", lambda url, **kwargs: PERFORMER_HTML)
    performer = freeones.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Riley Reid"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == "data:image/jpeg;base64,abc"


def test_stash_search_actions(monkeypatch):
    monkeypatch.setattr(
        freeones, "http_text", lambda url, **kwargs: SEARCH_HTML)
    scenes = freeones.stash_action(
        "sceneByName", {"name": "Riley Reid Is Evil"})
    assert scenes[1]["url"] == (
        "https://www.freeones.com/movie/riley-reid-is-evil/")
    performers = freeones.stash_action(
        "performerByName", {"name": "Riley Reid"})
    assert performers == [{"name": "Riley Reid", "url": PERFORMER_URL}]


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, **kwargs):
        if "?s=" in url:
            return SEARCH_HTML
        return MOVIE_HTML

    monkeypatch.setattr(freeones, "http_text", fake_http)
    scene = freeones.stash_action("sceneByFragment", {
        "files": [{
            "path": (
                "/library/ATK Virtual Date With Riley Reid - Freeones.mp4")
        }],
    })
    assert scene["title"] == "ATK Virtual Date With Riley Reid"
    assert scene["url"] == SCENE_URL
