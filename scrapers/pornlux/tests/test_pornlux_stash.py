import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornlux_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornlux_scraper", SCRAPER)
pl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pl)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornlux.com/video/phph5eb399e1e6b91"
XH_SCENE_URL = "https://pornlux.com/video/xhxhg6I61"
PERFORMER_URL = "https://pornlux.com/pornstar/riley-reid"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def tag_names(scene):
    return [tag["name"] for tag in scene.get("tags", [])]


def test_parse_scene_ph_public_scene():
    scene = pl.parse_scene(fixture("scene_ph.html"), SCENE_URL)

    assert scene["title"] == (
        "He Takes it up the Ass because thats what she wants")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://t.porniux.com/videos/phph5eb399e1e6b91.webp")
    assert scene["performers"] == [{
        "name": "Nycbisexcouple",
        "url": "https://pornlux.com/pornstar/nycbisexcouple",
    }]
    assert "studio" not in scene
    assert "duration" not in scene
    assert "date" not in scene
    assert tag_names(scene) == [
        "HD Porn", "Verified Amateurs", "Homemade", "Hardcore", "Fetish",
        "Kink", "Threesome", "3Some", "FMM In Threesome", "Bisexual",
        "Bisexual Male",
    ]


def test_parse_scene_xh_playerjs_has_channel_and_poster():
    scene = pl.parse_scene(fixture("scene_xh_playerjs.html"), XH_SCENE_URL)

    assert scene["title"] == (
        "Stepsister got seduced and started masturbating after seeing her "
        "step brother")
    assert scene["url"] == XH_SCENE_URL
    assert scene["image"] == (
        "https://t.porniux.com/videos/xhxhg6I61.webp")
    assert scene["performers"] == [{
        "name": "Mr Entertainer",
        "url": "https://pornlux.com/pornstar/mr-entertainer",
    }]
    assert scene["studio"] == {
        "name": "Faphouse",
        "url": "https://pornlux.com/channel/faphouse",
    }
    assert tag_names(scene) == [
        "Teen", "Big Ass", "Big Tits", "Hardcore", "MILF", "Indian", "Sex",
    ]


def test_parse_scene_rejects_page_without_title():
    with pytest.raises(pl.ScraperError, match="title"):
        pl.parse_scene("<html><head><title></title></head></html>", SCENE_URL)


def test_scene_urls():
    for url in (
        SCENE_URL,
        "https://www.pornlux.com/video/phph5eb399e1e6b91/",
        "https://pornlux.com/video/phph5eb399e1e6b91?utm_source=x",
        "http://pornlux.com/video/ph63d913caa1bf3",
    ):
        assert pl.is_scene_url(url), url
        assert pl.scene_url_from(url) == (
            "https://pornlux.com/video/"
            + url.rstrip("/").split("?")[0].rsplit("/", 1)[-1])
    for url in (
        "https://pornlux.com/",
        "https://pornlux.com/videos/hd-porn",
        "https://pornlux.com/pornstar/riley-reid",
        "https://example.com/video/phph5eb399e1e6b91",
    ):
        assert not pl.is_scene_url(url), url


def test_parse_scene_list():
    scenes = pl.parse_scene_list(fixture("search.html"))

    assert scenes == [
        {
            "title": "He Takes it up the Ass because thats what she wants",
            "url": "https://pornlux.com/video/phph5eb399e1e6b91",
            "image": "https://t.porniux.com/videos/phph5eb399e1e6b91.webp",
            "duration": 183,
        },
        {
            "title": (
                "Stunning MILF Kristi Lust Takes It up The Ass in a Hot "
                "Bathroom Fuck"),
            "url": "https://pornlux.com/video/xhxhcJ0H0",
            "image": "https://t.porniux.com/videos/xhxhcJ0H0.webp",
            "duration": 910,
        },
        {
            "title": (
                "Mia Malkova Takes It Up The Ass While He Sucks Her Toes"),
            "url": "https://pornlux.com/video/xhxhxaJ3F",
            "image": "https://t.porniux.com/videos/xhxhxaJ3F.webp",
            "duration": 780,
        },
    ]


