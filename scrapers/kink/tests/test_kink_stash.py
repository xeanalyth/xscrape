import hashlib
import importlib.util
import json
import re
from pathlib import Path

import yaml
from lxml import etree

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

SPEC = importlib.util.spec_from_file_location(
    "kink_scraper", ROOT / "kink_scraper.py")
kink = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kink)


def load_definition():
    return yaml.safe_load((ROOT / "kink.yml").read_text(encoding="utf-8"))


def text_of(node):
    if isinstance(node, str):
        return node
    return " ".join("".join(node.itertext()).split())


def test_scene_query_fragment_is_supported():
    definition = load_definition()
    assert definition["sceneByQueryFragment"]["action"] == "script"
    assert definition["sceneByFragment"]["action"] == "script"
    assert definition["sceneByName"]["action"] == "script"


def test_kinkmen_and_kinktrans_domains_are_covered():
    definition = load_definition()
    scene_urls = definition["sceneByURL"][0]["url"]
    performer_urls = definition["performerByURL"][0]["url"]
    for domain in ("kinkmen.com", "kinktrans.com"):
        assert any(domain in value for value in scene_urls)
        assert any(domain in value for value in performer_urls)
    assert kink.extract_shoot_id(
        "https://www.kinkmen.com/shoot/108500") == "108500"
    assert kink.extract_shoot_id(
        "https://www.kinktrans.com/shoot/108643") == "108643"


def test_scene_selectors():
    definition = load_definition()
    scene = definition["xPathScrapers"]["sceneScraper"]["scene"]
    doc = etree.HTML((FIXTURES / "scene.html").read_text(encoding="utf-8"))

    assert text_of(doc.xpath(scene["Title"])[0]) == "Test Scene"
    assert doc.xpath(scene["Code"]) == ["12345"]
    assert doc.xpath(scene["URL"]) == ["https://www.kink.com/shoot/12345"]

    script = doc.xpath(scene["Date"]["selector"])[0].text
    data = json.loads(script)
    assert data["uploadDate"][:10] == "2011-05-20"

    assert text_of(
        doc.xpath(scene["Studio"]["Name"]["selector"])[0]
    ) == "Ultimate Surrender"
    assert doc.xpath(scene["Studio"]["URL"]["selector"]) == [
        "/channel/ultimate-surrender"
    ]

    assert [
        text_of(node) for node in doc.xpath(scene["Performers"]["Name"]["selector"])
    ] == ["Chloe Camilla,", "Kiki Koi"]

    assert doc.xpath(scene["Performers"]["URL"]["selector"]) == [
        "/model/22493/Chloe-Camilla",
        "/model/30457/Kiki-Koi",
    ]

    hrefs = doc.xpath(scene["Tags"]["Name"]["selector"])
    tag_map = scene["Tags"]["Name"]["postProcess"][1]["map"]
    tags = []
    for href in hrefs:
        slug = re.sub(r"^.*?/tag/", "", href)
        slug = re.sub(r"\?.*$", "", slug)
        slug = re.sub(r"-(bdsm|kinkmen|kinktrans|trans)$", "", slug)
        tags.append(tag_map.get(slug, slug))
    # Duplicate hrefs are expected; Stash deduplicates tag names.
    assert tags == ["Anal", "Big Tits", "Anal"]


def test_search_selectors():
    definition = load_definition()
    search = definition["xPathScrapers"]["sceneSearch"]
    doc = etree.HTML((FIXTURES / "search.html").read_text(encoding="utf-8"))
    cards = search["common"]["$cards"]
    title_selector = search["scene"]["Title"].replace("$cards", cards)
    url_selector = search["scene"]["URL"]["selector"].replace("$cards", cards)

    assert doc.xpath(title_selector) == [
        "Rebel Without a Cause",
        "More Than Just a Hole",
    ]
    assert doc.xpath(url_selector) == ["/shoot/108615", "/shoot/108487"]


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
