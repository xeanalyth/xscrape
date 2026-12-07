import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "tubebdsm.py"
)
SPEC = importlib.util.spec_from_file_location("tubebdsm_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

OUT_URL = (
    "https://www.tubebdsm.com/out/?l=3AASJ84ZzI0rq1RtMk5xRXZEWkR4"
    "AtluaHR0cHM6Ly9maGd0ZS5jb20vdmlkZW9zL05TRFQ2Sj91dG1fY2FtcGFp"
    "Z249cGJ3X2ZyZWUmdXRtX21lZGl1bT1yZWZlcnJhbCZ1dG1fc291cmNl"
    "PXBid2VizQMPonRjAc0Hiadwb3B1bGFyAdkweyJhbGwiOiIiLCJvcmllbnRh"
    "dGlvbiI6InN0cmFpZ2h0IiwicHJpY2luZyI6IiJ9wM5rFXfpwM4ABBy%2B"
    "qHN0ZXAgZGFk2T1beyIxIjoibUdpMXp6YjNwbngifSx7IjIiOiJtN1NoaENP"
    "ZUh1TiJ9LHsiMyI6IllRMkFNaG1YY2ZDIn1d&c=fcdf538e7ce1bd53&v=3&"
)


def test_valid_url():
    assert re.fullmatch(plugin.TubeBdsmIE._VALID_URL, OUT_URL)


def test_decode_token():
    assert plugin._decode_token(OUT_URL) == (
        "https://fhgte.com/videos/NSDT6J?utm_campaign=pbw_free"
        "&utm_medium=referral&utm_source=pbweb")


def test_extract_delegates_to_destination():
    ie = plugin.TubeBdsmIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    result = ie._real_extract(OUT_URL)
    assert result["_type"] == "url"
    assert result["url"].startswith("https://fhgte.com/videos/NSDT6J")
    assert result["id"] == "64b50fb4e6ebb1a2"


def test_extract_direct_media(monkeypatch):
    ie = plugin.TubeBdsmIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        plugin, "_decode_token",
        lambda url: "https://cdn.example.test/video/clip.mp4")
    info = ie._real_extract(OUT_URL)
    assert info["url"] == "https://cdn.example.test/video/clip.mp4"
    assert info["ext"] == "mp4"
    assert info["age_limit"] == 18
    assert info["http_headers"] == {"Referer": OUT_URL}
