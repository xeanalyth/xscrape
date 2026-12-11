import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "porndoe_scraper.py"
SPEC = importlib.util.spec_from_file_location("porndoe_scraper", SCRAPER)
porndoe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(porndoe)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_TRANS_HTML = (FIXTURES / "scene_trans.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
PERFORMERS_HTML = (FIXTURES / "performers.html").read_text(encoding="utf-8")
SERVICE = json.loads((FIXTURES / "service.json").read_text(encoding="utf-8"))["payload"]
EMBED = json.loads((FIXTURES / "embed.json").read_text(encoding="utf-8"))

SCENE_URL = "https://porndoe.com/watch/pd5i7y7s1h5a"
TRANS_URL = "https://porndoe.com/watch/pd0e9i5x1l3x"
PERFORMER_URL = "https://porndoe.com/pornstars-profile/lana-rhoades"


def test_parse_scene():
    scene = porndoe.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Everything Lana - The Definitive Lana Compilation")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-03-11"
    assert scene["duration"] == 1911
    assert scene["image"] == (
        "https://p.cdnc.porndoe.com/image/movie/crop/390x219/"
        "1/5/7/9/4/2/1/62288686bfa43-190_1646823393_22.jpg")
    assert scene["studio"] == {
        "name": "Blacked",
        "url": "https://porndoe.com/channel-profile/blacked",
    }
    assert scene["performers"] == [
        {"name": "Mia Malkova",
         "url": "https://porndoe.com/pornstars-profile/mia-malkova"},
        {"name": "Leah Gotti",
         "url": "https://porndoe.com/pornstars-profile/leah-gotti"},
        {"name": "Lana Rhoades",
         "url": "https://porndoe.com/pornstars-profile/lana-rhoades-1"},
    ]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert "Big Ass" in tag_names
    assert "Hardcore" in tag_names
    assert "Brunette" in tag_names
    assert "details" not in scene


def test_parse_scene_uses_player_poster():
    scene = porndoe.parse_scene(SCENE_HTML, SCENE_URL, service=SERVICE)

    assert scene["image"] == (
        "https://p.cdnc.porndoe.com/image/movie/crop/0x1080/"
        "2/3/9/2/9/9/7/video_1795657897_15.jpg")


def test_parse_trans_scene():
    scene = porndoe.parse_scene(SCENE_TRANS_HTML, TRANS_URL)

    assert scene["title"] == (
        "Curvy Trans Beauty Strokes His Cock While Kissing Him Deep")
    assert scene["duration"] == 84
    assert scene["date"] == "2026-12-01"
    assert scene["studio"] == {
        "name": "Black TGirls",
        "url": "https://porndoe.com/channel-profile/black-tgirls",
    }
    assert scene["performers"] == [{
        "name": "Brian Bonds",
        "url": "https://porndoe.com/pornstars-profile/brian-bonds",
    }]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert "Trans" in tag_names
    assert "Shemale Hardcore" in tag_names


def test_parse_scene_uses_og_fallback():
    markup = (
        '<html><head>'
        '<meta property="og:title" content="Fallback Title on PornDoe.com">'
        '<meta property="og:description" content="Description here.">'
        '<meta property="og:image" content="//p.cdnc.porndoe.com/a.jpg">'
        '<meta property="og:url" content="https://porndoe.com/watch/pdabc123">'
        '</head><body><h1 class="-heading">Fallback Title</h1></body></html>'
    )
    scene = porndoe.parse_scene(markup, "https://porndoe.com/watch/pdabc123")

    assert scene["title"] == "Fallback Title"
    assert scene["image"] == "https://p.cdnc.porndoe.com/a.jpg"


def test_parse_scene_without_title_raises():
    with pytest.raises(porndoe.ScraperError):
        porndoe.parse_scene("<html></html>", SCENE_URL)


def test_parse_scene_list():
    scenes = porndoe.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 3
    first = scenes[0]
    assert first["title"] == "Quinton, Lana"
    assert first["url"] == "https://porndoe.com/watch/pd9j3r5u5o5d"
    assert first["duration"] == 643
    assert first["image"] == (
        "https://p.cdnc.porndoe.com/image/movie/crop/390x219/"
        "1/4/4/4/1/4/4/5f664a5443ae0-537_1600539316_28.jpg")
    assert first["studio"] == {
        "name": "Brazzers",
        "url": "https://porndoe.com/channel-profile/brazzers-1",
    }
    assert first["performers"] == [
        {"name": "Lana Sharapova",
         "url": "https://porndoe.com/pornstars-profile/lana-sharapova"},
        {"name": "Quinton James",
         "url": "https://porndoe.com/pornstars-profile/quinton-james"},
    ]
    assert scenes[1]["title"] == (
        "Girls Gone Pink - Avery Lana - Rescuing Lana")


@pytest.mark.parametrize("raw,expected", [
    ("Everything Lana - The Definitive Lana Compilation - PornDoe.com.mp4",
     "Everything Lana - The Definitive Lana Compilation"),
    ("Title (PornDoe.com) - XXX Videos.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
    ("Curvy Trans Beauty [PornDoe]", "Curvy Trans Beauty"),
])
def test_clean_title(raw, expected):
    assert porndoe.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = porndoe.parse_scene_list(SEARCH_HTML)
    assert porndoe.pick_best_scene(scenes, "quinton, lana") is scenes[0]
    assert porndoe.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        porndoe, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        porndoe, "fetch_scene",
        lambda url: {"title": "Full", "url": url})
    assert porndoe.scene_for_title("Quinton, Lana") == {
        "title": "Full", "url": scenes[0]["url"]}


def test_parse_performer():
    performer = porndoe.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Lana Rhoades"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://p.cdnc.porndoe.com/image/porn_star/profile_image/"
        "crop/184x243/6/5/7/4/8/lana-rhoades-1550831565.jpg")
    assert performer["birthdate"] == "1996-09-06"
    assert performer["country"] == "US"
    assert performer["ethnicity"] == "Caucasian"
    assert performer["measurements"] == "32D-23-34"
    assert performer["height"] == "160"
    assert performer["weight"] == "52"
    assert performer["hair_color"] == "Brown"
    assert performer["eye_color"] == "Blue"
    assert performer["details"].startswith("Miss Lana Rhoades is a gorgeous")


