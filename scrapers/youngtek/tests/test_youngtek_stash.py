import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "youngtek_scraper.py"
SPEC = importlib.util.spec_from_file_location("youngtek_scraper", SCRAPER)
yt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(yt)

EMP_FIXTURES = Path(__file__).parent / "fixtures" / "empflix"
TNA_FIXTURES = Path(__file__).parent / "fixtures" / "tnaflix"
EMP_SCENE_URL = (
    "https://www.empflix.com/fr/bigcock-porn/"
    "sexy-petite-blonde-teen-piper-perri/video1840439"
    "?utm_medium=organic&utm_source=yasmartcamera")
EMP_RICH_SCENE_URL = (
    "https://www.empflix.com/amateur-porn/"
    "big-boobs-latina-stepdaughter-gets-pussy-stuffed-on-thanksgiving/"
    "video3728817")
EMP_PROFILE_URL = "https://www.empflix.com/profile/Amber_Rayne"
TNA_SCENE_URL = (
    "https://www.tnaflix.com/anal-porn/"
    "Petite-anal-babe-rimmed-then-ass-banged/video7555021")
TNA_PROFILE_URL = "https://www.tnaflix.com/profile/lacey-starr"


def emp_fixture(name):
    return (EMP_FIXTURES / name).read_text(encoding="utf-8")


def tna_fixture(name):
    return (TNA_FIXTURES / name).read_text(encoding="utf-8")


def test_emp_parse_scene():
    scene = yt.parse_scene(emp_fixture("scene.html"), EMP_SCENE_URL)

    assert scene["title"] == "Sexy Petite Blonde Teen Piper Perri"
    assert scene["url"] == EMP_SCENE_URL.split("?", 1)[0]
    assert scene["date"] == "2018-01-28"
    assert scene["duration"] == 480
    assert scene["image"].endswith("/201/18/40/1840439/thumbs/17.jpg")
    assert scene["details"] == "Sexy Petite Blonde Teen Piper Perri"
    assert "performers" not in scene
    names = [tag["name"] for tag in scene["tags"]]
    assert names == [
        "Big Cock", "Blonde", "Blowjobs & Oral Sex", "Hardcore Porn",
        "Petite", "Porn Stars", "Teens 18+"]


def test_emp_parse_scene_rich_description():
    scene = yt.parse_scene(emp_fixture("scene_rich.html"), EMP_RICH_SCENE_URL)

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
    scene = yt.parse_scene(html, EMP_SCENE_URL)
    assert scene["details"] == "Fallback description text."


def test_parse_scene_skips_placeholder_description():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example",'
        '"description":"No description provided"}</script>'
        '<p class="video-detail-description"><b>Description</b>: </p>')
    scene = yt.parse_scene(html, EMP_SCENE_URL)
    assert "details" not in scene


def test_parse_scene_uses_video_data_tags_without_badges():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>'
        '<div id="video-data">{"tags":"Big Cock,Blonde,Hardcore Porn"}</div>')
    scene = yt.parse_scene(html, EMP_SCENE_URL)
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
    scene = yt.parse_scene(html, EMP_SCENE_URL)
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Gay", "Bi-Male Sex", "HD Porn"]
    stashed = yt._stash_result(scene)
    assert [t["name"] for t in stashed["tags"]] == [
        "Gay", "Bi Male Sex", "HD Porn"]


