"""Parser and URL tests for the Noa Porn scraper."""

import importlib.util
import json
import urllib.parse
from pathlib import Path

import pytest

SCRAPER = Path(__file__).resolve().parents[1] / "noaporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("noaporn_scraper", SCRAPER)
noa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(noa)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://noaporn.com/video/ikobolo70ea/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet"
)
SHORT_SCENE_URL = "https://noaporn.com/video/ikobolo70ea"
PERFORMER_URL = "https://noaporn.com/pornstar/victoria-pure"


def fixture_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_scene_payload():
    scene = noa.parse_scene_payload(fixture_json("video.json"))

    assert scene["title"] == "Bisexual orgy with Victoria Pure and Nicole Sweet"
    assert scene["code"] == "ikobolo70ea"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2018-06-22"
    assert scene["duration"] == 370
    assert scene["image"].startswith("https://thumb-cdn77.others-cdn.com/")
    assert scene["studio"] == {"name": "XVideos"}
    assert scene["performers"] == [
        {"name": "Victoria", "url": "https://noaporn.com/pornstar/victoria"},
        {"name": "Victoria Pure",
         "url": "https://noaporn.com/pornstar/victoria-pure"},
        {"name": "nicole sweet",
         "url": "https://noaporn.com/pornstar/nicole-sweet"},
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names[0] == "Bisexual"
    assert "Anal" in tag_names
    assert "Threesome" in tag_names


def test_parse_scene_payload_requires_video_object():
    with pytest.raises(noa.ScraperError):
        noa.parse_scene_payload({"videos": []})


def test_parse_scene_list_strips_heavy_fields():
    scenes = noa.parse_scene_list(fixture_json("search.json"), limit=1)

    assert len(scenes) == 1
    scene = scenes[0]
    assert scene["code"] == "ph6070570eadfbe"
    assert scene["studio"] == {"name": "Pornhub"}
    assert scene["url"].startswith("https://noaporn.com/video/ph6070570eadfbe/")
    assert "tags" not in scene
    assert [item["name"] for item in scene["performers"]] == [
        "Bela Sampaio", "Maximo Garcia"]


def test_parse_scene_list_handles_thumb_fallback_and_empty_payload():
    scenes = noa.parse_scene_list(fixture_json("search.json"))
    assert scenes[1]["image"].endswith("/web.jpg")
    assert noa.parse_scene_list([]) == []
    assert noa.parse_scene_list({}) == []


def test_scene_url_helpers():
    assert noa.is_scene_url(SCENE_URL)
    assert noa.is_scene_url(SHORT_SCENE_URL)
    assert not noa.is_scene_url("https://noaporn.com/pornstar/victoria-pure")
    assert not noa.is_scene_url("https://example.com/video/ikobolo70ea")
    assert noa.scene_url_from(SCENE_URL) == SHORT_SCENE_URL
    assert noa.scene_id_from_url(SCENE_URL) == "ikobolo70ea"
    with pytest.raises(noa.ScraperError):
        noa.scene_url_from("https://noaporn.com/unknown/ikobolo70ea")
    with pytest.raises(noa.ScraperError):
        noa.scene_url_from("")


def test_performer_url_helpers():
    assert noa.is_performer_url(PERFORMER_URL)
    assert not noa.is_performer_url(SCENE_URL)
    assert noa.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    with pytest.raises(noa.ScraperError):
        noa.performer_url_from("https://noaporn.com/models/victoria-pure")
    with pytest.raises(noa.ScraperError):
        noa.performer_url_from("")


def test_parse_performer():
    payload = fixture_json("performer.json")
    performer = noa.performer_fragment(payload["pornstar"])
    assert performer == {"name": "Victoria Pure", "url": PERFORMER_URL}


def test_parse_performer_requires_name():
    with pytest.raises(noa.ScraperError):
        noa.performer_fragment({"slug": "victoria-pure"})


def test_suggestion_performer_filters_and_deduplicates(monkeypatch):
    monkeypatch.setattr(
        noa, "http_json", lambda url: fixture_json("suggest.json"))

    performers = noa.search_performers("Victoria Pure")

    assert performers == [
        {"name": "Victoria Pure", "url": PERFORMER_URL},
        {"name": "Victoria", "url": "https://noaporn.com/pornstar/victoria"},
    ]


def test_clean_title_removes_extensions_noise_and_quality():
    assert noa.clean_title(
        "1080p.Bisexual_Orgy [720p] - NoaPorn.com.mp4") == (
            "Bisexual Orgy")


def test_parse_duration_formats():
    assert noa._parse_duration(370) == 370
    assert noa._parse_duration("370") == 370
    assert noa._parse_duration("6:10") == 370
    assert noa._parse_duration("1:01:01") == 3661
    assert noa._parse_duration("") is None


def test_slugify_title():
    assert noa.slugify_title("BiPhoria - Anything Goes!") == (
        "biphoria-anything-goes")
    assert noa.slugify_title("") == "video"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(noa, "_proxy_override", None)
    monkeypatch.setenv("NOAPORN_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert noa._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("NOAPORN_PROXY")
    assert noa._proxy() == "http://standard-proxy:3128"


def test_search_retries_shorter_punctuation_free_prefix(monkeypatch):
    calls = []

    def fake_json(url):
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(url).query)["q"][0]
        calls.append(query)
        if query == "BiPhoria Anything Goes":
            return fixture_json("search.json")
        return {"videos": []}

    monkeypatch.setattr(noa, "http_json", fake_json)
    results = noa.search_scenes(
        "BiPhoria - Anything Goes At Couple's First Bisexual Orgy Party")

    assert len(results) == 2
    assert calls == [
        "BiPhoria - Anything Goes At Couple's First Bisexual Orgy Party",
        "BiPhoria Anything Goes At Couple s",
        "BiPhoria Anything Goes",
    ]
