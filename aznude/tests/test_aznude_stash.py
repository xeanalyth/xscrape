import datetime
import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "aznude_scraper.py"
SPEC = importlib.util.spec_from_file_location("aznude_scraper", SCRAPER)
aznude = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(aznude)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
CELEB_HTML = (FIXTURES / "celeb.html").read_text(encoding="utf-8")
SEARCH_JSON = json.loads((FIXTURES / "search.json").read_text(encoding="utf-8"))

SCENE_URL = (
    "https://www.aznude.com/azncdn/"
    "2fb55500d4ad413cad49f98ad2e7e244/"
    "2fb55500d4ad413cad49f98ad2e7e244-hd.html"
)
NOW = datetime.date(2026, 12, 4)


def test_parse_scene():
    scene = aznude.parse_scene(SCENE_HTML, SCENE_URL, now=NOW)

    assert scene["title"] == (
        "Sara Boustany, Kristina Bogic Lesbian, Butt Scene in The Body")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-29"
    assert scene["duration"] == 69
    assert scene["image"] == (
        "https://cdn2.aznude.com/"
        "2fb55500d4ad413cad49f98ad2e7e244/"
        "2fb55500d4ad413cad49f98ad2e7e244-gigantic-4.jpg")
    assert scene["details"] == (
        "Watch Sara Boustany's Lesbian, Butt scene for free on AZNude "
        "(1 minute and 9 seconds).")
    assert scene["performers"] == [
        {
            "name": "Kristina Bogic",
            "url": "https://www.aznude.com/view/celeb/k/kristinabogic.html",
        },
        {
            "name": "Sara Boustany",
            "url": "https://www.aznude.com/view/celeb/s/saraboustany.html",
        },
    ]
    assert scene["tags"] == [{"name": "lesbian"}, {"name": "butt"}]


def test_parse_scene_without_title_raises():
    with pytest.raises(aznude.ScraperError):
        aznude.parse_scene("<html></html>", SCENE_URL, now=NOW)


@pytest.mark.parametrize("raw,expected", [
    ("5 days ago", "2026-11-29"),
    ("Yesterday", "2026-12-03"),
    ("Today", "2026-12-04"),
    ("2 weeks ago", "2026-11-20"),
    ("1 year ago", "2025-12-04"),
    ("Nov 29, 2026", "2026-11-29"),
])
def test_relative_date(raw, expected):
    assert aznude._relative_date(raw, now=NOW) == expected


def test_parse_search_results():
    scenes = aznude.parse_search_results(SEARCH_JSON)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Sara Boustany, Kristina Bogic Lesbian, Butt Scene in The Body")
    assert first["url"] == SCENE_URL
    assert first["date"] == "2026-11-29"
    assert first["duration"] == 69
    assert first["image"] == (
        "https://cdn2.aznude.com/"
        "2fb55500d4ad413cad49f98ad2e7e244/"
        "2fb55500d4ad413cad49f98ad2e7e244-gigantic-4.jpg")
    assert [p["name"] for p in first["performers"]] == [
        "Kristina Bogic", "Sara Boustany"]
    assert scenes[1]["tags"] == [{"name": "bra"}, {"name": "underwear"}]


@pytest.mark.parametrize("raw,expected", [
    ("Sara Boustany Lesbian Scene - AZNude", "Sara Boustany Lesbian Scene"),
    ("Sara Boustany Scene - AZNude.com - XXX Videos.mp4",
     "Sara Boustany Scene"),
    ("Scene [AZNude].mp4", "Scene"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
])
def test_clean_title(raw, expected):
    assert aznude.clean_title(raw) == expected


def test_video_id_and_url_helpers():
    assert aznude.video_id_from(SCENE_URL) == "2fb55500d4ad413cad49f98ad2e7e244"
    assert aznude.video_id_from("2fb55500d4ad413cad49f98ad2e7e244") == (
        "2fb55500d4ad413cad49f98ad2e7e244")
    embed = (
        "https://www.aznude.com/embed/"
        "2fb55500d4ad413cad49f98ad2e7e244-hd.html")
    assert aznude.video_id_from(embed) == "2fb55500d4ad413cad49f98ad2e7e244"
    assert aznude.scene_url_from("2fb55500d4ad413cad49f98ad2e7e244") == embed

    with pytest.raises(aznude.ScraperError):
        aznude.scene_url_from("https://example.com/video/1/")


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = aznude.parse_search_results(SEARCH_JSON)
    assert aznude.pick_best_scene(
        scenes, "Sara Boustany, Kristina Bogic Lesbian, Butt Scene in The Body"
    ) is scenes[0]
    assert aznude.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        aznude, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        aznude, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert aznude.scene_for_title("Sara Boustany") == {
        "title": "Full", "url": SCENE_URL}


def test_search_scenes_uses_json_endpoint(monkeypatch):
    seen = {}

    def fake_search(query):
        seen["query"] = query
        return SEARCH_JSON

    monkeypatch.setattr(aznude, "search_json", fake_search)

    results = aznude.search_scenes("Sara Boustany", limit=1)
    assert len(results) == 1
    assert seen["query"] == "Sara Boustany"


def test_fetch_scene_follows_embed_canonical(monkeypatch):
    embed_url = (
        "https://www.aznude.com/embed/"
        "2fb55500d4ad413cad49f98ad2e7e244-hd.html")
    embed_page = (
        '<html><head><link rel="canonical" href="%s"></head></html>'
        % SCENE_URL)
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return embed_page if url == embed_url else SCENE_HTML

    monkeypatch.setattr(aznude, "http_text", fake_http)

    scene = aznude.fetch_scene(embed_url)

    assert calls == [embed_url, SCENE_URL]
    assert scene["title"].startswith("Sara Boustany")
    assert scene["performers"]


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(aznude, "http_text", lambda *a, **k: SCENE_HTML)

    scene = aznude.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"].startswith("Sara Boustany")
    assert scene["duration"] == 69


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    calls = []

    def fake_scene_for_title(title):
        calls.append(title)
        return {"title": title}

    monkeypatch.setattr(aznude, "scene_for_title", fake_scene_for_title)

    scene = aznude.stash_action("sceneByFragment", {
        "files": [{
            "path": "/media/Sara Boustany Scene - AZNude.com - XXX Videos.mp4",
        }],
    })

    assert scene == {"title": "Sara Boustany Scene"}
    assert calls == ["Sara Boustany Scene"]


def test_stash_scene_by_query_fragment_prefers_url(monkeypatch):
    monkeypatch.setattr(aznude, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        aznude, "scene_for_title",
        lambda title: pytest.fail("title search used"))

    scene = aznude.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})
    assert scene["url"] == SCENE_URL


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(aznude, "search_json", lambda query: SEARCH_JSON)

    scenes = aznude.stash_action("sceneByName", {"name": "Sara Boustany"})

    assert scenes[0]["title"].startswith("Sara Boustany")
    assert scenes[0]["url"] == SCENE_URL