def test_parse_performer_list():
    entries = porndoe.parse_performer_list(PERFORMERS_HTML)

    assert entries[0] == {
        "name": "Lana Rhoades",
        "url": "https://porndoe.com/pornstars-profile/lana-rhoades-1",
        "image": (
            "https://p.cdnc.porndoe.com/image/porn_star/profile_image/"
            "crop/184x243/6/5/7/4/8/lana-rhoades-1550831565.jpg"),
    }
    assert entries[1]["name"] == "Alanah Rae"


def test_video_url_helpers():
    assert porndoe.video_id_from(SCENE_URL) == "pd5i7y7s1h5a"
    assert porndoe.video_id_from("pd5i7y7s1h5a") == "pd5i7y7s1h5a"
    assert porndoe.video_id_from(
        "https://porndoe.com/embed/pd5i7y7s1h5a") == "pd5i7y7s1h5a"
    assert porndoe.video_url_from("pd5i7y7s1h5a") == SCENE_URL
    assert porndoe.video_url_from("/watch/pd5i7y7s1h5a") == SCENE_URL
    assert porndoe.video_url_from(
        "https://porndoe.com/embed/pd5i7y7s1h5a") == SCENE_URL
    assert porndoe.video_url_from(
        "https://br.porndoe.com/watch/pd0e9i5x1l3x") == TRANS_URL.replace(
            "porndoe.com", "br.porndoe.com")
    assert porndoe.video_url_from(
        "https://porndoe.com/br/watch/pd0e9i5x1l3x") == TRANS_URL.replace(
            "porndoe.com", "br.porndoe.com")

    with pytest.raises(porndoe.ScraperError):
        porndoe.video_url_from("https://example.com/watch/pd0e9i5x1l3x")


def test_performer_url_helpers():
    assert porndoe.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert porndoe.performer_url_from(
        "https://porndoe.com/pornstars-profile/lana-rhoades-1") == (
            "https://porndoe.com/pornstars-profile/lana-rhoades-1")
    assert porndoe.performer_url_from(
        "https://br.porndoe.com/pornstars-profile/lana-rhoades-1") == (
            "https://br.porndoe.com/pornstars-profile/lana-rhoades-1")
    assert porndoe.performer_url_from(
        "https://porndoe.com/br/pornstars-profile/lana-rhoades-1") == (
            "https://br.porndoe.com/pornstars-profile/lana-rhoades-1")
    assert porndoe.performer_url_from("Lana Rhoades") == (
        "https://porndoe.com/pornstars-profile/lana-rhoades")


