import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "tnaflix_scraper.py"
SPEC = importlib.util.spec_from_file_location("tnaflix_scraper", SCRAPER)
tf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.tnaflix.com/anal-porn/"
    "Petite-anal-babe-rimmed-then-ass-banged/video7555021"
)
PROFILE_URL = "https://www.tnaflix.com/profile/lacey-starr"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = tf.parse_scene(fixture("scene.html"), SCENE_URL)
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


def test_parse_scene_performers_and_description_fallback():
    url = "https://www.tnaflix.com/amateur-porn/Example-Scene/video2144115"
    scene = tf.parse_scene(fixture("scene_performers.html"), url)
    # The JSON-LD in this fixture has no description; the page paragraph is
    # used instead, without the "Description:" label.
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


def test_parse_scene_prefers_og_image_over_legacy_thumbnail():
    html = (
        '<meta content="https://img.example/og/12.jpg" property="og:image">'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example",'
        '"thumbnailUrl":"https://img.example/legacy/12.jpg"}</script>'
        '<video poster="https://img.example/legacy/12.jpg"></video>')
    scene = tf.parse_scene(html, SCENE_URL)
    assert scene["image"] == "https://img.example/og/12.jpg"


def test_parse_scene_skips_placeholder_description():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"'
        ',"description":"No description provided"}</script>'
        '<p class="video-detail-description"><b>Description</b>: </p>')
    scene = tf.parse_scene(html, SCENE_URL)
    assert "details" not in scene


def test_parse_scene_uses_video_data_tags_without_badges():
    html = (
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>'
        '<div id="video-data">{"tags":"Amateur Porn, Babe, Hardcore"}</div>')
    scene = tf.parse_scene(html, SCENE_URL)
    names = [t["name"] for t in scene["tags"]]
    assert names == ["Amateur Porn", "Babe", "Hardcore"]


def test_scene_from_fragment_reads_urls_list(monkeypatch):
    seen = {}

    def fake_fetch(url):
        seen["url"] = url
        return {"title": "Example", "tags": [{"name": "Amateur Porn"}]}

    monkeypatch.setattr(tf, "fetch_scene", fake_fetch)
    scene = tf.stash_action("sceneByFragment", {"urls": [SCENE_URL]})
    assert seen["url"] == SCENE_URL
    assert scene["title"] == "Example"


def test_scene_by_name_hydrates_search_results(monkeypatch):
    result = {"title": "Luxury hardcore group loving", "url": SCENE_URL}
    monkeypatch.setattr(
        tf, "search_scenes", lambda title, limit=20: [dict(result)])
    monkeypatch.setattr(tf, "fetch_scene", lambda url: {
        "title": "Luxury hardcore group loving",
        "url": url,
        "details": "Scene description",
        "tags": [{"name": "Amateur Porn"}],
    })
    scenes = tf.stash_action(
        "sceneByName", {"name": "Luxury hardcore group loving"})
    assert scenes[0]["details"] == "Scene description"
    assert scenes[0]["tags"] == [{"name": "Amateur Porn"}]



def test_parse_scene_list():
    scenes = tf.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "TF - ES - FOR MORE LINK IN DM"
    assert scenes[0]["url"].endswith("/video7986397")
    assert scenes[0]["duration"] == 1639
    assert scenes[1]["title"] == "As Panteras Sobrinhas - Morena Brazil"


def test_parse_performer():
    performer = tf.parse_performer(fixture("profile.html"), PROFILE_URL)
    assert performer["name"] == "Lacey Starr"
    assert performer["url"] == PROFILE_URL
    assert performer["image"].endswith("/pornstars/3214985.jpg")


def test_parse_performer_drops_placeholder_avatar():
    html = (
        '<div class="ph-title"><h1>Annabelle Lee</h1></div>'
        '<img class="ph-avatar" src="/assets/img/avatar_male.png">')
    performer = tf.parse_performer(
        html, "https://www.tnaflix.com/profile/annabelle-lee-1639")
    assert performer["name"] == "Annabelle Lee"
    assert "image" not in performer


def test_clean_title():
    assert tf.clean_title(
        "Petite anal babe - Tnaflix.com - XXX Videos [1080p].mp4"
    ) == "Petite anal babe"


def test_pick_best():
    items = [{"title": "Petite anal babe 2"},
             {"title": "Petite anal babe"}]
    assert tf.pick_best(items, "Petite anal babe") is items[1]


def test_parse_scene_splits_slash_combined_category():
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
    scene = tf.parse_scene(html, SCENE_URL)
    names = [t["name"] for t in scene["tags"]]
    assert names == ["Gay", "Bi-Male Sex", "HD Porn"]
    stashed = tf._stash_result(scene)
    assert [t["name"] for t in stashed["tags"]] == [
        "Gay", "Bi Male Sex", "HD Porn"]
