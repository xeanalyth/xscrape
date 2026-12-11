import hashlib
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location(
    "kink_scraper", ROOT / "kink_scraper.py")
kink = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kink)

PERFORMER = """
<html><body>
<h1>Jane Doe BDSM</h1>
<a href="https://twitter.com/janedoe">twitter</a>
<div class="kink-slider-images"><img data-src="https://cdn.example/jane.jpg"></div>
<span>Tags</span>
<a href="/tag/tattoo"><span>Tattoo</span></a>
<a href="/tag/fake"><span>Fake Boobs</span></a>
<a href="/tag/blonde"><span>Blonde</span></a>
<a href="/tag/white"><span>White</span></a>
<a href="/tag/pierced"><span>Pierced</span></a>
<a href="/tag/uncut"><span>Uncircumcised</span></a>
<span id="bioDescription">Bio line one. Bio line two.</span>
<script>KinkyTracking.all = {"modelGender":"woman"}; multiSite: 'kink.com';</script>
<button data-id="123"></button>
</body></html>
"""

PERFORMER_SEARCH = """
<html><body>
<div class="swimlane"><a href="/model/999/Ignored"><img alt="Ignored"></a></div>
<a href="/model/123/Jane-Doe"><img alt="Jane Doe BDSM"></a>
<a href="/model/456/Sam-Roe"><img alt="Sam Roe"></a>
</body></html>
"""


def test_scene_and_performer_actions_are_scripts():
    text = (ROOT / "kink.yml").read_text(encoding="utf-8")
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "xPathScrapers" not in text
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert f"{action}:" in text


def test_kinkmen_and_kinktrans_domains_are_covered():
    text = (ROOT / "kink.yml").read_text(encoding="utf-8")
    for domain in ("kinkmen.com", "kinktrans.com"):
        assert domain in text
    assert kink.extract_shoot_id(
        "https://www.kinkmen.com/shoot/108500") == "108500"
    assert kink.extract_shoot_id(
        "https://www.kinktrans.com/shoot/108643") == "108643"


def test_script_extracts_shoot_ids():
    assert kink.extract_shoot_id("https://www.kink.com/shoot/108615") == "108615"
    assert kink.extract_shoot_id("108615") == "108615"
    assert kink.extract_shoot_id("108615_scene.mp4") == "108615"
    assert kink.extract_shoot_id("My Scene (108615).mp4") == "108615"
    assert kink.extract_shoot_id("My Scene.mp4") is None
    assert kink.extract_shoot_id("18 Year Old Amateur.mp4") is None


def test_script_parses_scene():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = kink.parse_scene(markup)

    assert scene["title"] == "Test Scene"
    assert scene["code"] == "12345"
    assert scene["date"] == "2011-05-20"
    assert scene["duration"] == 1842
    assert scene["studio"] == {
        "name": "Ultimate Surrender",
        "url": "https://www.kink.com/channel/ultimate-surrender",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Chloe Camilla",
        "Kiki Koi",
    ]
    assert [tag["name"] for tag in scene["tags"]] == ["Anal", "Big Tits"]


def test_script_parses_search_results():
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    results = kink.parse_search_results(markup)

    assert results == [
        {
            "title": "Rebel Without a Cause",
            "url": "https://www.kink.com/shoot/108615",
        },
        {
            "title": "More Than Just a Hole",
            "url": "https://www.kink.com/shoot/108487",
        },
    ]


def test_script_parses_performer():
    performer = kink.parse_performer(PERFORMER)
    assert performer["name"] == "Jane Doe"
    assert performer["twitter"] == "https://twitter.com/janedoe"
    assert performer["image"] == "https://cdn.example/jane.jpg"
    assert performer["gender"] == "Female"
    assert performer["tattoos"] == "Yes"
    assert performer["piercings"] == "Pierced"
    assert performer["fake_tits"] == "Yes"
    assert performer["hair_color"] == "Blonde"
    assert performer["ethnicity"] == "White"
    assert performer["circumcised"] == "Uncut"
    assert performer["details"] == "Bio line one. Bio line two."
    assert performer["urls"] == ["https://kink.com/model/123"]
    assert "Tattoo" in [tag["name"] for tag in performer["tags"]]


def test_script_parses_performer_search():
    results = kink.parse_performer_search(PERFORMER_SEARCH)
    assert results == [
        {"name": "Jane Doe", "url": "https://www.kink.com/model/123/Jane-Doe"},
        {"name": "Sam Roe", "url": "https://www.kink.com/model/456/Sam-Roe"},
    ]


def test_script_fragment_with_id_fetches_scene(monkeypatch):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(kink, "http_text", lambda url, proxy=None: markup)

    scene = kink.stash_action(
        "sceneByQueryFragment",
        {"title": "Some downloader title (12345).mp4"},
    )
    assert scene["code"] == "12345"
    assert scene["date"] == "2011-05-20"


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["kink.yml", "kink_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
