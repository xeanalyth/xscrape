import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "mynakeddolls_scraper", ROOT / "mynakeddolls_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://mndmag.com/updates/taisiya-in-curves-that-captivate-hearts/")
PORTFOLIO_URL = "https://mndmag.com/portfolio/taisiya/"


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Taisiya in Curves that Captivate Hearts"
    assert scene["urls"] == [SCENE_URL]
    assert scene["studio"] == {"name": "My Naked Dolls"}
    assert [p["name"] for p in scene["performers"]] == ["Taisiya"]
    assert scene["performers"][0]["urls"] == [PORTFOLIO_URL]
    assert {tag["name"] for tag in scene["tags"]} == {
        "Absolutely Natural", "Beautiful Breasts"}
    assert scene["image"].endswith(
        "Taisiya-in-Curves-that-Captivate-Hearts_Cover-L_212803.jpg")


def test_parse_gallery_fixture_has_urls_and_no_image():
    gallery = module.parse_gallery(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert gallery["urls"] == [SCENE_URL]
    assert gallery["title"] == "Taisiya in Curves that Captivate Hearts"
    assert "image" not in gallery


def test_portfolio_date_lookup():
    markup = (FIXTURES / "portfolio.html").read_text(encoding="utf-8")
    assert module.parse_portfolio_date(markup, SCENE_URL) == "2026-12-12"
    assert module.parse_portfolio_date(
        markup, "https://mndmag.com/updates/not-there/") == ""


def test_fetch_scene_enriches_date_from_portfolio(monkeypatch):
    scene_html = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    portfolio_html = (FIXTURES / "portfolio.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if url == PORTFOLIO_URL:
            return portfolio_html
        if url == SCENE_URL:
            return scene_html
        raise AssertionError(url)

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["date"] == "2026-12-12"
    gallery = module.fetch_gallery(SCENE_URL)
    assert gallery["date"] == "2026-12-12"
    assert "image" not in gallery


def test_routing_and_fragment_misses(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://mynakeddolls.com/updates/zelta-in-morning-cock-tease/")
    assert module.is_gallery_url(SCENE_URL)
    assert not module.is_scene_url("https://mndmag.com/updates/")
    assert not module.is_scene_url("https://example.com/updates/foo/")
    assert module.scene_fragment({"url": "https://example.com/updates/foo/"}) == {}
    assert module.gallery_fragment({"title": "no url"}) == {}
    monkeypatch.setattr(module, "fetch_scene", lambda url: {"title": "T"})
    assert module.scene_fragment({"url": SCENE_URL}) == {"title": "T"}


def test_cli_scene_by_url(monkeypatch, capsys):
    scene_html = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda url, **kw: scene_html)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByURL"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["title"] == "Taisiya in Curves that Captivate Hearts"
    assert payload["urls"] == [SCENE_URL]
