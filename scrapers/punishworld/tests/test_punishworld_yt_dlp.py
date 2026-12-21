import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "punishworld.py"
)
SPEC = importlib.util.spec_from_file_location("punishworld_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://punishworld.com/"
    "117496-sexy-amateur-bts-fitness-milf-riding-big-dick/"
)
EMBED_URL = "https://punishworld.com/embed/117496"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.punishworld.com/"
        "117496-sexy-amateur-bts-fitness-milf-riding-big-dick/",
        EMBED_URL,
    ):
        assert re.match(plugin.PunishWorldIE._VALID_URL, url)


def _extractor(monkeypatch, requested_url):
    ie = plugin.PunishWorldIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    scene_html = fixture("scene.html")
    embed_html = fixture("embed.html")

    def fake_download(url, video_id, *args, **kwargs):
        return embed_html if "/embed/" in url else scene_html

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    return ie._real_extract(requested_url)


def test_extract_scene(monkeypatch):
    info = _extractor(monkeypatch, SCENE_URL)

    assert info["id"] == "117496"
    assert info["title"] == "Sexy Amateur Bts Fitness Milf Riding Big Dick"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 209
    assert info["upload_date"] == "20221010"
    assert info["thumbnail"] == (
        "https://punishworld.com/storage/2022/04/"
        "hot-amateur-bts-fitness-milf-riding-big-cock.jpg")
    assert info["cast"] == ["Penny Barber", "Van Wylde"]
    assert info["tags"] == [
        "amateur", "homemade", "mature", "cowgirl", "funny"]
    assert info["description"] == (
        "Sexy Amateur Bts Fitness Milf Riding Big Dick "
        "– with Funny, Homemade, Mature")

    format_ids = {fmt.get("format_id") for fmt in info["formats"]}
    assert format_ids == {"high", "low"}
    high = next(fmt for fmt in info["formats"]
                if fmt.get("format_id") == "high")
    assert high["ext"] == "mp4"
    assert "_high.mp4" in high["url"]
    assert high["http_headers"] == {"Referer": SCENE_URL}


def test_extract_embed_resolves_canonical(monkeypatch):
    info = _extractor(monkeypatch, EMBED_URL)

    assert info["id"] == "117496"
    assert info["webpage_url"] == SCENE_URL
    assert info["title"] == "Sexy Amateur Bts Fitness Milf Riding Big Dick"
    assert info["duration"] == 209


def test_extract_uses_browser_impersonation(monkeypatch):
    ie = plugin.PunishWorldIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    scene_html = fixture("scene.html")
    embed_html = fixture("embed.html")
    calls = []

    def fake_download(url, video_id, *args, **kwargs):
        calls.append(kwargs)
        return embed_html if "/embed/" in url else scene_html

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    ie._real_extract(SCENE_URL)
    ie._real_extract(EMBED_URL)
    assert calls and all(call.get("impersonate") is True for call in calls)
