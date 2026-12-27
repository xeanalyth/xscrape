import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "empflix_scraper.py"
SPEC = importlib.util.spec_from_file_location("empflix_scraper", SCRAPER)
ef = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ef)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.empflix.com/fr/bigcock-porn/"
    "sexy-petite-blonde-teen-piper-perri/video1840439"
    "?utm_medium=organic&utm_source=yasmartcamera")
RICH_SCENE_URL = (
    "https://www.empflix.com/amateur-porn/"
    "big-boobs-latina-stepdaughter-gets-pussy-stuffed-on-thanksgiving/"
    "video3728817")
PROFILE_URL = "https://www.empflix.com/profile/Amber_Rayne"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = ef.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Sexy Petite Blonde Teen Piper Perri"
    assert scene["url"] == SCENE_URL.split("?", 1)[0]
    assert scene["date"] == "2018-01-28"
    assert scene["duration"] == 480
    assert scene["image"].endswith("/201/18/40/1840439/thumbs/17.jpg")
    assert scene["details"] == "Sexy Petite Blonde Teen Piper Perri"
    assert "performers" not in scene
    names = [tag["name"] for tag in scene["tags"]]
    assert names == [
        "Big Cock", "Blonde", "Blowjobs & Oral Sex", "Hardcore Porn",
        "Petite", "Porn Stars", "Teens 18+"]


def test_parse_scene_rich_description():
    scene = ef.parse_scene(fixture("scene_rich.html"), RICH_SCENE_URL)

    assert scene["title"] == (
        "Big boobs Latina stepdaughter gets pussy stuffed on Thanksgiving")
    assert scene["date"] == "2026-01-26"
    assert scene["duration"] == 375
    assert scene["details"].startswith("Big boobs petite Latina stepdaughter")
    assert scene["details"].endswith("pound her hardcore!")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Big Boobs", "Latinas", "Petite"]


def test_parse_scene_description_falls_back_to_paragraph():
    html = (
        '<meta property="og:title" content="Example">'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>'
        '<p class="video-detail-description"><b>Description</b>: '
        'Fallback description text.</p>')
    scene = ef.parse_scene(html, SCENE_URL)
    assert scene["details"] == "Fallback description text."


def test_parse_scene_skips_placeholder_description():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example",'
        '"description":"No description provided"}</script>'
        '<p class="video-detail-description"><b>Description</b>: </p>')
    scene = ef.parse_scene(html, SCENE_URL)
    assert "details" not in scene


def test_parse_scene_uses_video_data_tags_without_badges():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>'
        '<div id="video-data">{"tags":"Big Cock,Blonde,Hardcore Porn"}</div>')
    scene = ef.parse_scene(html, SCENE_URL)
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Big Cock", "Blonde", "Hardcore Porn"]


def test_parse_scene_splits_slash_combined_category():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>'
        '<div class="video-detail-badges">'
        '<a class="badge badge-video" href="https://www.empflix.com/gay-porn">'
        'Gay / Bi-Male Sex</a>'
        '<a class="badge badge-video badge-video-info badge-unverified" '
        'href="https://www.empflix.com/profile/uploader">uploader</a>'
        '</div>'
        '<div id="video-data">{"tags":"Gay \\/ Bi-Male Sex,HD Porn"}</div>')
    scene = ef.parse_scene(html, SCENE_URL)
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Gay", "Bi-Male Sex", "HD Porn"]


