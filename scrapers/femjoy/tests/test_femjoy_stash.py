import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
_spec = importlib.util.spec_from_file_location(
    "femjoy_scraper", ROOT / "femjoy_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://femjoy.com/post/13784"
CANONICAL_URL = "https://fj_helenbajenova.femjoy.com/post/details/13784"


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "femjoy.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment", "galleryByURL",
                   "galleryByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(markup, SCENE_URL)
    assert scene["title"] == "Magnificence"
    assert scene["urls"] == [CANONICAL_URL]
    assert scene["studio"] == {"name": "Femjoy"}
    assert scene["date"] == "2026-12-29"
    assert scene["director"] == "Helen Bajenova"
    assert scene["performers"] == [{"name": "Lesly Clap"}]
    assert scene["details"] == "A sunlit photoset in the countryside."
    assert scene["image"].startswith(
        "https://c761afdd6a.mjedge.net/hw/assets/studios/helenbajenova/")
    assert {tag["name"] for tag in scene["tags"]} == {"Blonde", "Outdoor"}


def test_parse_gallery_keeps_urls_and_tags():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    gallery = module.parse_gallery(markup, SCENE_URL)
    assert gallery["title"] == "Magnificence"
    assert gallery["urls"] == [CANONICAL_URL]
    assert gallery["tags"] == [{"name": "Blonde"}, {"name": "Outdoor"}]
    assert "director" not in gallery


def test_search_parsing(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("kitchen")
    assert results == [{
        "title": "Kitchen Fever",
        "urls": ["https://femjoy.com/post/13266"],
        "image": (
            "https://c761afdd6a.mjedge.net/hw/assets/studios/davemenich/"
            "videos/11122025170133/e1ca622cf22b3dea5594bcdba7053a20.jpeg"),
        "date": "2026-12-26",
    }]
    assert "s=kitchen" in calls[0][0]
    assert calls[0][1]["site"] == "femjoy"


def test_routing_and_fragment_misses():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(CANONICAL_URL)
    assert module.is_gallery_url(SCENE_URL)
    assert not module.is_scene_url("https://www.femjoy.com/videos")
    assert not module.is_scene_url("https://example.com/post/1")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.gallery_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_fragment_fetches_best_search_result(monkeypatch, capsys):
    search_markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    scene_markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if "/videos" in url:
            return search_markup
        return scene_markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.scene_fragment({"title": "Kitchen Fever"})
    assert scene["title"] == "Magnificence"
    assert scene["urls"] == [CANONICAL_URL]

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "galleryByURL"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["urls"] == [CANONICAL_URL]
    assert data["tags"] == [{"name": "Blonde"}, {"name": "Outdoor"}]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()
