import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "privatehomeclips.py"
)
SPEC = importlib.util.spec_from_file_location("privatehomeclips_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://privatehomeclips.com/videos/3630599/slug/",
        "https://www.privatehomeclips.com/video/3630599/",
        "https://privatehomeclips.com/embed/3630599",
        "https://hclips.com/videos/3630599/slug/",
    ):
        assert re.match(plugin.PrivateHomeClipsIE._VALID_URL, url)


def test_info_url():
    assert plugin.PrivateHomeClipsIE._info_url(
        "privatehomeclips.com", "7401995") == (
        "https://privatehomeclips.com/api/json/video/86400/"
        "7000000/7401000/7401995.json"
    )


def test_decode_url():
    assert plugin._decode_url(
        "L2dldF9maWxlL3Rlc3RfdmlkZW8ubXA0") == "/get_file/test_video.mp4"
    assert plugin._decode_url(
        "L2dldF9maWxlLzYvODYwZDQ5YzViZjZjZmY5YTc1\u041czk0NT\u04154Nzk1"
        "Yz\u0415zOTgwND\u0415wZDc2ZTlh") == (
        "/get_file/6/860d49c5bf6cff9a75394518795c13980410d76e9a"
    )
