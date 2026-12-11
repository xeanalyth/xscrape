import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "stiefmutter_scraper.py"
SPEC = importlib.util.spec_from_file_location(
    "stiefmutter_scraper", SCRAPER)
stiefmutter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stiefmutter)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

SCENE_URL = "https://en.stiefmutter.com/watch/285441231/"
EMBED_URL = "https://en.stiefmutter.com/embed/285441231/"
PERFORMER_URL = "https://en.stiefmutter.com/pornstar/abella-danger/"


def test_parse_stash_input_tolerates_unescaped_quotes():
    raw = (
        '{"name": "FAMILYXXX - "My Hot Stepmom Knows How To Make Me Feel '
        'Better""}')
    payload = stiefmutter.parse_stash_input(raw)
    assert payload == {
        "name": 'FAMILYXXX - "My Hot Stepmom Knows How To Make Me Feel Better"'
    }


def test_parse_stash_input_valid_json():
    assert stiefmutter.parse_stash_input('{"name": "Abby North"}') == {
        "name": "Abby North"}
    assert stiefmutter.parse_stash_input(
        '{"url": "https://en.stiefmutter.com/watch/1/", "name": "x"}'
    )["url"].endswith("/watch/1/")


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv(
        "STIEFMUTTER_PROXY", "socks5://user:pass@proxy:1080")
    assert stiefmutter._proxy() == "socks5h://user:pass@proxy:1080"


def test_proxy_normalisation_socks4(monkeypatch):
    monkeypatch.setenv("STIEFMUTTER_PROXY", "socks4://proxy:1080")
    assert stiefmutter._proxy() == "socks4a://proxy:1080"


def test_video_id_and_url():
    assert stiefmutter.video_id_from("285441231") == "285441231"
    assert stiefmutter.video_id_from(SCENE_URL) == "285441231"
    assert stiefmutter.video_id_from(EMBED_URL) == "285441231"
    assert stiefmutter.video_id_from(
        "https://stiefmutter.com/watch/285441231/") == "285441231"
    assert stiefmutter.video_id_from("/watch/285441231/") == "285441231"
    assert stiefmutter.video_id_from(
        "https://example.com/watch/285441231/") is None
    assert stiefmutter.video_url_from("285441231") == (
        "https://www.stiefmutter.com/watch/285441231/")
    assert stiefmutter.video_url_from(EMBED_URL) == SCENE_URL
    assert stiefmutter.video_url_from(
        "https://stiefmutter.com/watch/285441231/") == (
            "https://www.stiefmutter.com/watch/285441231/")
    assert stiefmutter.video_url_from("/watch/285441231/") == (
        "https://www.stiefmutter.com/watch/285441231/")


def test_parse_playervars():
    player = stiefmutter.parse_playervars(SCENE_HTML)
    assert player["video_duration"] == "1182"
    assert player["video_title"].startswith("TouchMyWife")
    assert [item["format"] for item in player["mediaDefinitions"]] == [
        "hls", "mp4"]
    assert "/media/hls/" in player["mediaDefinitions"][0]["videoUrl"]


def test_parse_playervars_missing():
    with pytest.raises(stiefmutter.ScraperError, match="playervars"):
        stiefmutter.parse_playervars("<html><body>homepage</body></html>")