def test_parse_performer_page():
    performer = aznude.parse_performer_page(
        CELEB_HTML,
        "https://www.aznude.com/view/celeb/c/camillesullivan.html")

    assert performer == {
        "name": "Camille Sullivan",
        "url": "https://www.aznude.com/view/celeb/c/camillesullivan.html",
        "image": "https://cdn2.aznude.com/biopic/65710_biopic.jpg",
    }


def test_parse_performer_results():
    performers = aznude.parse_performer_results(SEARCH_JSON)

    assert performers == [{
        "name": "Sara Boustany",
        "url": "https://www.aznude.com/view/celeb/s/saraboustany.html",
        "image": (
            "https://cdn2.aznude.com/"
            "biopic/sara-boustany-290bacba_biopic.jpg"),
    }]


def test_parse_performer_entry_maps_catalogue_fields():
    performer = aznude.parse_performer_entry({
        "text": "Jenna Ortega",
        "url": "/view/celeb/j/jennaortega-112547.html",
        "thumb": "/biopic/jenna-ortega.jpg",
        "birthdate": "2002-09-27",
        "birthplace": "US",
        "aka": "Jenna Marie Ortega; Jenna",
        "ethnicity_text": "Hispanic",
        "hair_text": "Brunette Hair",
    })

    assert performer == {
        "name": "Jenna Ortega",
        "url": "https://www.aznude.com/view/celeb/j/jennaortega-112547.html",
        "image": "https://cdn2.aznude.com/biopic/jenna-ortega.jpg",
        "birthdate": "2002-09-27",
        "country": "US",
        "ethnicity": "Hispanic",
        "hair_color": "Brunette",
        "aliases": ["Jenna Marie Ortega", "Jenna"],
    }


def test_search_performers_ranks_exact_match(monkeypatch):
    monkeypatch.setattr(aznude, "search_json", lambda query: {
        "data": {"celebs": [
            {"text": "Sara Boustany Smith", "url": "/view/celeb/s/a.html"},
            {"text": "Sara Boustany", "url": "/view/celeb/s/b.html"},
        ]},
    })

    performers = aznude.search_performers("Sara Boustany")

    assert [p["name"] for p in performers] == [
        "Sara Boustany", "Sara Boustany Smith"]


def test_fetch_performer_enriches_from_search(monkeypatch):
    monkeypatch.setattr(aznude, "http_text", lambda *a, **k: CELEB_HTML)
    monkeypatch.setattr(aznude, "search_json", lambda query: {
        "data": {"celebs": [{
            "text": "Camille Sullivan",
            "url": "/view/celeb/c/camillesullivan.html",
            "thumb": "/biopic/65710_biopic.jpg",
            "birthplace": "US",
            "ethnicity_text": "White",
        }]},
    })

    performer = aznude.fetch_performer(
        "https://www.aznude.com/view/celeb/c/camillesullivan.html")

    assert performer["country"] == "US"
    assert performer["image"] == "https://cdn2.aznude.com/biopic/65710_biopic.jpg"


def test_stash_performer_actions(monkeypatch):
    monkeypatch.setattr(aznude, "http_text", lambda *a, **k: CELEB_HTML)
    monkeypatch.setattr(aznude, "search_json", lambda query: SEARCH_JSON)

    by_url = aznude.stash_action("performerByURL", {
        "url": "https://www.aznude.com/view/celeb/c/camillesullivan.html",
    })
    assert by_url["name"] == "Camille Sullivan"

    by_name = aznude.stash_action(
        "performerByName", {"name": "Sara Boustany"})
    assert by_name[0]["name"] == "Sara Boustany"

    by_fragment = aznude.stash_action(
        "performerByFragment", {"name": "Sara Boustany"})
    assert by_fragment["name"] == "Sara Boustany"


def test_stash_unknown_action_raises():
    with pytest.raises(aznude.ScraperError):
        aznude.stash_action("groupByURL", {"url": SCENE_URL})


def test_stash_cli_reads_json(monkeypatch, capsys):
    monkeypatch.setattr(aznude, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert aznude.main(["--stash", "sceneByURL"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["title"].startswith("Sara Boustany")
