import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "tnaflix.py")
SPEC = importlib.util.spec_from_file_location("tnaflix_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


@pytest.mark.parametrize("url, expected", [
    (
        "https://www.tnaflix.com/hd-videos/"
        "NEBRASKACOEDS-pulling-a-train-on-that-hoe/video1040018",
        {"display_id": "NEBRASKACOEDS-pulling-a-train-on-that-hoe",
         "id": "1040018"},
    ),
    (
        "http://www.tnaflix.com/porn-stars/"
        "Carmella-Decesare-striptease/video553878",
        {"display_id": "Carmella-Decesare-striptease", "id": "553878"},
    ),
    (
        "https://www.tnaflix.com/teen-porn/Educational-xxx-video/video6538",
        {"display_id": "Educational-xxx-video", "id": "6538"},
    ),
    (
        "https://tnaflix.com/amateur-porn/bunzHD-Ms.Donk/video358632",
        {"display_id": "bunzHD-Ms.Donk", "id": "358632"},
    ),
    (
        "https://player.tnaflix.com/video/6538",
        {"embed_id": "6538"},
    ),
])
def test_valid_urls(url, expected):
    match = re.match(plugin.TNAFlixIE._VALID_URL, url)
    assert match, url
    for key, value in expected.items():
        assert match.group(key) == value


@pytest.mark.parametrize("url", [
    "https://www.tnaflix.com/",
    "https://www.tnaflix.com/hd-videos/",
    "https://www.tnaflix.com/hd-videos/slug/video",
    "https://www.empflix.com/amateur-porn/slug/video33051",
    "https://player.empflix.com/video/33051",
    "https://www.tnaflix.example.com/hd-videos/slug/video1040018",
])
def test_invalid_urls(url):
    assert not re.match(plugin.TNAFlixIE._VALID_URL, url)


def test_thumbnail_urls():
    xml = """
    <config>
      <timeline>
        <imagePattern>https://cdn.example/thumb#.jpg</imagePattern>
        <imageFirst>1</imageFirst>
        <imageLast>3</imageLast>
        <imageWidth>160</imageWidth>
        <imageHeight>90</imageHeight>
      </timeline>
    </config>
    """
    thumbs = plugin._thumbnail_urls(ET.fromstring(xml))
    assert thumbs == [
        {"url": "https://cdn.example/thumb1.jpg", "width": 160, "height": 90},
        {"url": "https://cdn.example/thumb2.jpg", "width": 160, "height": 90},
        {"url": "https://cdn.example/thumb3.jpg", "width": 160, "height": 90},
    ]


@pytest.mark.parametrize("xml", [
    "<config/>",
    "<config><timeline><imageFirst>1</imageFirst></timeline></config>",
    (
        "<config><timeline><imagePattern>https://x/#.jpg</imagePattern>"
        "<imageFirst>3</imageFirst><imageLast>1</imageLast></timeline></config>"
    ),
    (
        "<config><timeline><imagePattern>https://x/#.jpg</imagePattern>"
        "<imageFirst>x</imageFirst><imageLast>2</imageLast></timeline></config>"
    ),
])
def test_thumbnail_urls_empty(xml):
    assert plugin._thumbnail_urls(ET.fromstring(xml)) == []


def test_config_url_flashvars():
    webpage = r'flashvars.config = escape("https://cdn.example/abc.fid");'
    cfg_url, query = plugin._config_url(webpage, {}, "tnaflix", "1040018")
    assert cfg_url == "https://cdn.example/abc.fid"
    assert query == {}


def test_config_url_hidden_input():
    webpage = '<input type="hidden" name="config" value="//cdn.example/abc.fid" />'
    cfg_url, _ = plugin._config_url(webpage, {}, "tnaflix", "1")
    assert cfg_url == "//cdn.example/abc.fid"


def test_config_url_vkey_nkey():
    webpage = "<html></html>"
    inputs = {"vkey": "abc123", "nkey": "456def"}
    cfg_url, query = plugin._config_url(webpage, inputs, "tnaflix", "1040018")
    assert cfg_url == "https://cdn-fck.tnaflix.com/tnaflix/abc123.fid"
    assert query == {
        "key": "456def",
        "VID": "1040018",
        "premium": "1",
        "vip": "1",
        "alpha": "",
    }


def test_config_url_missing():
    assert plugin._config_url("<html></html>", {}, "tnaflix", "1") == (None, {})
    # vkey without nkey is not enough to build the config URL.
    assert plugin._config_url(
        "<html></html>", {"vkey": "abc"}, "tnaflix", "1") == (None, {})


def test_page_source_formats():
    webpage = """
    <video data-vid="1040018" poster="https://cdn.example/poster.jpg"
        id="video-player">
      <source src="https://cdn.example/video-720p.mp4?secure=abc"
          type="video/mp4" size="720">
      <source src="https://cdn.example/video-360p.mp4?secure=def"
          type="video/mp4" size="360">
    </video>
    <video id="related"><source src="https://cdn.example/other.mp4"></video>
    """
    assert plugin._page_source_formats(webpage) == [
        {
            "url": "https://cdn.example/video-720p.mp4?secure=abc",
            "format_id": "720p",
            "height": 720,
            "ext": "mp4",
        },
        {
            "url": "https://cdn.example/video-360p.mp4?secure=def",
            "format_id": "360p",
            "height": 360,
            "ext": "mp4",
        },
    ]
    assert plugin._page_source_formats("<html></html>") == []


def test_clean_title():
    assert plugin._clean_title(
        "NEBRASKACOEDS - pulling a train (A. Train) - Tnaflix.com") == (
        "NEBRASKACOEDS - pulling a train (A. Train)")
    assert plugin._clean_title(
        "Educational xxx video - TNAFlix Porn Videos") == (
        "Educational xxx video")
    assert plugin._clean_title("") is None
    assert plugin._clean_title(None) is None


def test_scene_only_classes():
    # The base class has no ``_VALID_URL``; keep it out of ``__all__`` so the
    # plugin loader does not register it as a standalone extractor.
    assert plugin.__all__ == ["TNAFlixIE"]
    assert not hasattr(plugin, "EMPFlixIE")
    assert not hasattr(plugin, "MovieFapIE")
