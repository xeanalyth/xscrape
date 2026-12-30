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
    "teendreams_scraper", ROOT / "teendreams_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://teendreams.com/t4/trailers/"
    "Olga-Simakova-takes-on-two-guys.html")
GALLERY_URL = (
    "https://teendreams.com/t4/scenes/"
    "Olga-Simakova-gallery.html")


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Olga Simakova Takes on Two Guys"
    assert scene["urls"] == [SCENE_URL]
    assert scene["details"] == (
        "Olga Simakova takes on two lucky guys in this scene.")
    assert scene["date"] == "2024-01-12"
    assert scene["image"] == (
        "https://teendreams.com/t4/trailers/"
        "Olga-Simakova-takes-on-two-guys-full.jpg")
    assert scene["studio"] == {"name": "Teen Dreams"}
    assert [p["name"] for p in scene["performers"]] == [
        "Olga Simakova", "Guest Star"]
    assert scene["tags"] == [
        {"name": "Blonde"}, {"name": "Threesome"}]


def test_parse_gallery_fixture():
    gallery = module.parse_gallery(
        (FIXTURES / "gallery.html").read_text(encoding="utf-8"), GALLERY_URL)
    assert gallery["title"] == "Olga Simakova Photo Gallery"
    assert gallery["urls"] == [GALLERY_URL]
    assert gallery["date"] == "2024-01-15"
    assert gallery["details"] == "A photo gallery featuring Olga Simakova."
    assert gallery["studio"] == {"name": "Teen Dreams"}
    assert [p["name"] for p in gallery["performers"]] == ["Olga Simakova"]
    assert gallery["tags"] == [{"name": "Blonde"}, {"name": "Solo"}]
    assert "image" not in gallery


def test_scene_tags_fall_back_to_content_details():
    markup = """
    <html><head>
    <link rel="canonical"
      href="https://teendreams.com/t4/trailers/Olga-takes-on-two-guys.html" />
    <meta property="og:title" content="Olga takes on two guys" />
    </head><body>
    <ul class="content-details">
      <li>Location <b>European</b></li>
      <li>Hair Color <b>Blonde</b></li>
      <li>Tits Size <b>Medium</b></li>
    </ul>
    </body></html>
    """
    scene = module.parse_scene(
        markup,
        "https://teendreams.com/t4/trailers/Olga-takes-on-two-guys.html")
    assert {tag["name"] for tag in scene["tags"]} == {
        "European", "Blonde", "Medium Tits"}


def test_verify_page_is_ignored():
    markup = """
    <html><head><base href="https://teendreams.com/verify/" />
    <link rel="canonical" href="https://teendreams.com/verify/" />
    <meta property="og:title" content="Elevated X, Inc. CMS Demo" /></head>
    <body></body></html>
    """
    assert module.parse_scene(markup, SCENE_URL) == {}
    assert module.parse_gallery(markup, GALLERY_URL) == {}


def test_routing_and_fragments(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://teen-depot.com/t4/trailers/foo.html")
    assert module.is_gallery_url(GALLERY_URL)
    assert not module.is_scene_url("https://teendreams.com/t4/trailers/")
    assert not module.is_scene_url("https://teendreams.com/verify/")
    assert not module.is_gallery_url("https://example.com/t4/scenes/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.gallery_fragment({"url": "https://example.com/x"}) == {}
    monkeypatch.setattr(module, "fetch_scene", lambda url: {"title": "S"})
    monkeypatch.setattr(module, "fetch_gallery", lambda url: {"title": "G"})
    assert module.scene_fragment({"url": SCENE_URL}) == {"title": "S"}
    assert module.gallery_fragment({"url": GALLERY_URL}) == {"title": "G"}


def test_cli_gallery_by_url(monkeypatch, capsys):
    markup = (FIXTURES / "gallery.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda url, **kw: markup)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": GALLERY_URL})))
    assert module.main(["--stash", "galleryByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "Olga Simakova Photo Gallery"
    assert result["urls"] == [GALLERY_URL]
