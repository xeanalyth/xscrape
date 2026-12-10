import importlib.util
import json
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "fakings_scraper.py"
SPEC = importlib.util.spec_from_file_location("fakings_scraper", SCRAPER)
fakings = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fakings)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
SCENE_DETAIL = json.loads(
    (FIXTURES / "scene_detail.json").read_text(encoding="utf-8"))
PERFORMER_DETAIL = json.loads(
    (FIXTURES / "performer_detail.json").read_text(encoding="utf-8"))
SEARCH_VIDEOS = json.loads(
    (FIXTURES / "search_videos.json").read_text(encoding="utf-8"))
SEARCH_PERFORMERS = json.loads(
    (FIXTURES / "search_performers.json").read_text(encoding="utf-8"))

SCENE_URL = (
    "https://fakings.com/en/video/"
    "bukkake-at-school-even-the-audience-joins-in-and-theres-not-a-single-"
    "drop-of-cum-left")
PERFORMER_URL = "https://fakings.com/en/actrices-porno/ainara"


def test_parse_scene_from_rsc_fixture():
    scene = fakings.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Bukkake at school! Even the audience joins in and there's not a "
        "single drop of cum left.")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2013-10-08"
    assert scene["image"] == (
        "https://almacen-faknetworks.b-cdn.net/videos/"
        "portada_[5305]portada202bukkakep.jpg")
    assert scene["studio"] == {
        "name": "FAKings",
        "url": "https://fakings.com/en",
    }
    assert "first bukkakke" in scene["details"]

    performers = {item["name"]: item["url"] for item in scene["performers"]}
    assert performers["Ainara"] == (
        "https://fakings.com/en/actrices-porno/ainara")
    assert performers["Jordi ENP"] == (
        "https://fakings.com/en/actores-porno/jordi-el-nino-polla")

    tag_names = {tag["name"] for tag in scene["tags"]}
    assert {"Facial Cums", "Bukkake", "18 Years Old"} <= tag_names
    assert "La Escuela De Fakings" in tag_names


def test_parse_scene_resolves_rsc_description_reference():
    markup = re.sub(
        r'<script[^>]+type="application/ld\+json"[^>]*>.*?</script>',
        "", SCENE_HTML, flags=re.S)
    resolved = "Resolved RSC description."
    row = f"37:T{len(resolved):x},{resolved}"
    markup = markup.replace(
        "</body>",
        f"<script>self.__next_f.push([1,{json.dumps(row)}])</script></body>")

    scene = fakings.parse_scene(markup, SCENE_URL)

    assert scene["details"] == resolved


def test_parse_scene_json_ld_fallback():
    markup = """<!DOCTYPE html><html><head>
    <meta property="og:title" content="Fallback">
    <script type="application/ld+json">{
      "@context": "https://schema.org",
      "@type": "VideoObject",
      "name": "Fallback scene title",
      "description": "<p>Hello <strong>world</strong>.</p>",
      "thumbnailUrl": "https://example.test/poster.jpg?optimizer=image",
      "uploadDate": "2020-02-03T10:00:00.000Z"
    }</script></head><body></body></html>"""
    scene = fakings.parse_scene(markup, fakings._slug_url("fallback-scene"))

    assert scene["title"] == "Fallback scene title"
    assert scene["details"] == "Hello world."
    assert scene["date"] == "2020-02-03"
    assert scene["image"] == "https://example.test/poster.jpg"
    assert scene["url"] == "https://fakings.com/en/video/fallback-scene"


def test_scene_from_detail_fixture():
    scene = fakings.scene_from_detail(SCENE_DETAIL, SCENE_URL)

    assert scene["title"] == (
        "Bukkake at school! Even the audience joins in and there's not a "
        "single drop of cum left.")
    assert scene["date"] == "2013-10-08"
    assert scene["image"].endswith("/videos/portada_[5305]portada202bukkakep.jpg")
    assert len(scene["performers"]) == 7
    assert scene["tags"][0] == {"name": "Facial Cums"}


def test_parse_performer_from_rsc_fixture():
    performer = fakings.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Ainara"
    assert performer["url"] == PERFORMER_URL
    assert performer["gender"] == "Female"
    assert performer["image"] == (
        "https://almacen-faknetworks.b-cdn.net/actrices/img_ainara.jpg")
    assert "runaway kid" in performer["details"]


def test_performer_from_detail_fixture():
    performer = fakings.performer_from_detail(PERFORMER_DETAIL, PERFORMER_URL)

    assert performer["name"] == "Ainara"
    assert performer["gender"] == "Female"
    assert performer["image"].endswith("/actrices/img_ainara.jpg")
    assert "young teen" in performer["details"]


