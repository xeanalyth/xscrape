import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "someporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("someporn_scraper", SCRAPER)
someporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(someporn)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
SUGGESTION_JSON = (FIXTURES / "suggestion.json").read_text(encoding="utf-8")

SCENE_URL = "https://some.porn/video/329328/damn-stepdad-you-have-a-massive-cock"
PERFORMER_URL = "https://some.porn/pornmodels/natasha-nice"


def test_parse_scene():
    scene = someporn.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Damn, stepdad you have a MASSIVE cock!"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-12-01"
    assert scene["duration"] == 480
    assert scene["image"] == (
        "https://thumbs.some.porn/mP/g1/u_/RO/R/screens/000.jpg")
    assert scene["details"].startswith("My stepdaughter entered")
    assert scene["studio"] == {
        "name": "Perved Family",
        "url": "https://some.porn/channels/perved-family",
    }
    assert scene["performers"] == [
        {
            "name": "GI Joey",
            "url": "https://some.porn/shemale/pornmodels/gi-joey",
        },
        {
            "name": "Amira Mae",
            "url": "https://some.porn/pornmodels/amira-mae",
        },
    ]
    assert scene["tags"] == [
        {"name": "cumshot", "url": "https://some.porn/c/23/cumshot"},
        {"name": "old-young 18+", "url": "https://some.porn/c/95/old-young"},
        {"name": "Reality", "url": "https://some.porn/c/125/reality"},
        {"name": "stepdad", "url": "https://some.porn/c/585/stepdad"},
    ]


def test_parse_scene_uses_og_and_poster_fallbacks():
    markup = """
        <html><head>
        <meta property="og:title" content="Fallback Title | Some.Porn" />
        <meta property="og:description" content="Fallback description." />
        <meta property="og:image" content="//thumbs.some.porn/a/screens/000.jpg" />
        <meta property="video:duration" content="125" />
        </head><body>
        <video id="video-page-player">
          <source src="https://cdn.example/video.mp4" type="video/mp4" />
        </video>
        </body></html>
    """

    scene = someporn.parse_scene(markup, SCENE_URL)

    assert scene["title"] == "Fallback Title"
    assert scene["details"] == "Fallback description."
    assert scene["image"] == "https://thumbs.some.porn/a/screens/000.jpg"
    assert scene["duration"] == 125


def test_parse_scene_without_title_raises():
    with pytest.raises(someporn.ScraperError):
        someporn.parse_scene("<html></html>", SCENE_URL)


def test_parse_scene_list():
    scenes = someporn.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0] == {
        "title": "Test",
        "url": "https://some.porn/video/236106/test",
        "image": "https://thumbs.some.porn/cN/uE/K0/wH/g/thumbs/360/jpg/000.jpg",
        "duration": 180,
    }
    assert scenes[1]["title"] == "Test Titke"
    assert scenes[1]["url"] == "https://some.porn/video/321148/test-titke"
    assert scenes[1]["duration"] == 485


@pytest.mark.parametrize("raw,expected", [
    ("Damn, stepdad you have a MASSIVE cock! | Some.Porn",
     "Damn, stepdad you have a MASSIVE cock!"),
    ("Some.Porn - Test Scene", "Test Scene"),
    ("Test.Scene.1080p.mp4", "Test Scene 1080p"),
])
def test_clean_title(raw, expected):
    assert someporn.clean_title(raw) == expected


def test_pick_best_scene():
    scenes = someporn.parse_scene_list(SEARCH_HTML)

    assert someporn.pick_best_scene(scenes, "test") is scenes[0]
    assert someporn.pick_best_scene(scenes, "test titke") is scenes[1]
    assert someporn.pick_best_scene([], "anything") is None


def test_parse_performer():
    performer = someporn.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Natasha Nice",
        "url": PERFORMER_URL,
        "image": (
            "https://thumbs.some.porn/250x250/users/avatars/"
            "7m/1a/xR/JN/g/7m1axRJNg.png"
        ),
    }


