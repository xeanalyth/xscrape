import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "reptyle.py"
)
SPEC = importlib.util.spec_from_file_location("reptyle_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.mylf.com/movies/doctor",
        "https://www.familystrokes.com/movies/some-scene/",
        "https://www.teamskeet.com/movies/extreme-makeover-stepbro-edition",
        "https://www.teamskeet.com/movies/some-other-scene",
        "https://www.familystrokes.com/movies/testing-limits",
    ):
        assert re.match(plugin.ReptyleIE._VALID_URL, url)


def test_stream_id_from_json_ld():
    webpage = """
    <script type="application/ld+json">
    {"@type":"VideoObject",
     "embedUrl":"https://iframe.videodelivery.net/ae4a683298878e5d0b125ccc1afd3ccc"}
    </script>
    """
    video = plugin._typed_item(webpage, "VideoObject")
    assert plugin._stream_id(webpage, video) == (
        "ae4a683298878e5d0b125ccc1afd3ccc")


def test_clean_text():
    assert plugin._clean("<p>Hello<br>world</p>") == "Hello\nworld"