def test_scene_from_search_result():
    scene = fakings.scene_from_search(SEARCH_VIDEOS["videos"][0])

    assert scene["title"].startswith("Bukkake at school!")
    assert scene["url"] == SCENE_URL
    assert scene["duration"] == 3779
    assert scene["date"] == "2013-10-08"
    assert scene["image"].endswith("/videos/portada_[5305]portada202bukkakep.jpg")


def test_performer_from_search_result_uses_gender_path():
    results = [
        fakings.performer_from_search(item)
        for item in SEARCH_PERFORMERS["performers"]
    ]
    by_name = {item["name"]: item for item in results}

    assert by_name["Ainara"]["url"] == PERFORMER_URL
    assert by_name["Alvaro"]["url"] == (
        "https://fakings.com/en/actores-porno/alvaro")
    assert by_name["Ainara"]["image"].endswith("/actrices/img_ainara.jpg")


def test_scene_performer_names_are_sanitised_and_deduplicated():
    detail = {
        "title": "Name test",
        "slug": "name-test",
        "date": "2020-01-01",
        "performers": [
            {"name": "HarleyBrown", "slug": "harley-brown", "gender": "girl"},
            {"name": "Harley_Brown", "slug": "harley-brown-2"},
            {"name": "Harley", "slug": "harley"},
            {"name": "Brown", "slug": "brown"},
            {"name": "Jordi-ENP", "slug": "jordi-enp", "gender": "boy"},
        ],
    }

    scene = fakings.scene_from_detail(detail, "https://fakings.com/video/name-test")

    assert [item["name"] for item in scene["performers"]] == [
        "Harley Brown", "Jordi ENP"]


def test_performer_name_is_normalised():
    performer = fakings.performer_from_detail({
        "name": "HarleyBrown",
        "slug": "harley-brown",
        "gender": "girl",
    })

    assert performer["name"] == "Harley Brown"


def test_performer_search_drops_single_word_duplicates(monkeypatch):
    monkeypatch.setattr(fakings, "_search", lambda *args, **kwargs: {
        "performers": [
            {"name": "Harley Brown", "slug": "harley-brown", "gender": "girl"},
            {"name": "Harley", "slug": "harley", "gender": "girl"},
            {"name": "Brown", "slug": "brown", "gender": "girl"},
            {"name": "Ainara", "slug": "ainara", "gender": "girl"},
        ]
    })

    results = fakings.search_performers("HarleyBrown")

    assert [item["name"] for item in results] == ["Harley Brown", "Ainara"]


def test_duration_lookup_matches_id(monkeypatch):
    monkeypatch.setattr(fakings, "_search", lambda *args, **kwargs: {
        "videos": [
            {"id": 1, "slug": "other", "duration": "01:00"},
            {"id": 5305, "slug": "something-else", "duration": "62:59"},
        ]
    })

    assert fakings._duration_for("target-slug", 5305, "en") == 3779


def test_clean_title_strips_fakings_and_resolution_noise():
    cleaned = fakings.clean_title(
        "FAKings.com - 20.2.bukkake.at.school.1080p.mp4")

    assert cleaned == "20 2 bukkake at school"


def test_fetch_scene_uses_api_detail_and_duration(monkeypatch):
    monkeypatch.setattr(
        fakings, "fetch_video_detail", lambda slug, lang: SCENE_DETAIL)
    monkeypatch.setattr(fakings, "_duration_for", lambda *a: 3779)

    scene = fakings.fetch_scene(SCENE_URL)

    assert scene["title"].startswith("Bukkake at school!")
    assert scene["duration"] == 3779


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        fakings, "fetch_scene", lambda url: {"title": "Scene", "url": url})

    result = fakings.stash_action("sceneByURL", {"url": SCENE_URL})

    assert result == {"title": "Scene", "url": SCENE_URL}
    assert fakings._stash_result(result) == {
        "title": "Scene", "urls": [SCENE_URL]}


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        fakings, "search_videos",
        lambda query, limit=20: [{"title": "One", "url": SCENE_URL}])

    result = fakings.stash_action("sceneByName", {"name": "bukkake"})

    assert result[0]["title"] == "One"


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        fakings, "fetch_performer",
        lambda url: {"name": "Ainara", "url": url})

    result = fakings.stash_action("performerByURL", {"url": PERFORMER_URL})

    assert fakings._stash_result(result)["urls"] == [PERFORMER_URL]


@pytest.mark.parametrize("path,expected", [
    ("https://fakings.com/video/abc", "abc"),
    ("https://fakings.com/en/video/abc/", "abc"),
    ("https://fakings.com/es/video/abc?x=1", "abc"),
])
def test_scene_url_regex(path, expected):
    match = fakings.SCENE_PATH_RE.search(path)
    assert match and match.group("slug") == expected
