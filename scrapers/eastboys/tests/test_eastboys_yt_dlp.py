import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "eastboys.py"
)
SPEC = importlib.util.spec_from_file_location("eastboys_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.eastboys.com/tour/eastboys-trailer/3701/"
    "valentin-bonett-handjob-in-medellin"
)


def test_valid_url():
    assert re.match(plugin.EastBoysIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.EastBoysIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "3701"
    assert info["title"] == "Valentin Bonett - Handjob in Medellin"
    assert info["duration"] == 1008
    assert info["upload_date"] == "20260201"
    assert info["age_limit"] == 18
    assert info["cast"] == ["Valentin Bonett"]
    assert info["thumbnail"].endswith("/valentin-bonett-03/0.jpg")
    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"].endswith(
        "/trailers/valentin-bonnet-03-free-720p.mp4")
    assert info["formats"][0]["height"] == 720
