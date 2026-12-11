import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
PLUGIN = ROOT / "yt_dlp_plugins" / "extractor" / "vidzx.py"
SPEC = importlib.util.spec_from_file_location("vidzx_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://vidzx.org/video/136987/submissive-girlfriend-punished-by-two-black-men-682aeddb/",
        "https://vidzx.org/video/136987/",
        "https://www.vidzx.org/video/136987/slug/",
        "https://vidzx.org/embed/submissive-girlfriend-punished-by-two-black-men-682aeddb",
    ):
        assert re.match(plugin.VidZXIE._VALID_URL, url)


def test_ld_video():
    webpage = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    video = plugin._ld_video(webpage)
    assert video["name"] == "Submissive girlfriend punished by two black men"
    assert video["duration"] == "PT706S"
    assert video["uploadDate"].startswith("2026-10-08")
    assert video["contentUrl"].endswith("/source.mp4")


def test_ld_video_from_graph():
    payload = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "name": "VidZX"},
            {"@type": "VideoObject", "name": "Test", "contentUrl": "https://x/y.mp4"},
        ],
    }
    webpage = (
        '<script type="application/ld+json">' + json.dumps(payload) +
        "</script>")
    video = plugin._ld_video(webpage)
    assert video["name"] == "Test"
    assert video["contentUrl"] == "https://x/y.mp4"
