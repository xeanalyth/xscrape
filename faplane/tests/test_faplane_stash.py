import json
from pathlib import Path

import pytest

lxml_html = pytest.importorskip("lxml.html")

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return lxml_html.fromstring((FIXTURES / name).read_text(encoding="utf-8"))


def test_scene_metadata_xpaths():
    doc = fixture("scene.html")
    assert doc.xpath("//h1")[0].text_content().strip() == (
        "Skinny teenager fucks like a champ")

    canonical = doc.xpath("//link[@rel='canonical']/@href")[0]
    assert canonical == (
        "https://faplane.com/video/142648/"
        "skinny-teenager-fucks-like-a-champ-5b544da4/")

    raw = doc.xpath(
        "//script[@type='application/ld+json' and "
        "contains(text(), '\"VideoObject\"')]")[0].text
    video = json.loads(raw)
    assert video["name"] == "Skinny teenager fucks like a champ"
    assert video["duration"] == "PT480S"
    assert video["uploadDate"].startswith("2026-10-29")
    assert video["thumbnailUrl"][0].endswith("/poster.jpg")
    assert video["contentUrl"].endswith("/source.mp4")

    tags = doc.xpath("//a[starts-with(@href, '/category/')]")
    assert [tag.text_content().strip() for tag in tags] == [
        "Teen", "Blonde", "Petite", "Skinny"]


def test_search_cards_xpath():
    doc = fixture("search.html")
    cards = doc.xpath("//a[starts-with(@href, '/video/')][.//img]")
    assert len(cards) == 2
    first = cards[0]
    assert first.xpath("@href")[0] == (
        "/video/4936/rachel-and-skyla-share-some-office-cock-hot/")
    assert first.xpath(".//img/@alt")[0] == (
        "Rachel and Skyla share some office cock - Hot")
    assert first.xpath(".//img/@src")[0].startswith(
        "https://b.trueamateurporn.org/")


def test_yaml_declares_expected_actions():
    text = (ROOT / "faplane.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "application/ld+json" in text
    assert "sceneSearch" in text
    assert "faplane.com/search?q={}" in text
