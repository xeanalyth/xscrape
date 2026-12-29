import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "21sextury.py"
)
SPEC = importlib.util.spec_from_file_location("sextury21_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.21sextury.com/en/video/assholefever/"
        "A-Roommates-Duty/291521",
        "https://21sextury.com/en/video/291521",
        "https://www.21sextury.com/video/291521/",
    ):
        assert re.match(plugin.Sextury21IE._VALID_URL, url)


def test_extract_auth():
    webpage = (
        '<script>window.env = {"api":{"algolia":{'
        '"applicationID":"ABC123","apiKey":"secret"}}};</script>'
    )
    assert plugin._extract_auth(webpage) == ("ABC123", "secret")


def test_trailer_formats_are_labelled_and_deduped():
    hit = {
        "trailers": {
            "480p": "https://cdn.example/480.mp4",
            "1080p": "https://cdn.example/1080.mp4",
        },
        "video_formats": [
            {"format": "1080p", "trailer_url": "https://cdn.example/1080.mp4"},
            {"format": "4k", "trailer_url": "https://cdn.example/4k.mp4"},
        ],
    }
    formats = plugin._trailer_formats(hit)
    assert [fmt["format_id"] for fmt in formats] == [
        "trailer-480p", "trailer-1080p", "trailer-4k"]
    assert all(fmt["format_note"] == "Free public trailer" for fmt in formats)
    assert formats[1]["height"] == 1080
    assert formats[2]["height"] == 2160
