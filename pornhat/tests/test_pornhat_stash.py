import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornhat_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornhat_scraper", SCRAPER)
pornhat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pornhat)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "stash_scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "stash_embed.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "stash_search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "stash_model.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://www.pornhat.com/video/817231/"
    "emily-norman-oils-her-big-ass-until-it-shines-"
    "for-the-whole-bangbros-crew/"
)
EMBED_URL = "https://www.pornhat.com/embed/817231"
MODEL_URL = "https://www.pornhat.com/models/emily-norman/"
THUMB = (
    "https://static.pornhat.com/contents/videos_screenshots/"
    "817000/817231/640x360/1.jpg"
)


def test_parse_scene():
    scene = pornhat.parse_scene(SCENE_HTML, VIDEO_URL)

    assert scene["title"] == (
        "Emily Norman oils her big ass until it shines "
        "for the whole BangBros crew")
    assert scene["url"] == VIDEO_URL
    assert scene["date"] == "2026-12-02"
    assert scene["image"] == THUMB
    assert scene["duration"] == 899
    assert scene["studio"] == {
        "name": "Bang Bros",
        "url": "https://www.pornhat.com/sites/bangbros/",
    }
    assert scene["performers"] == [
        {"name": "Derek Savage"},
        {"name": "Emily Norman"},
    ]
    assert [tag["name"] for tag in scene["tags"]][:4] == [
        "hd", "blowjob", "big tits", "big ass"]
    assert "details" not in scene


def test_parse_scene_keeps_real_description():
    markup = SCENE_HTML.replace(
        '"description": "Emily Norman oils her big ass until it shines '
        'for the whole BangBros crew"',
        '"description": "A real scene synopsis."',
    )
    scene = pornhat.parse_scene(markup, VIDEO_URL)
    assert scene["details"] == "A real scene synopsis."


def test_parse_scene_list():
    scenes = pornhat.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "Emily Norman Horny MILF Gets Fucked Hard"
    assert scenes[0]["url"] == (
        "https://www.pornhat.com/video/pure-emily-s-curvy-video/")
    assert scenes[0]["image"] == (
        "https://static.pornhat.com/contents/videos_screenshots/"
        "429000/429186/640x360/1.jpg")
    assert scenes[0]["duration"] == 900
    assert scenes[1]["title"] == "Emily Norman Oiled Massage Turns Into Hard Sex"
    assert scenes[1]["duration"] == 1712


@pytest.mark.parametrize("value,expected", [
    ("PT00H14M59S", 899),
    ("899", 899),
    ("15:00", 900),
    ("", None),
])
def test_parse_duration(value, expected):
    assert pornhat._parse_duration(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("Emily Norman - PornHat", "Emily Norman"),
    ("Emily Norman [PORNHAT.COM]", "Emily Norman"),
    ("HD \u25b6\ufe0f video Emily Norman - PornHat", "Emily Norman"),
    ("Emily.Norman.mp4", "Emily Norman"),
])
def test_clean_title(value, expected):
    assert pornhat.clean_title(value) == expected


def test_meta_allows_apostrophes():
    markup = '<meta name="description" content="Emily\'s scene description">'
    assert pornhat._meta(markup, "description") == (
        "Emily's scene description")


def test_pick_best_scene():
    scenes = pornhat.parse_scene_list(SEARCH_HTML)

    assert pornhat.pick_best_scene(
        scenes, "emily norman horny milf gets fucked hard") is scenes[0]
    assert pornhat.pick_best_scene(
        scenes, "emily norman horny milf gets fucked hard extended") is scenes[0]
    assert pornhat.pick_best_scene([], "anything") is None


def test_parse_performer():
    performer = pornhat.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer["name"] == "Emily Norman"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://www.pornhat.com/contents/models/23076/"
        "s1_emily-norman1.png")


def test_parse_performer_list():
    entries = pornhat.parse_performer_list(SEARCH_HTML)

    assert entries == [
        {"name": "Emily Norman",
         "url": "https://www.pornhat.com/models/emily-norman/"},
    ]


def test_search_performers_falls_back_to_direct_slug(monkeypatch):
    model_html = """
        <html><head>
        <link rel="canonical" href="https://www.pornhat.com/models/nina-hartley/" />
        </head><body><h1>Nina Hartley porn videos</h1></body></html>
    """

    def fake_http(url, *args, **kwargs):
        return "<html></html>" if "/search/" in url else model_html

    monkeypatch.setattr(pornhat, "http_text", fake_http)

    assert pornhat.search_performers("Nina Hartley") == [{
        "name": "Nina Hartley",
        "url": "https://www.pornhat.com/models/nina-hartley/",
    }]


def test_video_url_helpers():
    assert pornhat.video_id_from(VIDEO_URL) == "817231"
    assert pornhat.video_id_from(EMBED_URL) == "817231"
    assert pornhat.scene_url_from(EMBED_URL) == EMBED_URL

    with pytest.raises(pornhat.ScraperError):
        pornhat.scene_url_from("https://example.com/video/817231/")


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        pornhat, "http_text", lambda *args, **kwargs: SCENE_HTML)

    scene = pornhat.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"] == (
        "Emily Norman oils her big ass until it shines "
        "for the whole BangBros crew")
    assert scene["date"] == "2026-12-02"
    assert scene["studio"]["name"] == "Bang Bros"


def test_stash_scene_by_embed_url(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return EMBED_HTML if "embed" in url else SCENE_HTML

    monkeypatch.setattr(pornhat, "http_text", fake_http)

    scene = pornhat.stash_action("sceneByURL", {"url": EMBED_URL})

    assert requested == [EMBED_URL, VIDEO_URL]
    assert scene["url"] == VIDEO_URL
    assert scene["duration"] == 899


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        pornhat, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = pornhat.stash_action("sceneByName", {"name": "emily norman"})

    assert len(scenes) == 2
    assert scenes[0]["url"] == (
        "https://www.pornhat.com/video/pure-emily-s-curvy-video/")


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "/search/" in url else SCENE_HTML

    monkeypatch.setattr(pornhat, "http_text", fake_http)

    scene = pornhat.stash_action("sceneByFragment", {
        "files": [{
            "path": "/data/media/"
                    "Emily Norman Horny MILF Gets Fucked Hard - PornHat.mp4",
        }],
    })

    # The exact search result points at a different scene URL in this fixture,
    # so the returned full page is the one mocked for non-search requests.
    assert scene["title"].startswith("Emily Norman oils")
    assert scene["url"] == VIDEO_URL


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        pornhat, "http_text", lambda *args, **kwargs: "<html></html>")

    assert pornhat.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        pornhat, "http_text", lambda *args, **kwargs: MODEL_HTML)

    performer = pornhat.stash_action(
        "performerByURL", {"url": MODEL_URL})

    assert performer["name"] == "Emily Norman"
    assert performer["image"].endswith(".png")


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        pornhat, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    performers = pornhat.stash_action(
        "performerByName", {"name": "emily"})

    assert performers == [{
        "name": "Emily Norman",
        "url": "https://www.pornhat.com/models/emily-norman/",
    }]


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            return SEARCH_HTML
        return MODEL_HTML

    monkeypatch.setattr(pornhat, "http_text", fake_http)

    performer = pornhat.stash_action(
        "performerByFragment", {"name": "Emily Norman"})

    assert performer["name"] == "Emily Norman"
    assert performer["url"] == MODEL_URL