def test_parse_performer_default_avatar_is_ignored():
    markup = """
        <html><body>
        <h1>new Amira Mae videos</h1>
        <img alt="Amira Mae"
             src="https://static.some.porn/static/some/public/assets/images/avatars/female-avatar.svg">
        </body></html>
    """

    performer = someporn.parse_performer(markup, PERFORMER_URL)

    assert performer == {"name": "Amira Mae", "url": PERFORMER_URL}


def test_parse_suggestion_and_search_performers():
    entries = someporn.parse_suggestion(SUGGESTION_JSON)

    assert entries == [
        {
            "name": "Lana Rhoades",
            "url": "https://some.porn/pornmodels/lana-rhoades",
            "image": (
                "https://thumbs.some.porn/250x250/users/avatars/"
                "_p/2D/-R/1N/g/_p2D-R1Ng.png.webp"
            ),
        },
        {
            "name": "Lana Rhoades Solo",
            "url": "https://some.porn/pornmodels/lana-rhoades-solo",
        },
    ]


def test_search_performers_ranks_models(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: SUGGESTION_JSON)

    results = someporn.search_performers("lana")

    assert results[0]["name"] == "Lana Rhoades"
    assert results[0]["image"].startswith("https://thumbs.some.porn/")
    assert results[1]["name"] == "Lana Rhoades Solo"


def test_video_url_helpers():
    assert someporn.video_id_from("329328") == "329328"
    assert someporn.video_url_from("329328") == (
        "https://some.porn/video/329328")
    assert someporn.video_url_from(
        "https://some.porn/embed/329328/damn-stepdad-you-have-a-massive-cock"
    ) == SCENE_URL
    assert someporn.video_url_from(
        "https://some.porn/gay/video/328136/let-me-fuck-the-ceos-twink-stepson"
    ) == (
        "https://some.porn/video/328136/"
        "let-me-fuck-the-ceos-twink-stepson"
    )

    with pytest.raises(someporn.ScraperError):
        someporn.video_url_from("https://example.com/video/329328/test")


def test_performer_url_helpers():
    assert someporn.performer_url_from("natasha-nice") == PERFORMER_URL
    assert someporn.performer_url_from(
        "https://some.porn/shemale/pornmodels/gi-joey?page=2"
    ) == "https://some.porn/shemale/pornmodels/gi-joey"

    with pytest.raises(someporn.ScraperError):
        someporn.performer_url_from("https://example.com/pornmodels/test")


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: SCENE_HTML)

    scene = someporn.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Damn, stepdad you have a MASSIVE cock!"
    assert scene["studio"]["name"] == "Perved Family"


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = someporn.stash_action("sceneByName", {"name": "test"})

    assert len(scenes) == 2
    assert scenes[0]["url"] == "https://some.porn/video/236106/test"


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "search=" in url else SCENE_HTML

    monkeypatch.setattr(someporn, "http_text", fake_http)

    scene = someporn.stash_action("sceneByFragment", {
        "files": [{"path": (
            "/data/media/Damn, stepdad you have a MASSIVE cock! - Some.Porn.mp4"
        )}],
    })

    assert scene["title"] == "Damn, stepdad you have a MASSIVE cock!"


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: "<html></html>")

    assert someporn.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = someporn.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Natasha Nice"
    assert performer["image"].endswith(".png")


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        someporn, "http_text", lambda *args, **kwargs: SUGGESTION_JSON)

    performers = someporn.stash_action(
        "performerByName", {"name": "lana"})

    assert performers[0]["name"] == "Lana Rhoades"


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/suggestion" in url:
            return SUGGESTION_JSON
        return PERFORMER_HTML

    monkeypatch.setattr(someporn, "http_text", fake_http)

    performer = someporn.stash_action(
        "performerByFragment", {"name": "Lana Rhoades"})

    assert performer["name"] == "Natasha Nice"
    assert performer["url"] == PERFORMER_URL
