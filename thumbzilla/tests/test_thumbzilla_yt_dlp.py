import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "thumbzilla.py"
SPEC = importlib.util.spec_from_file_location("thumbzilla_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.thumbzilla.com/watch/314883491/",
        "https://www.thumbzilla.com/embed/314883491/",
    ):
        assert re.match(plugin.ThumbzillaIE._VALID_URL, url)


def test_media_definitions_parser():
    webpage = """
    {"mediaDefinitions":[{"format":"hls","videoUrl":"https://x/hls"},
    {"format":"mp4","videoUrl":"https://x/mp4"}],"video_unavailable_country":"false"}
    """
    items = plugin._media_definitions(webpage)
    assert [item["format"] for item in items] == ["hls", "mp4"]