def test_search_scenes_builds_hyphen_slug(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, data=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(pl, "http_text", fake_http)
    scenes = pl.search_scenes(
        "He Takes it up the Ass because thats what she wants", limit=2)
    assert len(scenes) == 2
    assert requested == [
        "https://pornlux.com/videos/"
        "He-Takes-it-up-the-Ass-because-thats-what-she-wants"]


def test_search_scenes_returns_empty_for_unknown_search(monkeypatch):
    def fake_http(url, proxy=None, data=None):
        raise pl.ScraperError("HTTP 400", status=400)

    monkeypatch.setattr(pl, "http_text", fake_http)
    assert pl.search_scenes("???") == []


def test_pick_best_scene_matches_title():
    scenes = pl.parse_scene_list(fixture("search.html"))
    best = pl.pick_best_scene(
        scenes, "He Takes it up the Ass because thats what she wants")
    assert best["url"] == SCENE_URL
    assert pl.pick_best_scene(scenes, "completely unrelated title") is None


def test_scene_for_title_fetches_best_scene(monkeypatch):
    monkeypatch.setattr(
        pl, "search_scenes",
        lambda title, limit=20: pl.parse_scene_list(fixture("search.html")))
    fetched = []

    def fake_fetch(url, enrich=True):
        fetched.append((url, enrich))
        return {
            "title": "He Takes it up the Ass because thats what she wants",
            "url": url,
            "tags": [{"name": "Hardcore"}],
        }

    monkeypatch.setattr(pl, "fetch_scene", fake_fetch)
    scene = pl.scene_for_title(
        "He Takes it up the Ass because thats what she wants.mp4")
    assert scene["url"] == SCENE_URL
    assert fetched == [(SCENE_URL, True)]


def test_hydrate_search_results_fetches_best_and_first(monkeypatch):
    results = pl.parse_scene_list(fixture("search.html"))

    def fake_fetch(url, enrich=True):
        assert enrich is False
        return {
            "url": url,
            "performers": [{"name": "Cast"}],
            "tags": [{"name": "Hardcore"}],
        }

    monkeypatch.setattr(pl, "fetch_scene", fake_fetch)
    hydrated = pl._hydrate_search_results(
        results, "Stunning MILF Kristi Lust Takes It up The Ass in a Hot "
        "Bathroom Fuck")
    assert hydrated[0]["performers"] == [{"name": "Cast"}]
    assert hydrated[1]["performers"] == [{"name": "Cast"}]
    assert "performers" not in hydrated[2]


def test_embed_url_and_pornhub_enrichment(monkeypatch):
    markup = fixture("scene_ph.html")
    assert pl._embed_url(markup, SCENE_URL) == (
        "https://www.pornhub.com/embed/ph5eb399e1e6b91")

    def fake_http(url, proxy=None, data=None):
        assert url == "https://www.pornhub.com/embed/ph5eb399e1e6b91"
        return fixture("embed_ph.html")

    monkeypatch.setattr(pl, "http_text", fake_http)
    scene = {"title": "Example", "image": "https://pornlux.com/thumb.webp"}
    pl._enrich_from_embed(
        scene, "https://www.pornhub.com/embed/ph5eb399e1e6b91")
    assert scene["duration"] == 111
    assert scene["date"] == "2021-02-01"
    assert scene["image"] == "https://pornlux.com/thumb.webp"


def test_embed_enrichment_ignores_failed_embed(monkeypatch):
    def fake_http(url, proxy=None, data=None):
        raise pl.ScraperError("HTTP 410", status=410)

    monkeypatch.setattr(pl, "http_text", fake_http)
    scene = {"title": "Example"}
    pl._enrich_from_embed(
        scene, "https://www.pornhub.com/embed/ph5eb399e1e6b91")
    assert scene == {"title": "Example"}


def test_parse_performer():
    performer = pl.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer == {"name": "Riley Reid", "url": PERFORMER_URL}


def test_performer_urls():
    assert pl.is_performer_url(PERFORMER_URL)
    assert pl.is_performer_url(
        "https://www.pornlux.com/pornstar/nycbisexcouple?sort=new")
    assert not pl.is_performer_url(SCENE_URL)
    assert not pl.is_performer_url("https://example.com/pornstar/riley-reid")
    assert pl.performer_url_from(
        "https://www.pornlux.com/pornstar/riley-reid/") == PERFORMER_URL


def test_search_performers_uses_page_search_api(monkeypatch):
    captured = {}

    def fake_json(url, proxy=None, data=None):
        captured["url"] = url
        captured["data"] = data
        return {
            "items": [
                {"url": "/pornstar/amber-rain", "name": "Amber Rain",
                 "count_used": 43},
                {"url": "/pornstar/amber-raines", "name": "Amber Raines",
                 "count_used": 9},
                {"url": "/channel/amber", "name": "Amber"},
            ],
            "search_text": "amber rain",
        }

    monkeypatch.setattr(pl, "http_json", fake_json)
    results = pl.search_performers("Amber Rain", limit=20)
    assert captured == {
        "url": "https://pornlux.com/ajax/page_search/pm",
        "data": {"text": "Amber Rain"},
    }
    assert results == [
        {"name": "Amber Rain",
         "url": "https://pornlux.com/pornstar/amber-rain"},
        {"name": "Amber Raines",
         "url": "https://pornlux.com/pornstar/amber-raines"},
    ]


def test_performer_for_name_requires_a_title_match(monkeypatch):
    monkeypatch.setattr(pl, "search_performers", lambda name, limit=20: [
        {"name": "Amber Rain", "url": "https://pornlux.com/pornstar/amber-rain"},
    ])
    monkeypatch.setattr(pl, "fetch_performer", lambda url: {
        "name": "Amber Rain", "url": url})
    assert pl.performer_for_name("Amber Rain") == {
        "name": "Amber Rain",
        "url": "https://pornlux.com/pornstar/amber-rain",
    }
    assert pl.performer_for_name("Someone Completely Different") is None


def test_scene_from_fragment_reads_urls_list(monkeypatch):
    seen = {}

    def fake_fetch(url, enrich=True):
        seen["url"] = url
        return {"title": "Example", "tags": [{"name": "Blonde"}]}

    monkeypatch.setattr(pl, "fetch_scene", fake_fetch)
    scene = pl.stash_action("sceneByFragment", {"urls": [SCENE_URL]})
    assert seen["url"] == SCENE_URL
    assert scene["title"] == "Example"


def test_scene_from_fragment_uses_filename_title(monkeypatch):
    monkeypatch.setattr(
        pl, "scene_for_title",
        lambda title, limit=20: {
            "title": "Matched", "found": pl.clean_title(title)})
    scene = pl.stash_action("sceneByFragment", {
        "files": [{"path": "/media/My Scene 1080p.mp4"}],
    })
    assert scene == {"title": "Matched", "found": "My Scene"}


def test_performer_from_fragment_uses_name(monkeypatch):
    monkeypatch.setattr(
        pl, "performer_for_name",
        lambda name: {"name": name, "url": PERFORMER_URL})
    performer = pl.stash_action("performerByFragment", {"name": "Riley Reid"})
    assert performer == {"name": "Riley Reid", "url": PERFORMER_URL}


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(pl, "_proxy_override", None)
    monkeypatch.setenv("PORNLUX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert pl._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("PORNLUX_PROXY")
    assert pl._proxy() == "http://standard-proxy:3128"


def test_stash_result_normalises_urls_tags_and_coerces_duration():
    result = pl._stash_result({
        "title": "Example",
        "url": SCENE_URL,
        "duration": 480,
        "studio": {"name": "Studio", "url": "https://pornlux.com/channel/x"},
        "performers": [
            {"name": "One", "url": "https://pornlux.com/pornstar/one"},
        ],
        "tags": [
            {"name": "Hd Porn", "url": "https://pornlux.com/videos/hd-porn"},
            {"name": "hardcore"},
            {"name": "Hardcore"},
        ],
    })
    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert result["duration"] == "480"
    assert result["studio"]["urls"] == ["https://pornlux.com/channel/x"]
    assert result["performers"][0]["urls"] == [
        "https://pornlux.com/pornstar/one"]
    assert result["tags"] == [{"name": "HD Porn"}, {"name": "Hardcore"}]


def test_stash_mode_prints_json_and_never_traces_back(monkeypatch, capsys):
    monkeypatch.setattr(
        pl, "stash_action", lambda action, payload: (_ for _ in ()).throw(
            RuntimeError("boom")))
    import io
    import sys
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    code = pl.main(["--stash", "sceneByURL"])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out) == {}
    assert "error: boom" in captured.err
