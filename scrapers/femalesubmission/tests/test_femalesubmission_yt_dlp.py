import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "femalesubmission.py"
)
SPEC = importlib.util.spec_from_file_location(
    "femalesubmission_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.femalesubmission.com/en/video/femalesubmission/"
        "Coming-Home/144430",
        "https://femalesubmission.com/en/video/144430",
        "https://www.femalesubmission.com/video/144430/",
    ):
        assert re.match(plugin.FemaleSubmissionIE._VALID_URL, url)


def test_extract_auth():
    webpage = (
        '<script>window.env = {"api":{"algolia":{'
        '"applicationID":"ABC123","apiKey":"secret"}}};</script>'
    )
    assert plugin._extract_auth(webpage) == ("ABC123", "secret")


def test_trailer_formats_use_video_formats_and_sizes():
    hit = {
        "trailers": {
            "1080p": "https://cdn.example/hd.mp4",
        },
        "video_formats": [
            {"format": "1080p", "size": "975732546",
             "trailer_url": "https://cdn.example/1080.mp4"},
            {"format": "4k", "size": "4889031870",
             "trailer_url": "https://cdn.example/4k.mp4"},
            {"format": "480p", "size": "303879763",
             "trailer_url": "https://cdn.example/480.mp4"},
            {"format": "480p", "size": "1",
             "trailer_url": "https://cdn.example/480.mp4"},
        ],
    }
    formats = plugin._trailer_formats(hit)
    assert [fmt["format_id"] for fmt in formats] == [
        "trailer-480p", "trailer-1080p", "trailer-4k"]
    assert all(fmt["format_note"] == "Free public trailer" for fmt in formats)
    assert formats[0]["height"] == 480
    assert formats[1]["height"] == 1080
    assert formats[1]["filesize"] == 975732546
    assert formats[2]["height"] == 2160


def test_trailer_formats_fall_back_to_trailers_dict():
    hit = {
        "trailers": {
            "480p": "https://cdn.example/hd.mp4",
            "720p": "https://cdn.example/hd.mp4",
        },
    }
    formats = plugin._trailer_formats(hit)
    assert len(formats) == 1
    assert formats[0]["format_id"] == "trailer-480p"
    assert formats[0]["height"] == 480
