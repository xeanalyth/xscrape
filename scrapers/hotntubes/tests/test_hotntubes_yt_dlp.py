import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "hotntubes.py"
)
SPEC = importlib.util.spec_from_file_location("hotntubes_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hotntubes.com/to/"
    "2918272-so_slutty_so_perfect_so_helpless.html"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.HotNtubesIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.HotNtubesIE._VALID_URL,
        "https://hotntubes.com/too/2918272-so_slutty_so_perfect_so_helpless")


def test_real_extract(monkeypatch):
    ie = plugin.HotNtubesIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "2918272"
    assert info["title"] == "So Slutty So Perfect So Helpless"
    assert info["thumbnail"].startswith("https://pic3.hotntubes.com/")
    assert info["age_limit"] == 18
    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"].startswith(
        "https://hocdn2.an-cdn.com/media/mp4/2918272.mp4")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL


def test_real_extract_uses_short_user_agent(monkeypatch):
    ie = plugin.HotNtubesIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    captured = {}

    def fake_download(url, video_id, *args, **kwargs):
        captured.update(kwargs)
        return fixture("scene.html")

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    monkeypatch.setattr(ie, "_extract_m3u8_formats",
                        lambda *a, **k: [], raising=False)
    ie._real_extract(SCENE_URL)

    assert captured["headers"]["User-Agent"] == "Mozilla/5.0 (Windows NT 10.0)"
