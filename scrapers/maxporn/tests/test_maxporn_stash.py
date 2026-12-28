"""Parser, Stash protocol and package wiring tests for MAX.PORN."""

import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "maxporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("maxporn_scraper", SCRAPER)
mp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mp)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://max.porn/videos/621030/"
    "glamorous-monika-may-hot-milf-movie-metart-x/"
)
EMBED_URL = "https://max.porn/embed/621030"
MODEL_URL = "https://max.porn/models/monika-may/"
FULL_TITLE = "Intense Orgasm film with gorgeous Monika May from MetArt X"
SEARCH_QUERY = "Intense Orgasm film with gorgeous Monika May from MetArt X"


def test_parse_scene():
    scene = mp.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == FULL_TITLE
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2025-08-09"
    assert scene["duration"] == 506
    assert scene["image"] == (
        "https://static.max.porn/contents/videos_screenshots/"
        "621000/621030/640x360/1.jpg")
    assert "details" not in scene
    assert scene["studio"] == {
        "name": "MetArt X",
        "urls": ["https://max.porn/channels/metart-x/"],
    }
    assert scene["performers"] == [{
        "name": "Monika May",
        "urls": [MODEL_URL],
    }]
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:4] == ["HD", "Brunette", "MILF", "Babe"]
    assert "Met Art X" in tags
    assert "Monika May" in tags
    assert len(tags) == len(set(tag.casefold() for tag in tags)) == 25


def test_parse_scene_uses_json_ld_fallbacks_and_distinct_details():
    markup = SCENE_HTML.replace(
        '"description": '
        '"Intense Orgasm film with gorgeous Monika May from Grab",',
        '"description": '
        '"A longer scene description that is not just the title",', 1)
    markup = markup.split('<div class="tags">', 1)[0] + "</body></html>"

    scene = mp.parse_scene(markup, SCENE_URL)

    assert scene["title"] == FULL_TITLE
    assert scene["details"] == (
        "A longer scene description that is not just the title")
    assert scene["studio"]["name"] == "MetArt X"
    assert scene["studio"]["urls"] == [
        "https://access.metartx.com/track/6672.MX.23.255.5.0.0/"]
    assert scene["performers"] == [{"name": "Monika May"}]
    assert [tag["name"] for tag in scene["tags"]][:3] == [
        "HD", "Brunette", "MILF"]
    assert "Monika May" in [tag["name"] for tag in scene["tags"]]


def test_scene_and_performer_url_parsing():
    assert mp.scene_url_from(SCENE_URL) == SCENE_URL
    assert mp.scene_url_from(SCENE_URL.rstrip("/")) == SCENE_URL
    assert mp.scene_url_from(SCENE_URL + "?utm_source=test") == SCENE_URL
    assert mp.scene_url_from(
        "http://www.max.porn/videos/621030/anything/") == (
        "https://max.porn/videos/621030/anything/")
    assert mp.scene_url_from(EMBED_URL) == EMBED_URL
    assert mp.scene_url_from("https://max.porn/embed/621030/") == EMBED_URL
    assert mp.scene_url_from("621030") == EMBED_URL
    assert mp.is_scene_url(SCENE_URL)
    assert mp.is_scene_url(EMBED_URL)
    assert not mp.is_performer_url(SCENE_URL)
    assert mp.performer_url_from(MODEL_URL) == MODEL_URL
    assert mp.performer_url_from("monika-may") == MODEL_URL
    assert mp.performer_url_from(
        "https://www.max.porn/models/monika-may") == MODEL_URL
    assert mp.is_performer_url(MODEL_URL)
    assert not mp.is_scene_url(MODEL_URL)
    with pytest.raises(mp.ScraperError):
        mp.scene_url_from("https://example.com/videos/621030/slug/")
    with pytest.raises(mp.ScraperError):
        mp.scene_url_from("https://max.porn/models/monika-may/")
    with pytest.raises(mp.ScraperError):
        mp.performer_url_from("https://max.porn/models/")


