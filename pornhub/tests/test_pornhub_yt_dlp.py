import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "pornhub.py"
SPEC = importlib.util.spec_from_file_location("pornhub_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://pornhub.com/view_video.php?viewkey=ph59fc6d2be90ab",
        "http://www.pornhub.com/view_video.php?viewkey=648719015",
        "https://www.pornhub.com/video/show?viewkey=648719015",
        "https://www.pornhub.com/embed/ph59fc6d2be90ab",
        "https://www.pornhub.com/shorties/ph59fc6d2be90ab",
        "https://www.pornhub.net/view_video.php?viewkey=203640933",
        "https://www.pornhub.org/view_video.php?viewkey=203640933",
        "https://de.pornhub.com/view_video.php?viewkey=ph5af5fef7c2aa7",
        "https://www.pornhubpremium.com/view_video.php?viewkey=ph5e4acdae54a82",
    ):
        match = re.match(plugin.PornHubIE._VALID_URL, url)
        assert match, url
        assert match.group("id")


def test_valid_url_hosts_and_ids():
    cases = {
        "https://pornhub.com/view_video.php?viewkey=ph59fc6d2be90ab":
            ("pornhub.com", "ph59fc6d2be90ab"),
        "https://de.pornhub.net/embed/abc123":
            ("pornhub.net", "abc123"),
        "https://www.pornhub.org/shorties/123abc":
            ("pornhub.org", "123abc"),
        "https://www.pornhubpremium.com/view_video.php?viewkey=123":
            ("pornhubpremium.com", "123"),
    }
    for url, (host, video_id) in cases.items():
        match = re.match(plugin.PornHubIE._VALID_URL, url)
        assert match.group("host") == host
        assert match.group("id") == video_id


def test_negative_urls():
    for url in (
        "https://www.pornhub.com/playlist/44121572",
        "https://www.pornhub.com/model/zoe_ph",
        "https://www.pornhub.com/view_video.php?viewkey=",
        "https://www.thumbzilla.com/video/ph56c6114abd99a/horny-girlfriend-sex",
        "https://example.com/view_video.php?viewkey=ph59fc6d2be90ab",
    ):
        assert not re.match(plugin.PornHubIE._VALID_URL, url), url


def test_media_headers():
    headers = plugin.PornHubBaseIE._get_headers("pornhub.com")
    assert headers == {
        "Origin": "https://www.pornhub.com",
        "Referer": "https://www.pornhub.com/",
    }


def test_media_definitions_urls():
    flashvars = json.loads("""
    {"mediaDefinitions": [
        {"format": "mp4", "videoUrl": "https://cdn.example/720p.mp4", "quality": "720"},
        {"format": "hls", "videoUrl": "https://cdn.example/master.m3u8", "quality": "auto"},
        {"format": "mp4", "videoUrl": "", "quality": "480"},
        {"format": "mp4", "videoUrl": "https://cdn.example/720p.mp4", "quality": "720"},
        {"format": "mp4", "videoUrl": "https://cdn.example/240p.mp4"}
    ]}
    """)
    urls = plugin._media_definitions_urls(flashvars["mediaDefinitions"])
    assert urls == [
        ("https://cdn.example/720p.mp4", 720),
        ("https://cdn.example/master.m3u8", None),
        ("https://cdn.example/240p.mp4", None),
    ]


def test_media_definitions_invalid_input():
    assert plugin._media_definitions_urls(None) == []
    assert plugin._media_definitions_urls("not-a-list") == []
    assert plugin._media_definitions_urls(
        [None, "x", {"videoUrl": 123}, {}]) == []


def test_tests_cover_supported_forms():
    urls = [test["url"] for test in plugin.PornHubIE._TESTS]
    assert any("/shorties/" in url for url in urls)
    assert any("/embed/" in url for url in urls)
    assert any("pornhub.net" in url for url in urls)
    assert any("pornhub.org" in url for url in urls)