def test_parse_scene_rewrites_player_canonical_to_main_site():
    html = (
        '<link rel="canonical" href="https://player.empflix.com/fr/'
        'category/example/video123"/>'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>')
    scene = ef.parse_scene(html, "https://player.empflix.com/video/123")
    assert scene["url"] == (
        "https://www.empflix.com/fr/category/example/video123")


def test_is_scene_url():
    for url in (
        SCENE_URL,
        "https://www.empflix.com/bigcock-porn/slug/video1840439",
        "https://empflix.com/video/1840439",
        "https://www.empflix.com/fr/video/1840439",
        "https://player.empflix.com/video/1840439",
        "https://www.empflix.com/videos/Amateur-Finger-Fuck-33051.html",
    ):
        assert ef.is_scene_url(url), url
    for url in (
        "https://www.empflix.com/",
        "https://www.empflix.com/search?what=piper",
        "https://www.empflix.com/profile/Amber_Rayne",
        "https://www.empflix.com/pornstars",
        "https://example.com/bigcock-porn/slug/video1840439",
    ):
        assert not ef.is_scene_url(url), url


def test_parse_scene_list():
    scenes = ef.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 3
    assert scenes[0]["title"] == "Piper Perri Interracial Porn"
    assert scenes[0]["url"].endswith(
        "/bigcock-porn/piper-perri-interracial-porn/video562296")
    assert scenes[0]["duration"] == 307
    assert scenes[1]["title"] == "Short Cutie Piper Perri"
    assert scenes[1]["image"].endswith(
        "/201/19/49/1949892/thumbs/3.jpg")
    assert scenes[2]["duration"] == 480


def test_parse_scene_list_prefers_lazy_image():
    html = (
        '<div data-vid="1" class="card">'
        '<a class="thumb video-thumb" href="/category/slug/video1">'
        '<img src="/assets/img/video_cover_placeholder.jpg" '
        'data-src="https://img.empflix.com/thumb/1.jpg"></a>'
        '<a href="/category/slug/video1" class="video-title">Title One</a>'
        '<div class="thumb-icon video-duration">04:05</div></div>')
    scenes = ef.parse_scene_list(html)
    assert scenes == [{
        "title": "Title One",
        "url": "https://www.empflix.com/category/slug/video1",
        "image": "https://img.empflix.com/thumb/1.jpg",
        "duration": 245,
    }]


def test_clean_title():
    assert ef.clean_title(
        "Sexy Petite Blonde Teen Piper Perri - EMPFlix Porn Videos.mp4"
    ) == "Sexy Petite Blonde Teen Piper Perri"


def test_pick_best():
    items = [{"title": "Example 2"}, {"title": "Example"}]
    assert ef.pick_best(items, "Example") is items[1]


def test_parse_performer():
    performer = ef.parse_performer(
        fixture("profile.html"), PROFILE_URL)
    assert performer["name"] == "Amber Rain"
    assert performer["url"] == PROFILE_URL
    assert performer["image"].endswith(
        "/pics/alpha/pornstars/a85f95eb8409a00f7f91c44f0348d6bd-"
        "1420460198.75.jpg")


def test_parse_performer_drops_placeholder_avatar():
    html = (
        '<div class="ph-title"><h1>Annabelle Lee</h1></div>'
        '<div class="ph-avatar">'
        '<img src="/assets/img/avatar_male.png"></div>')
    performer = ef.parse_performer(
        html, "https://www.empflix.com/profile/annabelle-lee")
    assert performer["name"] == "Annabelle Lee"
    assert "image" not in performer


def test_performer_urls():
    assert ef.is_performer_url(PROFILE_URL)
    assert ef.is_performer_url(
        "https://www.empflix.com/fr/profile/Amber_Rayne")
    assert not ef.is_performer_url(SCENE_URL)
    assert not ef.is_performer_url("https://example.com/profile/Amber_Rayne")


def test_search_performers_tries_slug_variants_and_matches_name(monkeypatch):
    requested = []

    def fake_http(url):
        requested.append(url)
        if url.endswith("/Amber_Rain"):
            return fixture("profile.html")
        raise ef.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(ef, "http_text", fake_http)
    results = ef.search_performers("Amber Rain")
    assert results == [{"name": "Amber Rain", "url": PROFILE_URL}]
    assert requested[-1].endswith("/Amber_Rain")


def test_scene_from_fragment_reads_urls_list(monkeypatch):
    seen = {}

    def fake_fetch(url):
        seen["url"] = url
        return {"title": "Example", "tags": [{"name": "Blonde"}]}

    monkeypatch.setattr(ef, "fetch_scene", fake_fetch)
    scene = ef.stash_action("sceneByFragment", {"urls": [SCENE_URL]})
    assert seen["url"] == SCENE_URL
    assert scene["title"] == "Example"


def test_scene_by_name_hydrates_search_results(monkeypatch):
    result = {"title": "Sexy Petite Blonde Teen Piper Perri", "url": SCENE_URL}
    monkeypatch.setattr(
        ef, "search_scenes", lambda title, limit=20: [dict(result)])
    monkeypatch.setattr(ef, "fetch_scene", lambda url: {
        "title": "Sexy Petite Blonde Teen Piper Perri",
        "url": url,
        "details": "Scene description",
        "tags": [{"name": "Blonde"}],
    })
    scenes = ef.stash_action(
        "sceneByName", {"name": "Sexy Petite Blonde Teen Piper Perri"})
    assert scenes[0]["details"] == "Scene description"
    assert scenes[0]["tags"] == [{"name": "Blonde"}]


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(ef, "_proxy_override", None)
    monkeypatch.setenv("EMPFLIX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert ef._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("EMPFLIX_PROXY")
    assert ef._proxy() == "http://standard-proxy:3128"


def test_stash_result_normalises_urls_tags_and_keeps_duration():
    result = ef._stash_result({
        "title": "Example",
        "url": "https://www.empflix.com/category/slug/video1",
        "duration": 480,
        "performers": [
            {"name": "One", "url": "https://www.empflix.com/profile/one"},
        ],
        "tags": [
            {"name": "Blowjobs & Oral Sex"},
            {"name": "hardcore_porn"},
            {"name": "Hardcore Porn"},
        ],
    })
    assert result["urls"] == [
        "https://www.empflix.com/category/slug/video1"]
    assert "url" not in result
    assert result["duration"] == 480
    assert result["performers"][0]["urls"] == [
        "https://www.empflix.com/profile/one"]
    names = [tag["name"] for tag in result["tags"]]
    assert names == ["Blowjobs & Oral Sex", "Hardcore Porn"]