def test_parse_scene():
    player = stiefmutter.parse_playervars(SCENE_HTML)
    scene = stiefmutter.parse_scene(SCENE_HTML, player, SCENE_URL)

    assert scene["title"] == (
        "TouchMyWife - Mature Housewives LOVE Black Guys - Compilation")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://pix-cdn77.ypncdn.com/c6371/videos/202607/30/57235175/"
        "original_57235175.mp4/plain/rs:fit:1280:720/vts:886"
        "?hash=QjAH8q-KymD-LoeKpk4Ik_wa0dk=&validto=1796242375")
    assert scene["duration"] == 1182
    assert scene["date"] == "2026-09-29"
    assert scene["studio"] == {
        "name": "TouchMyWife",
        "url": "https://www.stiefmutter.com/channel/touch-my-wife/",
    }
    assert scene["performers"] == [
        {"name": "Brickzilla",
         "url": "https://www.stiefmutter.com/pornstar/brickzilla/"},
        {"name": "Jonathan Jordan",
         "url": "https://www.stiefmutter.com/pornstar/jonathan-jordan/"},
        {"name": "Mandy Rhea",
         "url": "https://www.stiefmutter.com/pornstar/mandy-rhea/"},
        {"name": "Syren De Mer",
         "url": "https://www.stiefmutter.com/pornstar/syren-de-mer/"},
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert "Amateur" in tag_names
    assert "big boobs" in tag_names
    assert "Brickzilla" not in tag_names
    assert "details" not in scene


def test_parse_scene_requires_title():
    with pytest.raises(stiefmutter.ScraperError, match="no title"):
        stiefmutter.parse_scene("<html></html>", {}, SCENE_URL)


def test_parse_scene_uses_real_meta_description():
    page = (
        '<html><head><meta name="description" '
        'content="A real scene description."></head><body>'
        '<div id="watch-container"><h1 class="videoTitle">Title</h1>'
        '</div></body></html>')
    scene = stiefmutter.parse_scene(page, {}, SCENE_URL)
    assert scene["details"] == "A real scene description."


def test_parse_scene_ignores_seo_description():
    page = (
        '<html><head><meta name="description" '
        'content="Watch Title online on Stiefmutter.com."></head><body>'
        '<div id="watch-container"><h1 class="videoTitle">Title</h1>'
        '</div></body></html>')
    scene = stiefmutter.parse_scene(page, {}, SCENE_URL)
    assert "details" not in scene


def test_parse_scene_list():
    scenes = stiefmutter.parse_scene_list(SEARCH_HTML)
    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Sinning With My Stepmom Before Church Sheena Ryder")
    assert first["url"] == (
        "https://www.stiefmutter.com/watch/235978561/")
    assert first["duration"] == 1878
    assert first["image"].startswith("https://fi1-ph.ypncdn.com/")
    assert scenes[1]["duration"] == 1827


@pytest.mark.parametrize("raw,expected", [
    ("Title - Stiefmutter", "Title"),
    ("Title | Stiefmutter", "Title"),
    ("Title at Stiefmutter", "Title"),
    ("Title.Stiefmutter.com.mp4", "Title Stiefmutter com"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX"),
    ("Stiefmutter Step Fantasy", "Stiefmutter Step Fantasy"),
])
def test_clean_title(raw, expected):
    assert stiefmutter.clean_title(raw) == expected


def test_parse_date():
    assert stiefmutter._parse_date(
        "2026-09-29T20:32:06+00:00") == "2026-09-29"
    assert stiefmutter._parse_date(
        "Published on November 7, 2026") == "2026-11-07"
    assert stiefmutter._parse_date(
        "Veröffentlicht am 23. Oktober 2026") == "2026-10-23"
    assert stiefmutter._parse_date("not a date") is None


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = stiefmutter.parse_scene_list(SEARCH_HTML)
    assert stiefmutter.pick_best_scene(
        scenes, "sinning with my stepmom before church sheena ryder"
    ) is scenes[0]
    assert stiefmutter.pick_best_scene(
        scenes, "unrelated title") is scenes[0]
    assert stiefmutter.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        stiefmutter, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        stiefmutter, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert stiefmutter.scene_for_title(scenes[0]["title"]) == {
        "title": "Full", "url": scenes[0]["url"]}


def test_performer_url_from():
    assert stiefmutter.performer_url_from("Abella Danger") == (
        "https://www.stiefmutter.com/pornstar/abella-danger/")
    assert stiefmutter.performer_url_from("/pornstar/abella-danger") == (
        "https://www.stiefmutter.com/pornstar/abella-danger/")
    assert stiefmutter.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    with pytest.raises(stiefmutter.ScraperError):
        stiefmutter.performer_url_from(
            "https://example.com/pornstar/abella-danger/")


def test_parse_performer():
    performer = stiefmutter.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Abella Danger"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"].startswith("https://ei.phncdn.com/")
    assert performer["aliases"] == "Bella Danger"
    assert performer["birthdate"] == "1995-11-19"
    assert performer["ethnicity"] == "White"
    assert performer["country"] == "United States of America"
    assert performer["hair_color"] == "Brunette"
    assert performer["height"] == "162"
    assert performer["measurements"] == "32C-24-32"
    assert performer["fake_tits"] == "Natural"
    assert performer["details"].startswith("Danger might be her last name")


def test_parse_performer_requires_name():
    with pytest.raises(stiefmutter.ScraperError, match="no name"):
        stiefmutter.parse_performer(
            '<html><h1 class="name-title">Stiefmutter</h1></html>',
            PERFORMER_URL)


def test_http_text_uses_proxy_when_configured(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "_proxy", lambda: "socks5h://127.0.0.1:1080")
    seen = {}
    monkeypatch.setattr(
        stiefmutter, "_curl_text",
        lambda url, proxy, accept, referer: seen.update(
            url=url, proxy=proxy) or "<html/>")
    assert stiefmutter.http_text("https://en.stiefmutter.com/") == "<html/>"
    assert seen["proxy"] == "socks5h://127.0.0.1:1080"


def test_fetch_scene_maps_embed_to_watch(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(stiefmutter, "http_text", fake_http_text)
    scene = stiefmutter.fetch_scene(EMBED_URL)
    assert scene["title"].startswith("TouchMyWife")
    assert requested == [SCENE_URL]


def test_fetch_scene_geo_block(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "http_text",
        lambda url, **kwargs: (
            '<html><div id="checkMyAgeWrapper">Not available</div></html>'))
    with pytest.raises(stiefmutter.ScraperError, match="geo-blocked"):
        stiefmutter.fetch_scene(SCENE_URL)


def test_search_geo_block(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "http_text",
        lambda url, **kwargs: (
            '<html><div id="checkMyAgeWrapper">Not available</div></html>'))
    with pytest.raises(stiefmutter.ScraperError, match="geo-blocked"):
        stiefmutter.search_scenes("anything")


def test_search_performers_direct(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "fetch_performer",
        lambda url: {"name": "Abella Danger", "url": url})
    results = stiefmutter.search_performers("Abella Danger")
    assert results == [{
        "name": "Abella Danger",
        "url": "https://www.stiefmutter.com/pornstar/abella-danger/",
    }]


def test_search_performers_falls_back_to_search(monkeypatch):
    def fake_fetch(url):
        if url.endswith("/bella-danger/"):
            raise stiefmutter.ScraperError("missing", status=404)
        return {"name": "Bella Danger", "url": url}

    monkeypatch.setattr(stiefmutter, "fetch_performer", fake_fetch)
    monkeypatch.setattr(
        stiefmutter, "_performers_from_search",
        lambda name: [{
            "name": "Bella Danger",
            "url": "https://www.stiefmutter.com/pornstar/bella-danger-alias/",
        }])
    results = stiefmutter.search_performers("Bella Danger")
    assert results[0]["name"] == "Bella Danger"
    assert results[0]["url"].endswith("/bella-danger-alias/")


def test_stash_action_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "fetch_scene", lambda url: {"url": url})
    assert stiefmutter.stash_action(
        "sceneByURL", {"url": SCENE_URL}) == {"url": SCENE_URL}


def test_stash_action_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "search_scenes",
        lambda name, limit=20: [{"title": name}])
    assert stiefmutter.stash_action(
        "sceneByName", {"name": "Test"}) == [{"title": "Test"}]


