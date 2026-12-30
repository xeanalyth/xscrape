import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "x-artcom_scraper", ROOT / "x-artcom_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "x-artcom.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment",
                   "galleryByURL", "galleryByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "x-artcom_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_url_routing_and_member_canonicalisation():
    module = _load_scraper()
    assert module.is_scene_url(
        "https://www.x-art.com/videos/a-horny-christmas-surprise")
    assert module.normalise_scene_url(
        "https://www.x-art.com/members/videos/a-horny-christmas-surprise/"
    ) == "https://www.x-art.com/videos/a-horny-christmas-surprise"
    assert module.is_gallery_url(
        "https://www.x-art.com/galleries/new-years-resolution")
    assert not module.is_scene_url("https://www.x-art.com/videos/")
    assert not module.is_gallery_url("https://www.x-art.com/galleries/")
    assert not module.is_scene_url("https://example.test/videos/x")


def test_parse_scene():
    module = _load_scraper()
    result = module.parse_scene(
        _fixture("scene.html"),
        "https://www.x-art.com/videos/a-horny-christmas-surprise",
    )
    assert result["title"] == "A Horny, Christmas Surprise"
    assert result["date"] == "2026-12-24"
    assert result["studio"] == {"name": "X-Art"}
    assert [p["name"] for p in result["performers"]] == ["Lula", "Sydney"]
    assert result["performers"][0]["urls"] == [
        "https://www.x-art.com/models/lula-"]
    assert result["image"] == (
        "https://www.x-art.com/videos/a-horny-christmas-surprise/"
        "a-horny-christmas-surprise-01-lrg.jpg")
    assert result["urls"] == [
        "https://www.x-art.com/videos/a-horny-christmas-surprise"]
    assert "Christmas cheer" in result["details"]


def test_parse_gallery_has_urls_and_single_title():
    module = _load_scraper()
    result = module.parse_gallery(
        _fixture("gallery.html"),
        "https://www.x-art.com/galleries/new-years-resolution",
    )
    assert result["title"] == "New Years Resolution"
    assert result["date"] == "2026-12-29"
    assert result["studio"] == {"name": "X-Art"}
    assert [p["name"] for p in result["performers"]] == [
        "Cyan Dragon", "Nata Ocean"]
    assert result["urls"] == [
        "https://www.x-art.com/galleries/new-years-resolution"]
    assert result["image"].startswith("https://www.x-art.com/galleries/")
    assert "New Years Resolution" in result["details"]


def test_scene_and_gallery_tags_are_extracted():
    module = _load_scraper()
    markup = """<html><head>
      <meta name="keywords" content="x-art, erotica, holiday, lesbian">
      <link rel="canonical" href="https://www.x-art.com">
      </head><body>
      <div class="vid-title"><h1>Example</h1></div>
      <div class="columns info">
        <p>Description text</p>
        <h2>Dec 24, 2026</h2>
        <h2><span>featuring</span> <a href="/models/a">A</a></h2>
        <a href="/videos/tag/celebration/">Celebration</a>
      </div></body></html>"""
    scene = module.parse_scene(
        markup, "https://www.x-art.com/videos/example")
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Celebration", "Holiday", "Lesbian"]
    assert scene["urls"] == ["https://www.x-art.com/videos/example"]
    gallery = module.parse_gallery(
        markup.replace("vid-title", "info-wrapper"),
        "https://www.x-art.com/galleries/example")
    assert gallery["urls"] == [
        "https://www.x-art.com/galleries/example"]


def test_parse_catalog_results():
    module = _load_scraper()
    data = json.loads(_fixture("catalog.json"))
    videos = module.parse_catalog_results(data, kind="video")
    assert [card["title"] for card in videos] == [
        "Christmas Cutie", "Christmas Vacation",
        "A Horny, Christmas Surprise"]
    assert videos[0]["urls"] == [
        "https://www.x-art.com/videos/christmas-cutie"]


def test_fetch_and_fragments_route_without_network(monkeypatch):
    module = _load_scraper()
    assert module.fetch_scene("https://example.test/videos/x") == {}
    assert module.fetch_gallery("https://example.test/galleries/x") == {}
    assert module.scene_fragment({"title": ""}) == {}
    assert module.gallery_fragment({"title": ""}) == {}

    seen = {}

    def fake_get_text(url, **kwargs):
        seen["url"] = url
        seen["site"] = kwargs.get("site")
        return _fixture("scene.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    result = module.fetch_scene(
        "https://www.x-art.com/members/videos/a-horny-christmas-surprise")
    assert result["title"] == "A Horny, Christmas Surprise"
    assert seen == {
        "url": "https://www.x-art.com/videos/a-horny-christmas-surprise",
        "site": "x-artcom",
    }

    monkeypatch.setattr(
        module, "search_catalog",
        lambda query, kind: module.parse_catalog_results(
            json.loads(_fixture("catalog.json")), kind=kind))
    monkeypatch.setattr(
        module, "fetch_scene",
        lambda url: {"title": "A Horny, Christmas Surprise", "urls": [url]})
    scene = module.scene_fragment({"title": "A Horny, Christmas Surprise"})
    assert scene["title"] == "A Horny, Christmas Surprise"


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()
