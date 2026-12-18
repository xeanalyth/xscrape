"""Tests for the BangUSA HTML fallback in the Aylo family."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import aylo_api
import aylo_bangusa


SCENE_HTML = """
<html><head>
<link rel="canonical"
      href="https://bangusa.com/example-site/example-scene_bmf1/">
<meta property="og:title" content="Example Scene - Jane Doe - Example Site">
<meta property="og:image" content="https://bangusa.com/example-site/shoots/bmf1/mashup.jpg">
</head><body>
<div class="h1Title"><h1>Example Scene</h1></div>
<a href="/example-site/" class="epSiteLink">Example Site</a>
<div class="epDataSpacer">
  cast:&nbsp;
  <div class="castLineItem">
    <a href="/girls/7/jane-doe">Jane Doe</a>
  </div>
</div>
<div class="epCommentContainer">
  <div class="epMainImageContainer"><img src="https://bangusa.com/poster.jpg"></div>
  <div class="epDataSpacer">A scene description with <a href="/girls/7/jane-doe">Jane Doe</a>.</div>
</div>
<div class="related"><div class="castLineItem"><a href="/girls/8/other">Other</a></div></div>
</body></html>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://bangusa.com/girls/7/jane-doe">
<meta property="og:title" content="Jane Doe on BangBros">
<meta property="og:image" content="https://bangusa.com/girls/pornstars/7-jane-doe.jpg">
</head><body>
<h1><span>Jane Doe</span> Bangbros videos</h1>
<div style="display:flex">
  <div>Tags:&nbsp;</div>
  <div><a href="/girls/blonde">blonde</a></div>
  <div><a href="/girls/amateur">amateur</a></div>
</div>
</body></html>
"""


def test_parse_scene_extracts_promo_metadata():
    scene = aylo_bangusa.parse_scene(
        SCENE_HTML,
        "https://bangusa.com/example-site/example-scene_bmf1/")
    assert scene["title"] == "Example Scene"
    assert scene["code"] == "bmf1"
    assert scene["studio"] == {
        "name": "Example Site",
        "parent": {"name": "BangBros"},
    }
    assert scene["performers"] == [{
        "name": "Jane Doe",
        "urls": ["https://bangusa.com/girls/7/jane-doe"],
    }]
    assert scene["details"] == (
        "A scene description with Jane Doe.")
    assert scene["image"] == (
        "https://bangusa.com/example-site/shoots/bmf1/mashup.jpg")
    assert scene["urls"] == [
        "https://bangusa.com/example-site/example-scene_bmf1/"]


def test_parse_performer_extracts_name_image_and_tags():
    performer = aylo_bangusa.parse_performer(
        PERFORMER_HTML, "https://bangusa.com/girls/7/jane-doe")
    assert performer["name"] == "Jane Doe"
    assert performer["gender"] == "Female"
    assert performer["image"] == (
        "https://bangusa.com/girls/pornstars/7-jane-doe.jpg")
    assert [tag["name"] for tag in performer["tags"]] == [
        "blonde", "amateur"]


def test_url_classification():
    assert aylo_bangusa.is_scene_url(
        "https://bangusa.com/example-site/example-scene_bmf1/")
    assert not aylo_bangusa.is_scene_url(
        "https://bangusa.com/girls/7/jane-doe")
    assert aylo_bangusa.is_performer_url(
        "https://bangusa.com/girls/7/jane-doe")
    assert not aylo_bangusa.is_bangusa_url(
        "https://bangbros.com/video/1/example")


def test_aylo_dispatch_uses_bangusa_fallback(monkeypatch):
    monkeypatch.setattr(
        aylo_bangusa, "_fetch", lambda url, site_key: SCENE_HTML)
    scene = aylo_api.scene_from_url(
        "https://bangusa.com/example-site/example-scene_bmf1/",
        site_key="bangbros")
    assert scene["title"] == "Example Scene"
    assert scene["studio"]["name"] == "Example Site"

    monkeypatch.setattr(
        aylo_bangusa, "_fetch", lambda url, site_key: PERFORMER_HTML)
    performer = aylo_api.performer_from_url(
        "https://bangusa.com/girls/7/jane-doe", site_key="bangbros")
    assert performer["name"] == "Jane Doe"


def test_fragment_urls_accept_bangusa_and_skip_tokens(monkeypatch):
    monkeypatch.setattr(aylo_bangusa, "_fetch",
                        lambda url, site_key: SCENE_HTML)
    scene = aylo_api.scene_from_fragment(
        {"urls": ["https://bangusa.com/example-site/example-scene_bmf1/"]},
        search_domains=["bangbros"],
        url_domains=["bangbros", "bangusa"],
        site_key="bangbros",
    )
    assert scene["code"] == "bmf1"
