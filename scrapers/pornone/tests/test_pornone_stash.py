import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornone_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornone_scraper", SCRAPER)
pornone = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pornone)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
PERFORMERS_HTML = (FIXTURES / "performers.html").read_text(encoding="utf-8")

SCENE_URL = "https://pornone.com/myvideo/lilly-james-when-dad-is-away/278298257/"
PERFORMER_URL = "https://pornone.com/lisa-ann-porn-videos-10/"


def test_parse_scene():
    scene = pornone.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Lilly James When Dad Is Away2"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2023-02-06"
    assert scene["duration"] == 2421
    assert scene["image"] == "https://th-eu4.pornone.com/t/57/278298257/b25.jpg"
    assert scene["details"].startswith("Watch, stream and download lilly james")
    assert scene["studio"] == {
        "name": "viejosebas",
        "url": "https://pornone.com/submitted/viejosebas/7438757/",
    }
    assert scene["performers"] == [{
        "name": "Lilly James",
        "url": "https://pornone.com/lilly-james-porn-videos-99999/",
    }]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert "MILF" in tag_names
    assert "Big Boobs" in tag_names


def test_parse_scene_uses_og_fallbacks():
    markup = (
        '<html><head>'
        '<meta property="og:title" content="Fallback Title &mdash; PornOne ex vPorn">'
        '<meta property="og:description" content="Description here.">'
        '<meta property="og:image" content="//th-eu4.pornone.com/t/1/a.jpg">'
        '<meta property="og:url" content="https://pornone.com/myvideo/fallback/1/">'
        "</head></html>"
    )
    scene = pornone.parse_scene(markup, "https://pornone.com/myvideo/fallback/1/")

    assert scene["title"] == "Fallback Title"
    assert scene["image"] == "https://th-eu4.pornone.com/t/1/a.jpg"
    assert scene["details"] == "Description here."


def test_parse_scene_without_title_raises():
    with pytest.raises(pornone.ScraperError):
        pornone.parse_scene("<html></html>", SCENE_URL)


def test_parse_scene_list():
    scenes = pornone.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == "Lilly James When Dad Is Away2"
    assert first["url"] == SCENE_URL
    assert first["duration"] == 2421
    assert first["image"] == "https://th-eu4.pornone.com/t/57/278298257/d9.jpg"
    assert first["studio"] == {"name": "viejosebas"}
    assert scenes[1]["title"] == "Lilly James The Real Thing"