@pytest.mark.parametrize("value,expected", [
    (FULL_TITLE + " - MAX.PORN.mp4", FULL_TITLE),
    ("/downloads/Intense Orgasm Scene - MaxPorn.mp4",
     "Intense Orgasm Scene"),
    ("[12345] Sample Scene 1080p.mp4", "Sample Scene"),
    ("Sample.Scene.720p.mp4", "Sample Scene"),
])
def test_clean_title(value, expected):
    assert mp.clean_title(value) == expected


def test_parse_search():
    results = mp.parse_search(SEARCH_HTML, limit=2)

    assert len(results) == 2
    assert results[0] == {
        "title": "Masturbation video with hot Monika May from Grab",
        "urls": [
            "https://max.porn/videos/696925/metart-x-met-art-x-porn/"],
        "image": (
            "https://static.max.porn/contents/videos_screenshots/"
            "696000/696925/640x360/1.jpg"),
        "duration": 721,
    }
    assert results[1]["urls"] == [SCENE_URL]
    assert results[1]["duration"] == 506


def test_candidate_queries_lead_with_exact_then_salient():
    queries = mp._candidate_queries(FULL_TITLE)

    assert queries[0] == FULL_TITLE
    assert queries[1] == "Intense Orgasm Monika May MetArt X"
    assert "Intense Orgasm gorgeous Monika" in queries
    assert len(queries) == len(dict.fromkeys(q.casefold() for q in queries))


