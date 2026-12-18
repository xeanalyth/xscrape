import datetime
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "iceporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("iceporn_scraper", SCRAPER)
iceporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(iceporn)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PLAYER = json.loads((FIXTURES / "player.json").read_text(encoding="utf-8"))
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.iceporn.com/video/7736566/"
    "abella-danger-returns-to-suck-fuck-and-deliver-a-joi")
PERFORMER_URL = "https://www.iceporn.com/pornstar/abella-danger"
TODAY = datetime.date(2026, 12, 2)


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv("ICEPORN_PROXY", "socks5://user:pass@proxy:1080")
    assert iceporn._proxy() == "socks5h://user:pass@proxy:1080"


def test_parse_relative_date():
    assert iceporn._parse_relative_date("7 days", TODAY) == "2026-11-25"
    assert iceporn._parse_relative_date("1 week", TODAY) == "2026-11-25"
    assert iceporn._parse_relative_date("2 months", TODAY) == "2026-10-03"
    assert iceporn._parse_relative_date("yesterday", TODAY) == "2026-12-01"
    assert iceporn._parse_relative_date("", TODAY) is None


def test_parse_scene():
    scene = iceporn.parse_scene(SCENE_HTML, PLAYER, SCENE_URL, today=TODAY)

    assert scene["title"] == (
        "Abella Danger Returns To Suck Fuck And Deliver A JOI")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-25"
    assert scene["image"] == (
        "https://g9.iceppsn.com/media/videos/tmb/7736566/preview/20.jpg")
    assert scene["duration"] == 603
    assert scene["studio"] == {
        "name": "Mr Pov",
        "url": "https://www.iceporn.com/channel/2339/mr-pov",
    }
    assert scene["performers"] == [
        {"name": "Abella Danger",
         "url": "https://www.iceporn.com/pornstar/abella-danger"},
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names[:4] == ["Amateur", "Big boobs", "Blowjob", "Brunette"]
    assert "Mr Pov" not in tag_names
    assert "Abella Danger" not in tag_names


def test_parse_scene_uses_website_over_submitter():
    html = SCENE_HTML.replace(
        '<span><em>Submitted: <a href="/channel/2339/mr-pov">Mr Pov</a> </em></span>',
        '<span><em>Submitted: <a href="/user/lesleyk25">lesleyk25</a> </em></span>')
    html = html.replace(
        'href="/partner/vid/7736566"',
        'href="/user_site_out.php?link=http%3A%2F%2Fwww.BlacksScrewBlondes.com"')
    html = html.replace(
        '>Mr Pov</a> </em></span>\n      </div>',
        '> Blacks Screw Blondes</a> </em></span>\n      </div>')
    scene = iceporn.parse_scene(html, PLAYER, SCENE_URL, today=TODAY)

    assert scene["studio"] == {
        "name": "Blacks Screw Blondes",
        "url": "http://www.BlacksScrewBlondes.com",
    }


def test_parse_scene_falls_back_to_site_studio_without_website_or_channel():
    html = SCENE_HTML.replace(
        '<span><em>Submitted: <a href="/channel/2339/mr-pov">Mr Pov</a> </em></span>',
        '<span><em>Submitted: <a href="/user/lesleyk25">lesleyk25</a> </em></span>')
    html = html.replace(
        '<span><em>Website: <a target="_blank" rel="nofollow" '
        'href="/partner/vid/7736566">Mr Pov</a> </em></span>', '')
    scene = iceporn.parse_scene(html, PLAYER, SCENE_URL, today=TODAY)

    assert scene["studio"] == {
        "name": "IcePorn",
        "url": "https://www.iceporn.com/",
    }


def test_parse_scene_falls_back_to_html_metadata():
    scene = iceporn.parse_scene(SCENE_HTML, {}, SCENE_URL)

    assert scene["title"] == (
        "Abella Danger Returns To Suck Fuck And Deliver A JOI")
    assert scene["duration"] == 603
    assert scene["performers"][0]["name"] == "Abella Danger"


def test_parse_scene_list():
    scenes = iceporn.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Abella Danger Returns To Suck Fuck And Deliver A JOI")
    assert first["url"] == SCENE_URL
    assert first["duration"] == 603
    assert first["image"] == (
        "https://g1.iceppsn.com/media/videos/tmb/7736566/220_135/20.jpg")
    assert scenes[1]["duration"] == 361


def test_search_cleans_site_noise(monkeypatch):
    seen = {}

    def fake(url, proxy=None, accept=None, referer=None):
        seen["url"] = url
        return ""

    monkeypatch.setattr(iceporn, "http_text", fake)
    iceporn.search_scenes("Title - IcePorn.com")
    assert seen["url"].endswith("/search/videos/Title")


def test_search_404_is_empty(monkeypatch):
    def fail(url, proxy=None, accept=None, referer=None):
        raise iceporn.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(iceporn, "http_text", fail)
    assert iceporn.search_scenes("no such title") == []


@pytest.mark.parametrize("raw,expected", [
    ("Title - IcePorn.com", "Title"),
    ("Title - Porn Tube, Sex Videos - IcePorn.com", "Title"),
    ("Title.IcePorn.com.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
])
def test_clean_title(raw, expected):
    assert iceporn.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = iceporn.parse_scene_list(SEARCH_HTML)
    assert iceporn.pick_best_scene(
        scenes, "abella danger returns to suck fuck and deliver a joi"
    ) is scenes[0]
    assert iceporn.pick_best_scene(scenes, "unrelated title") is scenes[0]
    assert iceporn.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        iceporn, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        iceporn, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert iceporn.scene_for_title(scenes[0]["title"]) == {
        "title": "Full", "url": scenes[0]["url"]}


def test_parse_performer_skips_logo_heading():
    performer = iceporn.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Abella Danger",
        "url": PERFORMER_URL,
        "image": (
            "https://g4.iceppsn.com/media/videos/tmb/3482197/240_180/20.jpg"),
    }


def test_performer_url_from():
    assert iceporn.performer_url_from("Abella Danger") == (
        "https://www.iceporn.com/pornstar/abella-danger/")
    assert iceporn.performer_url_from("/pornstar/abella-danger") == (
        "https://www.iceporn.com/pornstar/abella-danger")
    assert iceporn.performer_url_from(PERFORMER_URL) == PERFORMER_URL


def test_http_json_uses_player_accept_header(monkeypatch):
    seen = {}

    def fake_http_text(url, proxy=None, accept=None, referer=None):
        seen.update(url=url, accept=accept, referer=referer)
        return '{"title": "ok"}'

    monkeypatch.setattr(iceporn, "http_text", fake_http_text)
    assert iceporn.http_json("https://www.iceporn.com/player_config_json/") == {
        "title": "ok"}
    assert seen["accept"] == iceporn.JSON_ACCEPT


def test_fetch_scene_uses_id_and_player(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML

    def fake_http_json(url):
        requested.append(("player", url))
        return PLAYER

    monkeypatch.setattr(iceporn, "http_text", fake_http_text)
    monkeypatch.setattr(iceporn, "http_json", fake_http_json)

    scene = iceporn.fetch_scene("7736566")
    assert scene["title"].startswith("Abella Danger")
    assert requested[0] == (
        "page", "https://www.iceporn.com/video/7736566/")
    assert "vid=7736566" in requested[1][1]


def test_video_id_from_html():
    assert iceporn.video_id_from_html(
        "<script>const id = 49399;</script>") == 49399
    assert iceporn.video_id_from_html(
        '<meta property="og:image" '
        'content="https://iceporn.tv/api/cover/49399/scene.jpg">') == 49399
    assert iceporn.video_id_from_html("<html>no id here</html>") is None


def test_video_url_from_slug_only():
    slug_url = (
        "https://iceporn.tv/video/"
        "surprise-anal-threesome-with-my-gf-and-her-french-friend")
    assert iceporn.video_id_from(slug_url) is None
    assert iceporn.video_url_from(slug_url) == (
        "https://www.iceporn.com/video/"
        "surprise-anal-threesome-with-my-gf-and-her-french-friend")


def test_fetch_scene_slug_only_reads_page_id(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML.replace(
            "<head>", "<head><script>const id = 7736566;</script>")

    def fake_http_json(url):
        requested.append(("player", url))
        return PLAYER

    monkeypatch.setattr(iceporn, "http_text", fake_http_text)
    monkeypatch.setattr(iceporn, "http_json", fake_http_json)

    slug_url = (
        "https://iceporn.tv/video/"
        "abella-danger-returns-to-suck-fuck-and-deliver-a-joi")
    scene = iceporn.fetch_scene(slug_url)
    assert scene["title"].startswith("Abella Danger")
    assert requested[0] == ("page", slug_url)
    assert "vid=7736566" in requested[1][1]


def test_stash_action_scene_by_url(monkeypatch):
    monkeypatch.setattr(iceporn, "fetch_scene", lambda url: {"url": url})
    assert iceporn.stash_action(
        "sceneByURL", {"url": SCENE_URL}) == {"url": SCENE_URL}


def test_stash_action_performer_by_fragment(monkeypatch):
    monkeypatch.setattr(
        iceporn, "performer_for_name", lambda name: {"name": name})
    assert iceporn.stash_action(
        "performerByFragment", {"name": "Abella Danger"}) == {
            "name": "Abella Danger"}


def test_stash_protocol(monkeypatch, capsys):
    monkeypatch.setattr(
        iceporn, "fetch_scene", lambda url: {"title": "Scene", "url": url})
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert iceporn.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == {"title": "Scene", "urls": [SCENE_URL]}


def test_stash_protocol_error_returns_empty_object(monkeypatch, capsys):
    def fail(url):
        raise iceporn.ScraperError("no page")

    monkeypatch.setattr(iceporn, "fetch_scene", fail)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert iceporn.main(["--stash", "sceneByURL"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "no page" in captured.err


def test_manifest_content_hash_matches_files():
    import hashlib
    import re

    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["iceporn.yml", "iceporn_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
