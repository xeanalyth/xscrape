import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "familystrokes.py"
)
SPEC = importlib.util.spec_from_file_location("familystrokes_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.familystrokes.com/movies/testing-limits",
        "https://familystrokes.com/movies/some-scene/",
    ):
        assert re.match(plugin.FamilyStrokesIE._VALID_URL, url)


def test_stream_id_from_json_ld():
    webpage = """
    <script type="application/ld+json">
    {"@type":"VideoObject",
     "embedUrl":"https://iframe.videodelivery.net/fbe8b73831cb56762e12a4e9fcb012af"}
    </script>
    """
    video = plugin._typed_item(webpage, "VideoObject")
    assert plugin._stream_id(webpage, video) == (
        "fbe8b73831cb56762e12a4e9fcb012af")


def test_clean_text():
    assert plugin._clean("<p>Hello<br>world</p>") == "Hello\nworld"
