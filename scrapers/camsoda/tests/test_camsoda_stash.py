import hashlib
import importlib.util
import io
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "camsoda_scraper.py"
SPEC = importlib.util.spec_from_file_location("camsoda_scraper", SCRAPER)
cs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cs)

FIXTURES = Path(__file__).parent / "fixtures"
MEDIA_URL = (
    "https://www.camsoda.com/jessiemegan/media/"
    "flash-tits-in-public/6179272")
PORN_URL = (
    "https://www.camsoda.com/porn/video/"
    "kyler_quinn_loves_big_black_cock")
PERFORMER_URL = "https://www.camsoda.com/jessiemegan"
PORNSTAR_URL = "https://www.camsoda.com/porn/pornstar/kyler-quinn"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_url_helpers():
    assert cs.scene_url_from(MEDIA_URL) == MEDIA_URL
    assert cs.scene_url_from(PORN_URL) == PORN_URL
    assert cs.scene_url_from(
        "https://www.camsoda.com/de/jessiemegan/media/"
        "flash-tits-in-public/6179272/?x=1") == MEDIA_URL
    assert cs.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert cs.performer_url_from(PORNSTAR_URL) == PORNSTAR_URL
    assert cs.performer_url_from("jessiemegan") == PERFORMER_URL
    assert cs.scene_url_from(
        "https://www.camsoda.com/search/video/loly33") is None
    assert not cs.is_performer_url(
        "https://www.camsoda.com/search/video/loly33")


def test_parse_media_scene():
    scene = cs.parse_scene(fixture("media_scene.html"), MEDIA_URL)

    assert scene["title"] == "FLASH TITS IN PUBLIC"
    assert scene["url"] == MEDIA_URL
    assert scene["date"] == "2021-11-26"
    assert scene["duration"] == 67
    assert scene["image"] == (
        "https://media-secure.camsoda.com/user/videos/"
        "6179272/6179272.thumb.jpg")
    assert scene["performers"] == [{
        "name": "JessieMegan",
        "url": PERFORMER_URL,
    }]
    assert "details" not in scene


def test_parse_porn_scene():
    scene = cs.parse_scene(fixture("porn_scene.html"), PORN_URL)

    assert scene["title"] == "Kyler Quinn Loves Big Black Cock"
    assert scene["url"] == PORN_URL
    assert scene["date"] == "2024-03-06"
    assert scene["duration"] == 598
    assert scene["image"].endswith("/exclusive-videos/720/thumb_20240306211955.jpg")
    assert [p["name"] for p in scene["performers"]] == [
        "Kyler Quinn", "BrickZilla"]
    assert scene["performers"][0]["url"] == (
        "https://www.camsoda.com/kylerquinn")
    tag_names = [tag["name"] for tag in scene["tags"]]
    for name in ("BBC", "Interracial", "Teen (18+)", "Masturbation"):
        assert name in tag_names


def test_parse_search_video():
    cards = cs.parse_search_video(fixture("search_video.html"))

    assert len(cards) >= 10
    first = cards[0]
    assert first["title"] == "FLASH TITS IN PUBLIC"
    assert first["url"] == MEDIA_URL
    assert first["duration"] == 67
    assert any("/porn/video/" in card["url"] for card in cards)


def test_parse_search_porn():
    cards = cs.parse_search_porn(fixture("search_porn.html"))
    assert len(cards) == 6
    assert cards[0]["title"] == "Kyler Quinn Loves Big Black Cock"
    assert cards[0]["url"] == PORN_URL
    assert cards[0]["duration"] == 598
    assert cards[0]["performers"][0]["name"] == "Kyler Quinn"


def test_search_scenes_combines_and_ranks_searches(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        if "/porn/search/" in url:
            return fixture("search_porn.html")
        return fixture("search_video.html")

    monkeypatch.setattr(cs, "http_text", fake_http)
    results = cs.search_scenes("FLASH TITS IN PUBLIC", limit=5)
    assert results[0]["url"] == MEDIA_URL
    assert len(results) == 5
    assert any("/porn/search/FLASH%20TITS%20IN%20PUBLIC" in url for url in seen)

    results = cs.search_scenes("Kyler Quinn Loves Big Black Cock", limit=5)
    assert results[0]["url"] == PORN_URL
    assert any("/search/video/kyler-quinn-loves-big-black-cock" in url
               for url in seen)


def test_parse_performer():
    performer = cs.parse_performer(
        fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "JessieMegan"
    assert performer["url"] == PERFORMER_URL
    assert performer["country"] == "CO"
    assert performer["eye_color"] == "Brown"
    assert performer["hair_color"] == "Black"
    assert performer["image"].startswith(
        "https://media.livemediahost.com/")
    tag_names = [tag["name"] for tag in performer["tags"]]
    assert "Cute" in tag_names
    assert len(tag_names) == len(set(tag_names))


def test_parse_pornstar_performer():
    performer = cs.parse_performer(
        fixture("performer_pornstar.html"), PORNSTAR_URL)

    assert performer["name"] == "Kyler Quinn"
    assert performer["url"] == PORNSTAR_URL
    assert performer["details"].startswith("About Kyler Quinn")
    assert [tag["name"] for tag in performer["tags"]] == [
        "Petite", "Teen (18+)"]


def test_parse_search_performers():
    results = cs.parse_search_performers(fixture("search_models.html"))

    assert results[0]["name"] == "JessieMegan"
    assert results[0]["url"] == PERFORMER_URL
    assert results[0]["image"].endswith("/thumbs/848/jessiemegan.jpg?cb=1797575850")


def test_stash_actions(monkeypatch):
    monkeypatch.setattr(cs, "http_text", lambda url, *a, **k: (
        fixture("media_scene.html") if "/media/" in url
        else fixture("porn_scene.html") if "/porn/video/" in url
        else fixture("performer.html") if url == PERFORMER_URL
        else fixture("search_video.html") if "/search/video/" in url
        else fixture("search_porn.html") if "/porn/search/" in url
        else fixture("search_models.html") if "/search/" in url
        else fixture("search_video.html")))

    scene = cs.stash_action("sceneByURL", {"url": MEDIA_URL})
    assert scene["title"] == "FLASH TITS IN PUBLIC"

    results = cs.stash_action(
        "sceneByName", {"name": "FLASH TITS IN PUBLIC"})
    assert isinstance(results, list) and results
    assert results[0]["url"] == MEDIA_URL

    fragment = cs.stash_action(
        "sceneByQueryFragment", {"url": MEDIA_URL, "title": "ignored"})
    assert fragment["title"] == "FLASH TITS IN PUBLIC"

    performer = cs.stash_action("performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "JessieMegan"

    models = cs.stash_action("performerByName", {"name": "JessieMegan"})
    assert models and models[0]["name"] == "JessieMegan"


def test_stash_cli_normalises_urls(monkeypatch, capsys):
    monkeypatch.setattr(cs, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        cs, "http_text", lambda url, *a, **k: fixture("media_scene.html"))
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": MEDIA_URL})))

    assert cs.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["urls"] == [MEDIA_URL]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]
    assert "url" not in result


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(cs, "_proxy_override", None)
    monkeypatch.setenv("CAMSODA_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert cs._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("CAMSODA_PROXY")
    assert cs._proxy() == "http://standard-proxy:3128"


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = ["camsoda.yml", "camsoda_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert "content_hash: " + digest.hexdigest() in manifest
    for name in files:
        assert "- " + name in manifest
