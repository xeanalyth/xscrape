import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "txxx.py"
SPEC = importlib.util.spec_from_file_location("txxx_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://txxx.com/videos/16574965/slug/",
        "https://www.txxx.com/video/16574965/",
        "https://txxx.com/embed/16574965",
        "https://txxx.me/embed2/18779549/?promo=33991",
        "https://txxx.tube/videos/16574965/slug/",
        "https://txxx.me/videos/15360873/slug/",
        "https://hdzog.com/videos/36389/freeway-loads-feat-autumn-briggs/",
        "https://hdzog.tube/embed/36389/",
        "https://upornia.com/videos/647299/obedient-girl-sensi-pearl/",
        "https://upornia.tube/embed/647299/",
    ):
        assert re.match(plugin.TxxxIE._VALID_URL, url)


def test_info_url():
    assert plugin.TxxxIE._info_url("txxx.com", "16574965") == (
        "https://txxx.com/api/json/video/86400/"
        "16000000/16574000/16574965.json"
    )


def test_decode_url():
    assert plugin._decode_url(
        "L2dldF9maWxlL3Rlc3RfdmlkZW8ubXA0") == "/get_file/test_video.mp4"
    assert plugin._decode_url(
        "L2dldF9maWxlLzYvODYwZDQ5YzViZjZjZmY5YTc1\u041czk0NT\u04154Nzk1"
        "Yz\u0415zOTgwND\u0415wZDc2ZTlh") == (
        "/get_file/6/860d49c5bf6cff9a75394518795c13980410d76e9a"
    )