@pytest.mark.parametrize("raw,expected", [
    ("Lilly James When Dad Is Away2 - PornOne ex vPorn", "Lilly James When Dad Is Away2"),
    ("Title &mdash; PornOne.com", "Title"),
    ("Title - PornOne - XXX Videos.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
])
def test_clean_title(raw, expected):
    assert pornone.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = pornone.parse_scene_list(SEARCH_HTML)
    assert pornone.pick_best_scene(scenes, "lilly james when dad is away2") is scenes[0]
    assert pornone.pick_best_scene(scenes, "lilly james when dad is away2 extended") is scenes[0]
    assert pornone.pick_best_scene([], "anything") is None

    monkeypatch.setattr(pornone, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(pornone, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert pornone.scene_for_title("Lilly James When Dad Is Away2") == {
        "title": "Full", "url": scenes[0]["url"]}


def test_parse_performer():
    performer = pornone.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Lisa Ann"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://th-eu3.pornone.com/images/pornstars/"
        "17-lisa-ann-porn-videos-10-small.jpg")
    assert performer["aliases"] == (
        "Lee Ann Vision, Zina Sunshine, Leesa, Nailin Palin")
    assert performer["birthdate"] == "1972-05-09"
    assert performer["country"] == "US"
    assert performer["ethnicity"] == "Caucasian"
    assert performer["hair_color"] == "Brunette"
    assert performer["eye_color"] == "Brown"
    assert performer["height"] == "157"
    assert performer["weight"] == "50"
    assert performer["measurements"] == "38DD-20-34"
    assert performer["fake_tits"] == "Yes"
    assert performer["piercings"] == "Yes"
    assert "Lisa Anne Corpora" in performer["details"]


def test_parse_performer_list():
    entries = pornone.parse_performer_list(PERFORMERS_HTML)

    assert entries[0] == {
        "name": "Lisa Ann",
        "url": "https://pornone.com/lisa-ann-porn-videos-10/",
    }
    assert entries[1]["name"] == "Lilly James"
    assert pornone._next_index_page(PERFORMERS_HTML) is None


def test_video_helpers():
    assert pornone.video_id_from(SCENE_URL) == 278298257
    assert pornone.video_id_from("278298257") == 278298257
    assert pornone.video_id_from("https://pornone.com/embed/278298257/") == 278298257
    assert pornone.video_id_from(
        "https://pornone.com/ass-licking/p-fuck-me/279343657/") == 279343657
    assert pornone.video_id_from(
        "https://pornone.com/ass-licking/p-fuck-me/279343657/?x=1#r1"
    ) == 279343657
    assert pornone.video_id_from(PERFORMER_URL) is None
    assert pornone.video_url_from("278298257") == (
        "https://pornone.com/myvideo/x/278298257/")
    assert pornone.video_url_from(
        "https://pornone.com/embed/278298257/") == (
            "https://pornone.com/myvideo/x/278298257/")
    assert pornone.video_url_from(
        "https://pornone.com/ass-licking/p-fuck-me/279343657/") == (
            "https://pornone.com/myvideo/x/279343657/")

    with pytest.raises(pornone.ScraperError):
        pornone.video_url_from("https://example.com/video/1/")


def test_performer_url_from():
    assert pornone.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert pornone.performer_url_from(
        "https://pornone.com/lisa-ann-porn-videos-10") == PERFORMER_URL
    assert pornone.performer_url_from(
        "/lisa-ann-porn-videos-10/") == PERFORMER_URL
    assert pornone.performer_url_from(
        "lisa-ann-porn-videos-10") == PERFORMER_URL


def test_search_scenes_uses_search_page(monkeypatch):
    seen = {}

    def fake_http(url, *args, **kwargs):
        seen["url"] = url
        return SEARCH_HTML

    monkeypatch.setattr(pornone, "http_text", fake_http)

    results = pornone.search_scenes("Lilly James", limit=1)
    assert len(results) == 1
    assert "search?q=Lilly+James" in seen["url"]


def test_search_performers_by_index(monkeypatch):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: PERFORMERS_HTML)

    results = pornone.search_performers_by_index("lisa")

    assert results[0] == {
        "name": "Lisa Ann",
        "url": "https://pornone.com/lisa-ann-porn-videos-10/",
    }


def test_search_performers_by_scenes(monkeypatch):
    monkeypatch.setattr(
        pornone, "search_scenes", lambda name, limit=8: [
            {"title": "Scene", "url": SCENE_URL},
        ])
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: SCENE_HTML)

    results = pornone.search_performers_by_scenes("lilly james")

    assert results == [{
        "name": "Lilly James",
        "url": "https://pornone.com/lilly-james-porn-videos-99999/",
    }]


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: SCENE_HTML)

    scene = pornone.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Lilly James When Dad Is Away2"
    assert scene["performers"][0]["name"] == "Lilly James"


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    calls = []

    def fake_scene_for_title(title):
        calls.append(title)
        return {"title": title}

    monkeypatch.setattr(pornone, "scene_for_title", fake_scene_for_title)

    scene = pornone.stash_action("sceneByFragment", {
        "files": [{
            "path": "/media/Lilly James When Dad Is Away2 - PornOne.com - XXX Videos.mp4",
        }],
    })

    assert scene == {"title": "Lilly James When Dad Is Away2"}
    assert calls == ["Lilly James When Dad Is Away2"]


def test_stash_scene_by_fragment_prefers_scene_url(monkeypatch):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        pornone, "scene_for_title",
        lambda title: pytest.fail("title search used"))

    scene = pornone.stash_action("sceneByFragment", {"url": SCENE_URL})
    assert scene["title"] == "Lilly James When Dad Is Away2"


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: SEARCH_HTML)

    scenes = pornone.stash_action("sceneByName", {"name": "Lilly James"})

    assert scenes[0]["title"] == "Lilly James When Dad Is Away2"
    assert scenes[0]["url"] == SCENE_URL


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: PERFORMER_HTML)

    performer = pornone.stash_action("performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Lisa Ann"
    assert performer["country"] == "US"


def test_stash_performer_by_name_and_fragment(monkeypatch):
    monkeypatch.setattr(pornone, "search_performers", lambda name, limit=10: [{
        "name": "Lisa Ann",
        "url": PERFORMER_URL,
    }])
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: PERFORMER_HTML)

    results = pornone.stash_action("performerByName", {"name": "Lisa Ann"})
    assert results[0]["name"] == "Lisa Ann"

    performer = pornone.stash_action(
        "performerByFragment", {"name": "Lisa Ann"})
    assert performer["name"] == "Lisa Ann"

    performer = pornone.stash_action(
        "performerByFragment", {"url": PERFORMER_URL})
    assert performer["url"] == PERFORMER_URL


def test_stash_unknown_action_raises():
    with pytest.raises(pornone.ScraperError):
        pornone.stash_action("somethingElse", {})


def test_stash_cli_reads_json(monkeypatch, capsys):
    monkeypatch.setattr(pornone, "http_text", lambda *a, **k: SCENE_HTML)

    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert pornone.main(["--stash", "sceneByURL"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["title"] == "Lilly James When Dad Is Away2"