def test_parse_scene_rewrites_player_canonical_to_main_site():
    html = (
        '<link rel="canonical" href="https://player.empflix.com/fr/'
        'category/example/video123"/>'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>')
    scene = yt.parse_scene(html, "https://player.empflix.com/video/123")
    assert scene["url"] == (
        "https://www.empflix.com/fr/category/example/video123")


def test_is_scene_url():
    for url in (
        EMP_SCENE_URL,
        "https://www.empflix.com/bigcock-porn/slug/video1840439",
        "https://empflix.com/video/1840439",
        "https://www.empflix.com/fr/video/1840439",
        "https://player.empflix.com/video/1840439",
        "https://www.empflix.com/videos/Amateur-Finger-Fuck-33051.html",
        TNA_SCENE_URL,
        "https://www.tnaflix.com/teen-porn/Educational-xxx-video/video6538",
        "https://player.tnaflix.com/video/6538",
    ):
        assert yt.is_scene_url(url), url
    for url in (
        "https://www.empflix.com/",
        "https://www.empflix.com/search?what=piper",
        "https://www.empflix.com/profile/Amber_Rayne",
        "https://www.empflix.com/pornstars",
        "https://www.tnaflix.com/",
        "https://www.tnaflix.com/search?what=latina",
        "https://www.tnaflix.com/profile/lacey-starr",
        "https://example.com/bigcock-porn/slug/video1840439",
    ):
        assert not yt.is_scene_url(url), url


def test_emp_parse_scene_list():
    scenes = yt.parse_scene_list(emp_fixture("search.html"))
    assert len(scenes) == 3
    assert scenes[0]["title"] == "Piper Perri Interracial Porn"
    assert scenes[0]["url"].endswith(
        "/bigcock-porn/piper-perri-interracial-porn/video562296")
    assert scenes[0]["duration"] == 307
    assert scenes[1]["title"] == "Short Cutie Piper Perri"
    assert scenes[1]["image"].endswith(
        "/201/19/49/1949892/thumbs/3.jpg")
    assert scenes[2]["duration"] == 480


def test_tna_parse_scene():
    scene = yt.parse_scene(tna_fixture("scene.html"), TNA_SCENE_URL)
    assert scene["title"] == "Petite anal babe rimmed then ass banged"
    assert scene["date"] == "2022-07-21"
    assert scene["duration"] == 376
    assert scene["image"].endswith("/7555021/thumbs/12.jpg")
    assert scene["details"] == (
        "Blonde petite anal babe rimmed then ass banged in romantic anal "
        "sex session")
    assert "performers" not in scene
    names = [t["name"] for t in scene["tags"]]
    assert names[:5] == [
        "Anal & Ass Fucking", "Babes Fucking", "Cumshots", "HD Porn",
        "Petite Girls Fucking"]
    assert "rimjob" in names
    assert "21Erotica" not in names


def test_tna_parse_scene_performers_and_description_fallback():
    url = "https://www.tnaflix.com/amateur-porn/Example-Scene/video2144115"
    scene = yt.parse_scene(tna_fixture("scene_performers.html"), url)
    assert scene["details"] == (
        "Depraved lesbian babes, hairy Annabelle Lee and shaved teenie "
        "Jessie, play using fingers before orgasmic cunnilingus and rimjob")
    assert scene["performers"] == [
        {"name": "Anna Pierceson",
         "url": "https://www.tnaflix.com/profile/anna-pierceson"},
        {"name": "Annabelle Lee",
         "url": "https://www.tnaflix.com/profile/annabelle-lee-1639"},
    ]
    assert scene["image"].endswith("/5_2144115l.jpg")


def test_tna_parse_scene_prefers_og_image_over_legacy_thumbnail():
    html = (
        '<meta content="https://img.example/og/12.jpg" property="og:image">'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example",'
        '"thumbnailUrl":"https://img.example/legacy/12.jpg"}</script>'
        '<video poster="https://img.example/legacy/12.jpg"></video>')
    scene = yt.parse_scene(html, TNA_SCENE_URL)
    assert scene["image"] == "https://img.example/og/12.jpg"


def test_tna_parse_scene_list():
    scenes = yt.parse_scene_list(tna_fixture("search.html"))
    assert scenes[0]["title"] == "TF - ES - FOR MORE LINK IN DM"
    assert scenes[0]["url"].endswith("/video7986397")
    assert scenes[0]["duration"] == 1639
    assert scenes[1]["title"] == "As Panteras Sobrinhas - Morena Brazil"


def test_parse_scene_list_prefers_lazy_image():
    html = (
        '<div data-vid="1" class="card">'
        '<a class="thumb video-thumb" href="/category/slug/video1">'
        '<img src="/assets/img/video_cover_placeholder.jpg" '
        'data-src="https://img.empflix.com/thumb/1.jpg"></a>'
        '<a href="/category/slug/video1" class="video-title">Title One</a>'
        '<div class="thumb-icon video-duration">04:05</div></div>')
    scenes = yt.parse_scene_list(html)
    assert scenes == [{
        "title": "Title One",
        "url": "https://www.empflix.com/category/slug/video1",
        "image": "https://img.empflix.com/thumb/1.jpg",
        "duration": 245,
    }]


def test_clean_title():
    assert yt.clean_title(
        "Sexy Petite Blonde Teen Piper Perri - EMPFlix Porn Videos.mp4"
    ) == "Sexy Petite Blonde Teen Piper Perri"
    assert yt.clean_title(
        "Petite anal babe - Tnaflix.com - XXX Videos [1080p].mp4"
    ) == "Petite anal babe"


def test_pick_best():
    items = [{"title": "Example 2"}, {"title": "Example"}]
    assert yt.pick_best(items, "Example") is items[1]


def test_emp_parse_performer():
    performer = yt.parse_performer(
        emp_fixture("profile.html"), EMP_PROFILE_URL)
    assert performer["name"] == "Amber Rain"
    assert performer["url"] == EMP_PROFILE_URL
    assert performer["image"].endswith(
        "/pics/alpha/pornstars/a85f95eb8409a00f7f91c44f0348d6bd-"
        "1420460198.75.jpg")


def test_tna_parse_performer():
    performer = yt.parse_performer(
        tna_fixture("profile.html"), TNA_PROFILE_URL)
    assert performer["name"] == "Lacey Starr"
    assert performer["url"] == TNA_PROFILE_URL
    assert performer["image"].endswith("/pornstars/3214985.jpg")


def test_parse_performer_drops_placeholder_avatar():
    html = (
        '<div class="ph-title"><h1>Annabelle Lee</h1></div>'
        '<div class="ph-avatar">'
        '<img src="/assets/img/avatar_male.png"></div>')
    performer = yt.parse_performer(
        html, "https://www.empflix.com/profile/annabelle-lee")
    assert performer["name"] == "Annabelle Lee"
    assert "image" not in performer


def test_performer_urls():
    assert yt.is_performer_url(EMP_PROFILE_URL)
    assert yt.is_performer_url(
        "https://www.empflix.com/fr/profile/Amber_Rayne")
    assert yt.is_performer_url(TNA_PROFILE_URL)
    assert not yt.is_performer_url(EMP_SCENE_URL)
    assert not yt.is_performer_url("https://example.com/profile/Amber_Rayne")


def test_emp_search_performers_tries_slug_variants_and_matches_name(monkeypatch):
    requested = []

    def fake_http(url):
        requested.append(url)
        if url.endswith("/Amber_Rain"):
            return emp_fixture("profile.html")
        raise yt.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(yt, "http_text", fake_http)
    results = yt.search_performers("Amber Rain")
    assert results == [{"name": "Amber Rain", "url": EMP_PROFILE_URL}]
    assert requested[-1].endswith("/Amber_Rain")


def test_scene_from_fragment_reads_urls_list(monkeypatch):
    seen = {}

    def fake_fetch(url):
        seen["url"] = url
        return {"title": "Example", "tags": [{"name": "Blonde"}]}

    monkeypatch.setattr(yt, "fetch_scene", fake_fetch)
    scene = yt.stash_action("sceneByFragment", {"urls": [EMP_SCENE_URL]})
    assert seen["url"] == EMP_SCENE_URL
    assert scene["title"] == "Example"


def test_tna_scene_from_fragment_reads_urls_list(monkeypatch):
    seen = {}

    def fake_fetch(url):
        seen["url"] = url
        return {"title": "Example", "tags": [{"name": "Amateur Porn"}]}

    monkeypatch.setattr(yt, "fetch_scene", fake_fetch)
    scene = yt.stash_action("sceneByFragment", {"urls": [TNA_SCENE_URL]})
    assert seen["url"] == TNA_SCENE_URL
    assert scene["title"] == "Example"


def test_scene_by_name_hydrates_search_results(monkeypatch):
    result = {"title": "Sexy Petite Blonde Teen Piper Perri",
              "url": EMP_SCENE_URL}
    monkeypatch.setattr(
        yt, "search_scenes", lambda title, limit=20: [dict(result)])
    monkeypatch.setattr(yt, "fetch_scene", lambda url: {
        "title": "Sexy Petite Blonde Teen Piper Perri",
        "url": url,
        "details": "Scene description",
        "tags": [{"name": "Blonde"}],
    })
    scenes = yt.stash_action(
        "sceneByName", {"name": "Sexy Petite Blonde Teen Piper Perri"})
    assert scenes[0]["details"] == "Scene description"
    assert scenes[0]["tags"] == [{"name": "Blonde"}]


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(yt, "_proxy_override", None)
    monkeypatch.setenv("EMPFLIX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert yt._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("EMPFLIX_PROXY")
    assert yt._proxy() == "http://standard-proxy:3128"


def test_tna_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(yt, "_proxy_override", None)
    for name in ("YOUNGTEK_PROXY", "EMPFLIX_PROXY", "TNAFLIX_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TNAFLIX_PROXY", "http://tna-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert yt._proxy(TNA_SCENE_URL) == "http://tna-proxy:8080"
    monkeypatch.delenv("TNAFLIX_PROXY")
    assert yt._proxy(TNA_SCENE_URL) == "http://standard-proxy:3128"


def test_stash_result_normalises_urls_tags_and_keeps_duration():
    result = yt._stash_result({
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


def test_tna_parse_scene_splits_slash_combined_category():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Bisex dudes ass railed"}</script>'
        '<div class="video-detail-badges">'
        '<a class="badge badge-video" href="https://www.tnaflix.com/gay-porn">'
        'Gay / Bi-Male Sex</a>'
        '<a class="badge badge-video" href="https://www.tnaflix.com/hd-videos">'
        'HD Porn</a></div>'
        '<div id="video-data">'
        '{"tags":"Gay \\/ Bi-Male Sex,HD Porn"}</div>')
    scene = yt.parse_scene(html, TNA_SCENE_URL)
    names = [t["name"] for t in scene["tags"]]
    assert names == ["Gay", "Bi-Male Sex", "HD Porn"]
    stashed = yt._stash_result(scene)
    assert [t["name"] for t in stashed["tags"]] == [
        "Gay", "Bi Male Sex", "HD Porn"]
