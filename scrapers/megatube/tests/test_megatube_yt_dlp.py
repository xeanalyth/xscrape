import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "megatube.py"
)
SPEC = importlib.util.spec_from_file_location("megatube_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "scene.html").read_text(
        encoding="utf-8")
SCENE_URL = (
    "https://www.megatube.xxx/videos/115817/"
    "hard-fuck-for-petite-autumn-briggs-and-orgasm/"
)


def test_helpers():
    assert plugin._parse_duration("29min 35sec") == 1775
    assert plugin._parse_duration("29m:35s") == 1775
    assert plugin._parse_duration("11 016") is None
    assert plugin._clean(" A &amp; B ") == "A & B"


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://www.megatube.xxx/videos/115817/",
    "https://megatube.xxx/videos/115817/embed/",
])
def test_valid_url(url):
    assert re.match(plugin.MegaTubeIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.MegaTubeIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_webpage(url, video_id, *args, **kwargs):
        assert video_id == "115817"
        return FIXTURE

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "115817"
    assert info["title"] == "Hard fuck for Petite Autumn Briggs and orgasm"
    assert info["duration"] == 1775
    assert info["uploader"] == "Bangbros"
    assert info["age_limit"] == 18
    assert info["thumbnail"] == (
        "https://www.megatube.xxx/contents/videos_sources/"
        "115000/115817/screenshots/9.jpg")
    assert "Autumn Briggs did the damn thing" in info["description"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(formats) == {"hd", "sd"}
    assert formats["hd"]["url"] == (
        "https://www.megatube.xxx/get_file/11/"
        "4f8181cb5091bad9aa7f55e68c5ce368/115000/115817/115817.mp4/")
    assert formats["hd"]["height"] == 720
    assert formats["hd"]["width"] == 1280
    assert formats["hd"]["ext"] == "mp4"
    assert formats["hd"]["http_headers"]["Referer"] == SCENE_URL
    assert formats["sd"]["height"] == 360
    assert formats["sd"]["url"].endswith("/115817_low.mp4/")


def test_extract_uses_download_anchor_resolution(monkeypatch):
    webpage = FIXTURE.replace(
        "</body>",
        '<a href="https://www.megatube.xxx/get_file/11/4f8181cb5091bad9aa7f'
        '55e68c5ce368/115000/115817/115817.mp4/?download=true">1280x720, '
        "71.85 Mb</a></body>")
    ie = plugin.MegaTubeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: webpage)
    info = ie._real_extract(SCENE_URL)
    hd = next(fmt for fmt in info["formats"] if fmt["format_id"] == "hd")
    assert (hd["width"], hd["height"]) == (1280, 720)
