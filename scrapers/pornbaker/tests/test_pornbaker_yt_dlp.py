import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "pornbaker.py"
)
SPEC = importlib.util.spec_from_file_location("pornbaker_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornbaker.com/33976-fantasy-rough-horror-gangbang/"


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.pornbaker.com/33976-fantasy-rough-horror-gangbang/",
        "https://pornbaker.com/embed/33976",
    ):
        assert re.match(plugin.PornBakerIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.PornBakerIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "33976"
    assert info["title"] == "Fantasy Rough Horror Gangbang"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 309
    assert info["upload_date"] == "20190816"
    assert info["thumbnail"] == (
        "https://pornbaker.com/storage/2019/08/"
        "fantasy-rough-horror-gangbang.jpg")
    assert info["cast"] == ["Tommy Pistol", "Vyxen Steel"]
    assert info["tags"] == [
        "big tits", "hardcore", "blonde", "anal", "rough"]

    assert len(info["formats"]) == 2
    by_id = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert by_id["high"]["url"].startswith(
        "https://xcdn1.nosofiles.com/0/e/9/c/b/"
        "output_682b8676-90cd-4419-8d68-aabe4aebc9e0_high.mp4")
    assert by_id["low"]["url"].startswith(
        "https://xcdn1.nosofiles.com/0/e/9/c/b/"
        "output_682b8676-90cd-4419-8d68-aabe4aebc9e0_low.mp4")
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": SCENE_URL}


def test_extract_uses_browser_impersonation(monkeypatch):
    ie = plugin.PornBakerIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_download(page_url, video_id, *args, **kwargs):
        calls.append(kwargs)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    ie._real_extract(SCENE_URL)
    assert calls and calls[0].get("impersonate") is True