def test_search_falls_back_when_long_title_returns_nothing(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        if len(requested) == 1:
            return "<html><head><title>Search</title></head><body></body></html>"
        return SEARCH_HTML

    monkeypatch.setattr(mp, "http_text", fake_http)

    results = mp.search_scenes(FULL_TITLE)

    assert len(requested) == 2
    assert "q=Intense+Orgasm+Monika+May+MetArt+X" in requested[1]
    assert [row["urls"][0] for row in results] == [
        "https://max.porn/videos/696925/metart-x-met-art-x-porn/",
        SCENE_URL,
        "https://max.porn/videos/299021/blackbullchallenge-featuring-"
        "monika-may-s-blowjob-porn/",
    ]
    best = mp.pick_best_scene(results, FULL_TITLE)
    assert best["urls"] == [SCENE_URL]


def test_search_scenes_returns_first_nonempty_results_as_last_resort(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML

    monkeypatch.setattr(mp, "http_text", fake_http)

    results = mp.search_scenes("A completely unrelated title", limit=1)

    assert len(results) == 1
    assert results[0]["urls"] == [
        "https://max.porn/videos/696925/metart-x-met-art-x-porn/"]


def test_fetch_scene_direct_and_embed(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return EMBED_HTML if "/embed/" in url else SCENE_HTML

    monkeypatch.setattr(mp, "http_text", fake_http)

    scene = mp.fetch_scene(SCENE_URL)
    assert scene["title"] == FULL_TITLE
    assert calls == [SCENE_URL]

    calls.clear()
    embedded = mp.fetch_scene(EMBED_URL)
    assert embedded["title"] == FULL_TITLE
    assert calls == [EMBED_URL, SCENE_URL]


def test_parse_performer():
    performer = mp.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer == {
        "name": "Monika May",
        "urls": [MODEL_URL],
    }


def test_parse_performer_optional_image():
    markup = MODEL_HTML.replace(
        "</head>",
        '<meta property="og:image" content="/contents/models/20502/'
        's1_monika-may1.jpg"></head>')
    performer = mp.parse_performer(markup, MODEL_URL)
    assert performer["image"] == (
        "https://max.porn/contents/models/20502/s1_monika-may1.jpg")


def test_fetch_performer_from_slug_or_url(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return MODEL_HTML

    monkeypatch.setattr(mp, "http_text", fake_http)

    assert mp.fetch_performer("Monika May")["name"] == "Monika May"
    assert mp.fetch_performer(MODEL_URL)["name"] == "Monika May"
    assert calls == [MODEL_URL, MODEL_URL]


def test_performer_for_name_falls_back_to_scene_cast(monkeypatch):
    calls = []

    def fake_fetch_performer(value):
        calls.append(value)
        if value == "monika-may":
            raise mp.ScraperError("HTTP 404", status=404)
        return mp.parse_performer(MODEL_HTML, MODEL_URL)

    monkeypatch.setattr(mp, "fetch_performer", fake_fetch_performer)
    monkeypatch.setattr(
        mp, "search_scenes",
        lambda *args, **kwargs: [{"title": FULL_TITLE, "urls": [SCENE_URL]}])
    monkeypatch.setattr(
        mp, "fetch_scene",
        lambda *args, **kwargs: mp.parse_scene(SCENE_HTML, SCENE_URL))

    performer = mp.performer_for_name("Monika May")

    assert performer["name"] == "Monika May"
    assert calls == ["monika-may", MODEL_URL]


def test_stash_actions(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/embed/" in url:
            return EMBED_HTML
        if "/search/" in url:
            return SEARCH_HTML
        if "/models/" in url:
            return MODEL_HTML
        if "/videos/" in url:
            return SCENE_HTML
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(mp, "http_text", fake_http)

    by_url = mp.stash_action("sceneByURL", {"url": EMBED_URL})
    assert by_url["title"] == FULL_TITLE

    by_name = mp.stash_action("sceneByName", {"name": FULL_TITLE})
    assert isinstance(by_name, list)
    assert by_name[0]["urls"] == [
        "https://max.porn/videos/696925/metart-x-met-art-x-porn/"]

    by_query = mp.stash_action(
        "sceneByQueryFragment", {"title": FULL_TITLE})
    assert by_query["title"] == FULL_TITLE

    by_file = mp.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/downloads/" + FULL_TITLE + " - MAX.PORN.mp4"}]})
    assert by_file["title"] == FULL_TITLE

    performer_url = mp.stash_action(
        "performerByURL", {"url": MODEL_URL})
    assert performer_url["name"] == "Monika May"

    performer_name = mp.stash_action(
        "performerByName", {"name": "Monika May"})
    assert performer_name == [{"name": "Monika May", "urls": [MODEL_URL]}]

    performer_fragment = mp.stash_action(
        "performerByFragment", {"name": "Monika May"})
    assert performer_fragment["name"] == "Monika May"


def test_stash_result_normalises_urls_tags_and_duration():
    result = mp._stash_result({
        "url": SCENE_URL,
        "duration": 506,
        "tags": [{"name": "met art"}, {"name": "Met Art"}],
        "studio": {"name": "MetArt X", "url": "https://max.porn/channels/metart-x/"},
        "performers": [{"name": "Monika May", "url": MODEL_URL}],
    })

    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert result["duration"] == 506
    assert result["tags"] == [{"name": "Met Art"}]
    assert result["studio"]["urls"] == ["https://max.porn/channels/metart-x/"]
    assert result["performers"][0]["urls"] == [MODEL_URL]


def test_cli_stash_error_shapes(monkeypatch, capsys):
    def fail(action, payload):
        raise mp.ScraperError("boom")

    monkeypatch.setattr(mp, "stash_action", fail)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    assert mp.main(["--stash", "sceneByURL"]) == 0
    assert json.loads(capsys.readouterr().out) == {}

    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert mp.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_no_proxy_private_hosts():
    assert mp._bypass_proxy("http://localhost/")
    assert mp._bypass_proxy("http://127.0.0.1/")
    assert mp._bypass_proxy("http://10.10.10.6:9999/graphql")
    assert not mp._bypass_proxy("https://max.porn/")


def test_package_manifest_and_yaml_declare_all_actions():
    manifest = (PACKAGE / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: maxporn$", manifest, re.M)
    assert re.search(r'^name: "MAX\.PORN \(XS\)"$', manifest, re.M)
    assert "maxporn.yml" in manifest
    assert "maxporn_scraper.py" in manifest

    yml = (PACKAGE / "maxporn.yml").read_text(encoding="utf-8")
    actions = (
        "sceneByURL", "sceneByName", "sceneByQueryFragment",
        "sceneByFragment", "performerByURL", "performerByName",
        "performerByFragment",
    )
    for action in actions:
        assert action in yml
    for operation in actions:
        if operation == "sceneByName":
            assert "--stash\n    - sceneByName" in yml
        else:
            assert f"--stash\n      - {operation}" in yml or \
                f"--stash\n    - {operation}" in yml
    assert "max.porn/videos/" in yml
    assert "max.porn/embed/" in yml
    assert "max.porn/models/" in yml
    assert "../_xscrape_shared/search_images_scraper.py" in yml
