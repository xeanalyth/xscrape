"""Offline parser tests for the HotMovies scraper."""

import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).resolve().parents[1] / "hotmovies_scraper.py"
SPEC = importlib.util.spec_from_file_location("hotmovies_scraper", SCRAPER)
hotmovies = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hotmovies)

FIXTURES = Path(__file__).parent / "fixtures"
CLIP_URL = (
    "https://www.hotmovies.com/adult-clips/686350/"
    "katy-rose-enjoys-a-bisexual-threesome-with-two-studs")
MOVIE_URL = (
    "https://www.hotmovies.com/2723901/bi-curious-6-porn-video.html"
    "?studio=bi-empire")
PERFORMER_URL = "https://www.hotmovies.com/666880/katy-rose-pornstar.html"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    data = hotmovies.parse_scene(fixture("clip.html"), CLIP_URL)

    assert data["title"] == (
        "Katy Rose Enjoys a Bisexual Threesome with Two Studs")
    assert data["code"] == "686350"
    assert data["url"] == CLIP_URL
    assert data["date"] == "2019-09-25"
    assert data["duration"] == 2336
    assert data["image"] == (
        "https://imgs4cdn.adultempire.com/frame/2715420?w=640&tc=4520")
    assert data["studio"] == {
        "name": "Bi Empire",
        "url": "https://www.hotmovies.com/studios/94763/bi-empire",
    }
    assert data["performers"] == [{
        "name": "Katy Rose",
        "url": PERFORMER_URL,
    }]
    tag_names = [tag["name"] for tag in data["tags"]]
    assert tag_names[0] == "Anal Male With Male Anal Sex"
    assert "Bisexual" in tag_names
    assert tag_names.count("Bisexual") == 1


def test_parse_scene_list():
    scenes = hotmovies.parse_scene_list(fixture("clip_search.html"))

    assert len(scenes) == 3
    first = scenes[0]
    assert first["title"] == (
        "Katy Rose Enjoys a Bisexual Threesome with Two Studs")
    assert first["code"] == "521012"
    assert first["url"].endswith("/adult-clips/521012/katy-rose-enjoys-a-bisexual-threesome-with-two-studs")
    assert first["duration"] == 1560
    assert first["image"].startswith("https://imgs4cdn.adultempire.com/frame/")
    assert [item["code"] for item in scenes] == ["521012", "686350", "482078"]


def test_pick_best_scene():
    scenes = hotmovies.parse_scene_list(fixture("clip_search.html"))
    best = hotmovies.pick_best_scene(
        scenes, "Hot Couple Enjoys a Bisexual Threesome with a Muscular Stud")
    assert best["code"] == "482078"


def test_parse_group():
    data = hotmovies.parse_group(fixture("movie.html"), MOVIE_URL)

    assert data["name"] == "Bi Curious 6"
    assert data["code"] == "2723901"
    assert data["url"].startswith(
        "https://www.hotmovies.com/2723901/bi-curious-6-porn-video.html")
    assert data["date"] == "2019-09-25"
    assert data["duration"] == 7380
    assert data["synopsis"].startswith("Bi empire is back with their sixth volume")
    assert data["front_image"] == (
        "https://imgs4cdn.adultempire.com/movie/2715420?w=500&h=700&fit=cover")
    assert data["studio"] == {
        "name": "Bi Empire",
        "url": "https://www.hotmovies.com/studios/94763/bi-empire",
    }
    assert data["performers"][0] == {
        "name": "Katy Rose",
        "url": PERFORMER_URL,
    }
    assert "Bi Curious 6" not in [tag["name"] for tag in data["tags"]]
    tag_names = [tag["name"] for tag in data["tags"]]
    assert "Bisexual" in tag_names
    assert "Group Sex" in tag_names
    assert "Threesomes" in tag_names


def test_parse_performer():
    data = hotmovies.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert data["name"] == "Katy Rose"
    assert data["url"] == PERFORMER_URL
    assert data["image"] == (
        "https://imgs4cdn.adultempire.com/performer/666880?w=1600&v=hero")
    assert data["gender"] == "Female"
    assert data["birthdate"] == "1994-04-21"
    assert data["hair_color"] == "Blonde"
    assert data["eye_color"] == "Grey"
    assert data["height"] == 163
    assert data["weight"] == 50
    assert data["measurements"] == "32B-24-32"
    assert data["aliases"] == ["Kelly Star", "Katie Rose"]
    assert "Czech Republic" in data["details"]


def test_parse_performer_list():
    performers = hotmovies.parse_performer_list(
        fixture("performer_search.html"))

    assert performers == [{
        "name": "Katy Rose",
        "url": PERFORMER_URL,
    }]


def test_age_gate_detection():
    assert hotmovies._looks_age_gated(
        '<button id="ageConfirmationButton">Yes, I am 18+</button>')
    assert hotmovies._looks_age_gated(
        '<div class="age-verify">Confirm You are Over 18.</div>')
    assert not hotmovies._looks_age_gated(fixture("clip.html"))


def test_url_normalisation_rejects_wrong_shapes():
    with pytest.raises(hotmovies.ScraperError):
        hotmovies.scene_url_from("https://www.example.com/adult-clips/1/x")
    with pytest.raises(hotmovies.ScraperError):
        hotmovies.group_url_from("https://www.hotmovies.com/adult-clips/1/x")
    with pytest.raises(hotmovies.ScraperError):
        hotmovies.performer_url_from(
            "https://www.hotmovies.com/porn-star/search?q=Katy")


def test_stash_result_normalises_scene_group_and_performer_fields():
    scene = hotmovies._stash_result({"title": "Clip", "duration": 2336})
    assert scene["duration"] == 2336
    group = hotmovies._stash_result({"name": "Movie", "duration": 7380})
    assert group["duration"] == "7380"
    performer = hotmovies._stash_result({"name": "Performer", "height": 163})
    assert performer["height"] == "163"
