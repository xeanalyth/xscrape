import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "assylum_scraper", ROOT / "assylum_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.assylum.com/session/Lily-Thot/Fleshmap/hard-anal-BDSM-with-spanking-facefucking-and-rimjobs-at-the-Assylum/781"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Fleshmap"
    assert scene["date"] == "2026-10-01"
    assert scene["code"] == "781"
    assert scene["studio"] == {"name": "Assylum"}
    assert scene["image"] == "https://www.assylum.com/faceimages/GIfaceimage21790986207.jpg"
    assert [p["name"] for p in scene["performers"]] == ["Lily Thot"]
    assert "Ass Fucking" in {t["name"] for t in scene["tags"]}
    assert scene["details"].startswith("Beautiful little masochist")


def test_search_fixture(monkeypatch):
    home = '<form id="form"><input type="hidden" name="sid" value="65"><input type="hidden" name="ref" value="1"></form>'
    search = (FIXTURES / "search.html").read_text(encoding="utf-8")
    calls = []
    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return home if "?home" in url else search
    monkeypatch.setattr(module, "get_text", fake_get)
    results = module.search_scenes("fleshmap")
    assert results[0]["urls"][0].endswith("/781")
    assert results[0]["title"] == "Fleshmap"
    assert results[0]["image"] == (
        "https://www.assylum.com/faceimages/faceimage21790986207.jpg")
    assert calls[1][1]["data"].startswith("sid=65")


def test_search_skips_card_without_session_link(monkeypatch):
    home = '<form id="form"><input type="hidden" name="sid" value="65"></form>'
    search = (
        '<div class="item"><a href="/?home">Home</a></div>'
        '<div class="item"><a class="itemimg" href="./session/A/Title/1">'
        '<img data-src="faceimages/lazy.jpg" alt="Title"></a>'
        '<h4><a href="./session/A/Title/1">Title</a></h4></div>'
    )

    def fake_get(url, **kwargs):
        return home if "?home" in url else search

    monkeypatch.setattr(module, "get_text", fake_get)
    results = module.search_scenes("title")
    assert results == [{
        "title": "Title",
        "urls": ["https://www.assylum.com/session/A/Title/1"],
        "image": "https://www.assylum.com/faceimages/lazy.jpg",
    }]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://www.assylum.com/session/Lily-Thot/Fleshmap/781")
    assert not module.is_scene_url("https://example.com/session/x/1")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
