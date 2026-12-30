import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "baberotica_scraper", ROOT / "baberotica_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://baberotica.com/alice-xo-03/"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Alice Xo Looks Amazing Masturbating Outdoors"
    assert scene["urls"] == [url]
    assert scene["date"] == "2026-06-17"
    assert scene["details"].startswith("There’s something about natural light")
    assert scene["image"] == (
        "https://static.baberotica.com/cache/1280x720/content/videos/"
        "Alice_Xo/03/big.jpg")
    assert scene["studio"] == {"name": "Baberotica"}
    assert scene["performers"] == [{
        "name": "Alice Xo",
        "urls": ["https://baberotica.com/model/alice-xo/"],
    }]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert "4K" in tag_names
    assert "Outdoor" in tag_names


def test_parse_performer_fixture():
    url = "https://baberotica.com/model/alice-xo/"
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"), url)
    assert performer["name"] == "Alice Xo"
    assert performer["urls"] == [url]
    assert performer["gender"] == "Female"
    assert performer["country"] == "Russian Federation"
    assert performer["height"] == "178"
    assert performer["weight"] == "54"
    assert performer["hair_color"] == "Brown"
    assert performer["details"].startswith("Forest hikes end with Alice Xo")


def test_parse_performer_extra_profile_fields():
    markup = """
    <html><body>
      <div class="mhead">
        <h1>Test Performer</h1>
        <dl class="profile">
          <dt>Japanese name</dt><dd>テスト</dd>
          <dt>Measurements</dt><dd>B84 W60 H88-C</dd>
          <dt>Hair</dt><dd>Black</dd>
        </dl>
      </div>
      <div class="pic"><img src="/cache/300x400/70/content/model.jpg"></div>
    </body></html>
    """
    url = "https://baberotica.com/model/test-performer/"
    performer = module.parse_performer(markup, url)
    assert performer["aliases"] == "テスト"
    assert performer["measurements"] == "84C-60-88"
    assert performer["hair_color"] == "Black"
    assert performer["images"] == [
        "https://baberotica.com/cache/1280x720/content/model.jpg"]


def test_routing_and_alternate_hosts():
    assert module.is_scene_url("https://baberotica.com/alice-xo-03/")
    assert module.is_scene_url("https://avidolz.com/some-scene/")
    assert not module.is_scene_url("https://baberotica.com/")
    assert not module.is_scene_url("https://baberotica.com/model/alice-xo/")
    assert not module.is_scene_url("https://example.com/alice-xo-03/")
    assert module.is_performer_url("https://baberotica.com/model/alice-xo/")
    assert not module.is_performer_url("https://baberotica.com/alice-xo-03/")
    assert not module.is_performer_url("https://baberotica.com/models/")


def test_fragments_fetch_through_site_and_return_empty_on_miss(monkeypatch):
    assert module.scene_fragment({"title": ""}) == {}
    assert module.performer_fragment({"name": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["url"] = url
        calls["site"] = kwargs.get("site")
        return (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.scene_fragment({"url": "https://baberotica.com/alice-xo-03/"})
    assert scene["title"].startswith("Alice Xo")
    assert calls == {"url": "https://baberotica.com/alice-xo-03/",
                     "site": "baberotica"}


def test_manifest_and_yaml_actions():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "baberotica.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment",
                   "performerByURL", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_standalone_implementation_and_no_ytdlp_extractor():
    source = (ROOT / "baberotica_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
        "https://example.test/x"
    ]
    assert not (ROOT / "yt_dlp_plugins").exists()
