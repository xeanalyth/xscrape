import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "boyfun_scraper", ROOT / "boyfun_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.boyfun.com/video/taking-leo-s-load-16131.html"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Taking Leo's Load"
    assert scene["urls"] == [url]
    assert scene["image"] == (
        "https://media.boyfun.com/thumbs_pg/018000/016131-feat_lg.jpg")
    assert scene["date"] == "2026-12-29"
    assert scene["details"].startswith("Cute BoyFun twink Leo Palmer")
    assert scene["performers"] == [
        {
            "name": "Leo Palmer",
            "urls": [
                "https://www.boyfun.com/models/leo-palmer-3498.html"],
        },
        {
            "name": "Petter Blare",
            "urls": [
                "https://www.boyfun.com/models/petter-blare-3457.html"],
        },
    ]
    assert scene["studio"] == {"name": "BoyFun"}


def test_parse_performer_fixture():
    url = "https://www.boyfun.com/models/leo-palmer-3498.html"
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"), url)
    assert performer["name"] == "Leo Palmer"
    assert performer["urls"] == [url]
    assert performer["image"] == (
        "https://media.boyfun.com/models/004000/003498.jpg")
    assert performer["height"] == "185"
    assert performer["weight"] == "60"
    assert performer["penis_length"] == "23"
    assert performer["circumcised"] == "Uncut"


def test_parse_performer_labels_and_jawked_studio():
    performer_markup = """
    <html><body><section class="model-section">
      <div class="model-thumb"><img src="https://media.jawked.com/models/a.jpg" alt="Test Model"></div>
      <ul class="model-table">
        <li><span class="label">Nationality: </span><span class="value">Spanish</span></li>
        <li><span class="label">Height: </span><span class="value">175 cm / 5'9</span></li>
        <li><span class="label">Weight: </span><span class="value">68 kg / 150 lbs</span></li>
        <li><span class="label">Dick Size: </span><span class="value">7.5 in</span></li>
        <li><span class="label">Cut/Uncut: </span><span class="value">Cut</span></li>
        <li><span class="label">Role: </span><span class="value">top</span></li>
      </ul>
    </section></body></html>
    """
    performer = module.parse_performer(
        performer_markup, "https://www.jawked.com/models/test-model-1.html")
    assert performer["country"] == "Spanish"
    assert performer["height"] == "175"
    assert performer["weight"] == "68"
    assert performer["penis_length"] == "19"
    assert performer["circumcised"] == "Cut"
    assert performer["tags"] == [{"name": "Top"}]


def test_age_gate_cookie_and_browser_ua_headers(monkeypatch):
    assert module.PAGE_HEADERS["Cookie"] == "warningHidden=hide"
    assert "User-Agent" not in module.PAGE_HEADERS
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    url = "https://www.boyfun.com/video/taking-leo-s-load-16131.html"
    scene = module.fetch_scene(url)
    assert scene["title"] == "Taking Leo's Load"
    assert calls[0][1]["site"] == "boyfun"
    assert calls[0][1]["headers"] == {"Cookie": "warningHidden=hide"}


def test_performer_cookie_and_fragment_fetch(monkeypatch):
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return (FIXTURES / "performer.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    url = "https://www.boyfun.com/models/leo-palmer-3498.html"
    performer = module.performer_fragment({"url": url})
    assert performer["name"] == "Leo Palmer"
    assert calls[0][1]["headers"] == {"Cookie": "warningHidden=hide"}
    assert module.scene_fragment({"title": ""}) == {}
    assert module.performer_fragment({"name": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/video/x"}) == {}


def test_routing():
    assert module.is_scene_url(
        "https://www.boyfun.com/video/taking-leo-s-load-16131.html")
    assert module.is_scene_url(
        "https://jawked.com/video/some-scene-10.html")
    assert not module.is_scene_url("https://www.boyfun.com/videos/")
    assert not module.is_scene_url("https://example.com/video/x.html")
    assert module.is_performer_url(
        "https://www.boyfun.com/models/leo-palmer-3498.html")
    assert module.is_performer_url(
        "https://jawked.com/model/test-model-1.html")
    assert not module.is_performer_url("https://www.boyfun.com/models/")
    assert not module.is_performer_url(
        "https://www.boyfun.com/video/taking-leo-s-load-16131.html")


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "boyfun.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment",
                   "performerByURL", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "boyfun_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()