def test_search_scenes_uses_all_sections(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        return SEARCH_HTML

    monkeypatch.setattr(porndoe, "http_text", fake_http)

    results = porndoe.search_scenes("Quinton, Lana", limit=2)
    assert len(results) == 2
    assert len(seen) == 3
    assert any("/str/search?" in url for url in seen)
    assert any("/m2f/search?" in url for url in seen)
    assert any("/gay/search?" in url for url in seen)
    assert all("keywords=Quinton%2C+Lana" in url for url in seen)


def test_search_performers(monkeypatch):
    seen = {}

    def fake_http(url, *args, **kwargs):
        seen["url"] = url
        return PERFORMERS_HTML

    monkeypatch.setattr(porndoe, "http_text", fake_http)

    results = porndoe.search_performers("lana rhoades", limit=1)
    assert results == [{
        "name": "Lana Rhoades",
        "url": "https://porndoe.com/pornstars-profile/lana-rhoades-1",
        "image": (
            "https://p.cdnc.porndoe.com/image/porn_star/profile_image/"
            "crop/184x243/6/5/7/4/8/lana-rhoades-1550831565.jpg"),
    }]
    assert "pornstars?keywords=lana+rhoades" in seen["url"]


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(porndoe, "fetch_service_payload", lambda url: SERVICE)

    scene = porndoe.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == (
        "Everything Lana - The Definitive Lana Compilation")
    assert scene["performers"][0]["name"] == "Mia Malkova"


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    calls = []

    def fake_scene_for_title(title):
        calls.append(title)
        return {"title": title}

    monkeypatch.setattr(porndoe, "scene_for_title", fake_scene_for_title)

    scene = porndoe.stash_action("sceneByFragment", {
        "files": [{
            "path": ("/media/Everything Lana - The Definitive "
                     "Lana Compilation - PornDoe.com.mp4"),
        }],
    })

    assert scene == {
        "title": "Everything Lana - The Definitive Lana Compilation"}
    assert calls == ["Everything Lana - The Definitive Lana Compilation"]


def test_stash_scene_by_fragment_prefers_scene_url(monkeypatch):
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(porndoe, "fetch_service_payload", lambda url: None)
    monkeypatch.setattr(
        porndoe, "scene_for_title",
        lambda title: pytest.fail("title search used"))

    scene = porndoe.stash_action("sceneByFragment", {"url": SCENE_URL})
    assert scene["title"] == (
        "Everything Lana - The Definitive Lana Compilation")


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: SEARCH_HTML)

    scenes = porndoe.stash_action("sceneByName", {"name": "Quinton, Lana"})

    assert scenes[0]["title"] == "Quinton, Lana"
    assert scenes[0]["url"] == "https://porndoe.com/watch/pd9j3r5u5o5d"


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: PERFORMER_HTML)

    performer = porndoe.stash_action("performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Lana Rhoades"
    assert performer["country"] == "US"


def test_stash_performer_by_name_and_fragment(monkeypatch):
    monkeypatch.setattr(
        porndoe, "search_performers", lambda name, limit=10: [{
            "name": "Lana Rhoades",
            "url": "https://porndoe.com/pornstars-profile/lana-rhoades-1",
        }])
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: PERFORMER_HTML)

    results = porndoe.stash_action("performerByName", {"name": "Lana Rhoades"})
    assert results[0]["name"] == "Lana Rhoades"

    performer = porndoe.stash_action(
        "performerByFragment", {"name": "Lana Rhoades"})
    assert performer["name"] == "Lana Rhoades"

    performer = porndoe.stash_action(
        "performerByFragment", {"url": PERFORMER_URL})
    assert performer["url"] == PERFORMER_URL


def test_stash_unknown_action_raises():
    with pytest.raises(porndoe.ScraperError):
        porndoe.stash_action("somethingElse", {})


def test_stash_cli_reads_json(monkeypatch, capsys):
    monkeypatch.setattr(porndoe, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(porndoe, "fetch_service_payload", lambda url: None)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert porndoe.main(["--stash", "sceneByURL"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["title"] == (
        "Everything Lana - The Definitive Lana Compilation")


def test_proxy_normalization():
    assert porndoe._normalize_proxy("socks5://127.0.0.1:1080") == (
        "socks5h://127.0.0.1:1080")
    assert porndoe._normalize_proxy("socks4://127.0.0.1:1080") == (
        "socks4a://127.0.0.1:1080")
    assert porndoe._normalize_proxy("http://127.0.0.1:8080") == (
        "http://127.0.0.1:8080")


def test_curl_fallback_uses_proxy(monkeypatch):
    captured = {}

    class Result:
        returncode = 0
        stdout = "body"
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Result()

    monkeypatch.setattr(porndoe.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(porndoe.subprocess, "run", fake_run)

    body = porndoe._curl_text(
        "https://porndoe.com/watch/pd0e9i5x1l3x",
        proxy="socks5h://127.0.0.1:1080",
        headers={"Referer": "https://porndoe.com/"})

    assert body == "body"
    assert "--proxy" in captured["cmd"]
    assert "socks5h://127.0.0.1:1080" in captured["cmd"]
    assert "Referer: https://porndoe.com/" in captured["cmd"]


def test_manifest_and_yaml():
    import hashlib

    package = Path(__file__).parents[1]
    manifest = (package / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["porndoe.yml", "porndoe_scraper.py"]

    digest = hashlib.sha256()
    for name in files:
        digest.update((package / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
    assert re.search(r'^date: "\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"$',
                     manifest, re.M)

    yaml_text = (package / "porndoe.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByQueryFragment", "sceneByName",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert f"{action}:" in yaml_text
    assert "porndoe_scraper.py" in yaml_text