def test_stash_action_scene_by_fragment(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "fetch_scene", lambda url: {"url": url})
    assert stiefmutter.stash_action(
        "sceneByFragment", {"url": SCENE_URL}) == {"url": SCENE_URL}

    monkeypatch.setattr(
        stiefmutter, "scene_for_title", lambda title: {"title": title})
    assert stiefmutter.stash_action(
        "sceneByQueryFragment", {"title": "A Title"}) == {
            "title": "A Title"}


def test_stash_action_performer_actions(monkeypatch):
    monkeypatch.setattr(
        stiefmutter, "fetch_performer", lambda url: {"url": url})
    assert stiefmutter.stash_action(
        "performerByURL", {"url": PERFORMER_URL}) == {"url": PERFORMER_URL}

    monkeypatch.setattr(
        stiefmutter, "search_performers",
        lambda name, limit=20: [{"name": name}])
    assert stiefmutter.stash_action(
        "performerByName", {"name": "Abella Danger"}) == [
            {"name": "Abella Danger"}]

    monkeypatch.setattr(
        stiefmutter, "performer_for_name",
        lambda name: {"name": name})
    assert stiefmutter.stash_action(
        "performerByFragment", {"name": "Abella Danger"}) == {
            "name": "Abella Danger"}


def test_stash_protocol(monkeypatch, capsys):
    monkeypatch.setattr(
        stiefmutter, "fetch_scene", lambda url: {"title": "Scene", "url": url})
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert stiefmutter.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == {"title": "Scene", "urls": [SCENE_URL]}


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["stiefmutter.yml", "stiefmutter_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
