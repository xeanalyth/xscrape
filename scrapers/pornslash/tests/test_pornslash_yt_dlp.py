import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "pornslash.py"
)
SPEC = importlib.util.spec_from_file_location("pornslash_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.pornslash.com/watch/P1xNo765gwa"


def test_valid_urls():
    assert re.match(plugin.PornSlashIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.PornSlashIE._VALID_URL,
        "https://www.pornslash.com/embed/P1xNo765gwa")


def test_extract(monkeypatch):
    ie = plugin.PornSlashIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)

    requested = []

    def fake_m3u8(master_url, video_id, ext, **kwargs):
        requested.append((master_url, ext))
        return [
            {"url": master_url.replace("/master/", "/playlist/0"),
             "ext": "mp4", "height": 720, "format_id": "hls-720"},
            {"url": master_url.replace("/master/", "/playlist/1"),
             "ext": "mp4", "height": 360, "format_id": "hls-360"},
        ]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "P1xNo765gwa"
    assert info["title"].startswith("owen gray and lucy everleigh")
    assert info["duration"] == 1637
    assert info["upload_date"] == "20180723"
    assert info["age_limit"] == 18
    assert info["cast"] == ["Lucy Everleigh", "Owen Gray"]
    assert "big tits" in info["tags"]
    assert len(info["formats"]) == 2
    assert requested == [(
        "https://editorial-ltd-friends-oops.trycloudflare.com/master/"
        "HxktwMwkzeuQzwkQeoez", "mp4")]


def test_master_url_accepts_current_hls_path():
    page = (
        'Hls.isSupported() ? '
        'fetch("https://pimps.top/hls/Token_-123/master.m3u8") : null'
    )
    match = plugin._master_url(page)
    assert match and match.group(1) == (
        "https://pimps.top/hls/Token_-123/master.m3u8")
