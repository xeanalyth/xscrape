import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "anyporn.py"
)
SPEC = importlib.util.spec_from_file_location("anyporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")

VIDEO_URL = "https://anyporn.com/4003/"
EMBED_URL = "https://anyporn.com/embed/4003/"


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.AnyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append((url, video_id, kwargs))
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://anyporn.com/4003",
    "https://www.anyporn.com/4003/",
    "https://m.anyporn.com/4003/?ref=x",
    EMBED_URL,
])
def test_suitable_urls(url):
    assert plugin.AnyPornIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://anyporn.com/",
    "https://anyporn.com/models/maxim-white/",
    "https://anyporn.com/search/teen/",
    "https://example.com/4003/",
])
def test_unsuitable_urls(url):
    assert not plugin.AnyPornIE.suitable(url)


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert requested[0][0] == VIDEO_URL
    assert requested[0][1] == "4003"
    assert info["id"] == "4003"
    assert info["title"] == "Teen Chick Gets Tied Up in the Locker Room"
    assert info["duration"] == 495
    assert info["upload_date"] == "20121104"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://anyporn.com/contents/videos_screenshots/4000/4003/preview.jpg")

    by_id = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(by_id) == {"360p", "720p"}
    assert by_id["360p"]["height"] == 360
    assert by_id["720p"]["height"] == 720
    assert by_id["720p"]["ext"] == "mp4"
    assert by_id["720p"]["url"].endswith("4003.mp4/?v-acctoken=token720")
    assert by_id["720p"]["http_headers"]["Referer"] == VIDEO_URL


def test_embed_input_downloads_canonical_page(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "4003"
    assert requested[0][0] == VIDEO_URL


def test_falls_back_to_json_ld_content_url(monkeypatch):
    ie = plugin.AnyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = re.sub(
        r"const sources = \{.*?\};", "", SCENE_HTML, flags=re.S)
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: webpage)

    info = ie._real_extract(VIDEO_URL)

    assert {fmt["format_id"] for fmt in info["formats"]} == {"360p"}
    assert info["formats"][0]["url"].endswith(
        "4003_360p.mp4/?v-acctoken=token360")


def test_no_formats_raises(monkeypatch):
    ie = plugin.AnyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = re.sub(
        r"const sources = \{.*?\};", "", SCENE_HTML, flags=re.S)
    webpage = re.sub(r'"contentUrl":.*\n', "", webpage)
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: webpage)

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)
