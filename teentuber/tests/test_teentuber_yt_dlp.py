import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "teentuber.py"
)
SPEC = importlib.util.spec_from_file_location("teentuber_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.teentuber.xxx/v-nook/601548/slug",
        "https://teentuber.xxx/v/601548/slug",
        "https://www.teentuber.xxx/embed/601548/",
    ):
        assert re.match(plugin.TeenTuberIE._VALID_URL, url)
