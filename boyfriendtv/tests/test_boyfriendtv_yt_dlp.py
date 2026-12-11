import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "boyfriendtv.py"
)
SPEC = importlib.util.spec_from_file_location("boyfriendtv_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bftv.tv/videos/1001247/"
    "stripped-and-fucked-raw-by-a-muscle-cop/"
)


def test_valid_url():
    assert re.match(plugin.BoyFriendTVIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1001247"
    assert info["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert info["duration"] == 486
    assert info["upload_date"] == "20230804"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(".mp4-full-5.jpg")
    assert "Anal" in info["tags"]
    assert info["cast"] == ["Sean Duran"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert "mp4-480p" in formats or "hls-480p" in formats
    assert any(fmt["protocol"] == "m3u8_native"
               for fmt in info["formats"] if "protocol" in fmt)
    assert all(fmt["http_headers"]["Referer"] == info["webpage_url"]
               for fmt in info["formats"])


def test_sources_player_config():
    page = (
        "<script>var playerConfig = {\n"
        '  sources: {"hlsAuto": "https:\\/\\/cdn.example\\/key=abc\\/'
        'multi=854x480:abc,_TPL_.mp4"},\n'
        "  videoDuration: 10,\n"
        "};</script>"
    )

    sources = plugin._sources(page)

    assert sources == [{
        "src": "https://cdn.example/key=abc/multi=854x480:abc,_TPL_.mp4",
        "desc": "hlsAuto",
        "hls": True,
    }]


def test_age_gate(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: (
            "<html><body><h1>Age Verification is required</h1></body></html>"))
    monkeypatch.setattr(plugin, "_flaresolverr_page", lambda *a, **k: None)

    with pytest.raises(ExtractorError):
        ie._real_extract(SCENE_URL)


def test_flaresolverr_fallback(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    seen = {}

    def blocked(*args, **kwargs):
        raise RuntimeError("HTTP Error 403: Forbidden")

    def solved(url, proxy=None):
        seen["url"] = url
        seen["proxy"] = proxy
        return page

    monkeypatch.setattr(ie, "_download_webpage", blocked)
    monkeypatch.setattr(plugin, "_flaresolverr_page", solved)
    monkeypatch.setattr(ie, "_solver_proxy", lambda: "http://proxy:3128")

    info = ie._real_extract(SCENE_URL)

    assert info["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert seen == {"url": SCENE_URL, "proxy": "http://proxy:3128"}
