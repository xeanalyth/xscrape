import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest
SCRAPER = Path(__file__).parents[1] / "drtuber_scraper.py"
SPEC = importlib.util.spec_from_file_location("drtuber_scraper", SCRAPER)
drtuber = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(drtuber)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PLAYER = json.loads((FIXTURES / "player.json").read_text(encoding="utf-8"))
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.drtuber.com/video/9307190/"
    "brazzers-kendra-sunderland-kayley-gunner-fight")
PERFORMER_URL = "https://www.drtuber.com/pornstar/abella-danger"


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv("DRTUBER_PROXY", "socks5://user:pass@proxy:1080")
    assert drtuber._proxy() == "socks5h://user:pass@proxy:1080"


def test_parse_scene():
    scene = drtuber.parse_scene(SCENE_HTML, PLAYER, SCENE_URL)

    assert scene["title"] == (
        "BRAZZERS - Kendra Sunderland Kayley Gunner Fight")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://g4.drtst.com/media/videos/tmb/9307190/preview/19.jpg")
    assert scene["duration"] == 600
    assert scene["studio"] == {
        "name": "Brazzers",
        "url": "https://www.drtuber.com/channel/brazzers",
    }
    assert scene["performers"] == [
        {"name": "Kendra Sunderland",
         "url": "https://www.drtuber.com/pornstar/kendra-sunderland"},
        {"name": "Kayley Gunner",
         "url": "https://www.drtuber.com/pornstar/kayley-gunner"},
    ]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert "Babe" in tag_names
    assert "Brazzers" in tag_names
    assert "Pornstar" not in tag_names
    assert "date" not in scene


def test_parse_scene_requires_player_json():
    with pytest.raises(drtuber.ScraperError):
        drtuber.parse_scene(SCENE_HTML, {}, SCENE_URL)


def test_parse_scene_list():
    scenes = drtuber.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Abella Danger, Mona Wales In Paparazzi Part 4")
    assert first["url"] == (
        "https://www.drtuber.com/video/8069862/"
        "abella-danger-mona-wales-in-paparazzi-part-4")
    assert first["duration"] == 480
    assert first["image"] == (
        "https://g1.drtst.com/media/videos/tmb/8069862/240_180/16.jpg?1")
    assert scenes[1]["duration"] == 643


@pytest.mark.parametrize("raw,expected", [
    ("Title - DrTuber", "Title"),
    ("Title at DrTuber", "Title"),
    ("Title.DrTuber.com.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX"),
])
def test_clean_title(raw, expected):
    assert drtuber.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = drtuber.parse_scene_list(SEARCH_HTML)
    assert drtuber.pick_best_scene(
        scenes, "abella danger mona wales in paparazzi part 4") is scenes[0]
    assert drtuber.pick_best_scene(scenes, "unrelated title") is scenes[0]
    assert drtuber.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        drtuber, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        drtuber, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert drtuber.scene_for_title(scenes[0]["title"]) == {
        "title": "Full", "url": scenes[0]["url"]}


def test_parse_performer():
    performer = drtuber.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Abella Danger",
        "url": PERFORMER_URL,
        "image": (
            "https://g9.drtst.com/media/videos/tmb/2675273/240_180/15.jpg"),
    }


def test_performer_url_from():
    assert drtuber.performer_url_from("Abella Danger") == (
        "https://www.drtuber.com/pornstar/abella-danger/")
    assert drtuber.performer_url_from("/pornstar/abella-danger") == (
        "https://www.drtuber.com/pornstar/abella-danger")
    assert drtuber.performer_url_from(PERFORMER_URL) == PERFORMER_URL


def test_http_json_uses_player_accept_header(monkeypatch):
    seen = {}

    def fake_http_text(url, proxy=None, accept=None, referer=None):
        seen.update(url=url, accept=accept, referer=referer)
        return '{"title": "ok"}'

    monkeypatch.setattr(drtuber, "http_text", fake_http_text)
    assert drtuber.http_json("https://www.drtuber.com/player_config_json/") == {
        "title": "ok"}
    assert seen["accept"] == drtuber.JSON_ACCEPT


def test_fetch_scene_uses_id_and_player(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML

    def fake_http_json(url):
        requested.append(("player", url))
        return PLAYER

    monkeypatch.setattr(drtuber, "http_text", fake_http_text)
    monkeypatch.setattr(drtuber, "http_json", fake_http_json)

    scene = drtuber.fetch_scene("9307190")
    assert scene["title"].startswith("BRAZZERS")
    assert requested[0] == (
        "page", "https://www.drtuber.com/video/9307190/")
    assert "vid=9307190" in requested[1][1]


def test_stash_action_scene_by_url(monkeypatch):
    monkeypatch.setattr(drtuber, "fetch_scene", lambda url: {"url": url})
    assert drtuber.stash_action(
        "sceneByURL", {"url": SCENE_URL}) == {"url": SCENE_URL}


def test_stash_action_performer_by_fragment(monkeypatch):
    monkeypatch.setattr(
        drtuber, "performer_for_name", lambda name: {"name": name})
    assert drtuber.stash_action(
        "performerByFragment", {"name": "Abella Danger"}) == {
            "name": "Abella Danger"}


def test_stash_protocol(monkeypatch, capsys):
    monkeypatch.setattr(
        drtuber, "fetch_scene", lambda url: {"title": "Scene", "url": url})
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert drtuber.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == {"title": "Scene", "urls": [SCENE_URL]}


def test_manifest_content_hash_matches_files():
    import hashlib
    import re

    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["drtuber.yml", "drtuber_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
