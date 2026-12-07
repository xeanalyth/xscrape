import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "nuvid.py"
SPEC = importlib.util.spec_from_file_location("nuvid_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.nuvid.com/video/6513023/italian-babe",
        "https://m.nuvid.com/video/6523263",
        "http://m.nuvid.com/video/6415801/",
    ):
        assert re.match(plugin.NuvidIE._VALID_URL, url)


def test_quality_map():
    assert plugin._QUALITIES["lq"] == ("360p", 360)
    assert plugin._QUALITIES["hq"] == ("720p", 720)
    assert plugin._QUALITIES["4k"] == ("2160p", 2160)
