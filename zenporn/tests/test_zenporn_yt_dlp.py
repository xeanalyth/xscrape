import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "zenporn.py"
SPEC = importlib.util.spec_from_file_location("zenporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://zenporn.com/video/304/slug/",
        "https://www.zenporn.com/video/304",
        "https://zenporn.com/de/video/304/slug/",
    ):
        assert re.match(plugin.ZenPornIE._VALID_URL, url)


def test_info_url():
    assert plugin.ZenPornIE._info_url("videotxxx.com", "17109559") == (
        "https://videotxxx.com/api/json/video/86400/17000000/17109000/17109559.json"
    )


def test_decode_url_plain_and_homoglyphs():
    assert plugin._decode_url(
        "L2dldF9maWxlL3Rlc3RfdmlkZW8ubXA0") == "/get_file/test_video.mp4"
    encoded = plugin._decode_url(
        "L2dldF9maWxlLzYvODYwZDQ5YzViZjZjZmY5YTc1\u041czk0NT\u04154Nzk1"
        "Yz\u0415zOTgwND\u0415wZDc2ZTlh")
    assert encoded == "/get_file/6/860d49c5bf6cff9a75394518795c13980410d76e9a"
