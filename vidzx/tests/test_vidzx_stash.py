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
        "Submissive girlfriend punished by two black men")

    canonical = doc.xpath("//link[@rel='canonical']/@href")[0]
    assert canonical == (
        "https://vidzx.org/video/136987/"
        "submissive-girlfriend-punished-by-two-black-men-682aeddb/")

    raw = doc.xpath(
        "//script[@type='application/ld+json' and "
        "contains(text(), '\"VideoObject\"')]")[0].text
    video = json.loads(raw)
    assert video["name"] == "Submissive girlfriend punished by two black men"
    assert video["duration"] == "PT706S"
    assert video["uploadDate"].startswith("2026-10-08")
    assert video["thumbnailUrl"][0].endswith("/poster.jpg")
    assert video["contentUrl"].endswith("/source.mp4")

    tags = doc.xpath("//a[starts-with(@href, '/category/')]")
    assert [tag.text_content().strip() for tag in tags] == [
        "Teens 18+", "Group", "Facial", "Interracial", "HD"]


def test_search_cards_xpath():
    doc = fixture("search.html")
    cards = doc.xpath("//a[starts-with(@href, '/video/')][.//img]")
    assert len(cards) == 2
    first = cards[0]
    assert first.xpath("@href")[0] == (
        "/video/7546/black-gf-schwarze-mochte-eine-sextape-drehen/")
    assert first.xpath(".//img/@alt")[0] == (
        "Black GF - Schwarze möchte eine Sextape drehen")
    assert first.xpath(".//img/@src")[0].startswith(
        "https://a.trueamateurporn.org/")


def test_yaml_declares_expected_actions():
    text = (ROOT / "vidzx.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "application/ld+json" in text
    assert "sceneSearch" in text
    assert "vidzx.org/search?q={}" in text
