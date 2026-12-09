import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "eporner.py")
SPEC = importlib.util.spec_from_file_location("eporner_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


@pytest.mark.parametrize("url, expected_id, expected_display_id", [
    (
        "https://www.eporner.com/video-FJsA19J3Y3H/one-of-the-greats/",
        "FJsA19J3Y3H",
        "one-of-the-greats",
    ),
    (
        "https://www.eporner.com/video-cWnyX0nJr06/"
        "fun-with-dildo-in-locker-room/",
        "cWnyX0nJr06",
        "fun-with-dildo-in-locker-room",
    ),
    ("https://www.eporner.com/video-FJsA19J3Y3H", "FJsA19J3Y3H", None),
    (
        "http://www.eporner.com/hd-porn/3YRUtzMcWn0/Star-Wars-XXX-Parody/",
        "3YRUtzMcWn0",
        "Star-Wars-XXX-Parody",
    ),
    ("https://www.eporner.com/hd-porn/3YRUtzMcWn0", "3YRUtzMcWn0", None),
    ("https://www.eporner.com/embed/3YRUtzMcWn0", "3YRUtzMcWn0", None),
    ("http://eporner.com/video-abc123/slug", "abc123", "slug"),
])
def test_valid_urls(url, expected_id, expected_display_id):
    match = re.match(plugin.EpornerIE._VALID_URL, url)
    assert match, url
    assert match.group("id") == expected_id
    assert match.group("display_id") == expected_display_id


@pytest.mark.parametrize("url", [
    "https://www.eporner.com/",
    "https://www.eporner.com/tag/amateur/",
    "https://www.eporner.com/pornstar/jane-rogers/",
    "https://www.eporner.com/hd-porn/",
    "https://eporner.example.com/video-abc123/",
    "https://www.eporners.com/video-abc123/",
])
def test_invalid_urls(url):
    assert not re.match(plugin.EpornerIE._VALID_URL, url)


def test_calc_hash():
    # Eight hex digits per block, re-encoded in base 36.
    assert plugin._calc_hash("0123456789abcdef0123456789abcdef") == (
        "bd4yv1275p7zbd4yv1275p7z")
    assert plugin._calc_hash("ffffffffffffffffffffffffffffffff") == (
        "1z141z31z141z31z141z31z141z3")
    with pytest.raises(ValueError):
        plugin._calc_hash("too-short")


def test_find_hash():
    webpage = """
    <script>var player = {hash: "0123456789abcdef0123456789abcdef"};</script>
    """
    assert plugin._find_hash(webpage) == "0123456789abcdef0123456789abcdef"
    assert plugin._find_hash('var hash = "ABCDEF0123456789ABCDEF0123456789";') == (
        "ABCDEF0123456789ABCDEF0123456789")
    assert plugin._find_hash("<html>no hash here</html>") is None


@pytest.mark.parametrize("format_id, expected", [
    ("720p", (720, None)),
    ("1080p60fps", (1080, 60)),
    ("2160p", (2160, None)),
    ("av1-1080p", (1080, None)),
    ("hls-720p", (720, None)),
    ("", (None, None)),
    (None, (None, None)),
])
def test_format_metadata(format_id, expected):
    assert plugin._format_metadata(format_id) == expected


def test_source_formats():
    sources = {
        "mp4": {
            "720p": {"src": "https://cdn.example/720.mp4"},
            "1080p": {"src": "https://cdn.example/1080.mp4"},
            "garbage": "not-a-dict",
            "empty": {"src": None},
        },
        "hls": {
            "auto": {"src": "https://cdn.example/master.m3u8"},
        },
        "broken": "not-a-dict",
    }
    rows = plugin._source_formats(sources)
    assert rows == [
        ("mp4", "720p", "https://cdn.example/720.mp4"),
        ("mp4", "1080p", "https://cdn.example/1080.mp4"),
        ("hls", "auto", "https://cdn.example/master.m3u8"),
    ]
    assert plugin._source_formats(None) == []
