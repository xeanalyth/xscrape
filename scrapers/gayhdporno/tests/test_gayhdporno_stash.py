from pathlib import Path

import pytest

lxml_html = pytest.importorskip("lxml.html")

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return lxml_html.fromstring((FIXTURES / name).read_text(encoding="utf-8"))


def meta(doc, prop):
    values = doc.xpath(f"//meta[@property='{prop}']/@content")
    return values[0] if values else None


def test_scene_metadata_xpaths():
    doc = fixture("scene.html")
    assert doc.xpath(
        "//div[contains(@class, 'fulfilled')]/div[contains(@class, 'footjob')]"
    )[0].text_content().strip() == "Bisex guys cum swapping HD+"
    assert meta(doc, "ya:ovs:upload_date").startswith("2025-04-27")
    assert meta(doc, "og:image").startswith(
        "https://cdn.gayhdporno.com/thumbs_240/")
    assert meta(doc, "video:duration") == "375"
    assert meta(doc, "ya:ovs:content_id") == "157764848"
    assert meta(doc, "og:url").endswith(
        "/videos/bisex-guys-cum-swapping-6438313537373634383438.html")
    assert meta(doc, "video:tag") == "Gay,HD,Cum Swapping,Cum Swap"


def test_search_cards_xpath():
    doc = fixture("search.html")
    cards = doc.xpath(
        "//ul[contains(@class, 'leggings')]/li[contains(@class, 'giovanni')]")
    assert cards
    first = cards[0]
    assert first.xpath(".//div[contains(@class, 'destroy')]")[0].text_content()
    assert first.xpath(".//a[contains(@href, '/videos/')][1]/@href")[0].startswith(
        "/videos/")
    assert first.xpath(".//img/@data-src")[0].startswith("https://")


def test_yaml_declares_expected_actions():
    text = (ROOT / "gayhdporno.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "ya:ovs:upload_date" in text
    assert "video:tag" in text
    assert "sceneSearch" in text
