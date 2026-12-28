"""yt-dlp plugin tests for xHamster TV."""

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins" / "extractor" / "xhamstertv.py"
)
SPEC = importlib.util.spec_from_file_location("xhamstertv_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SCENE_URL = "https://xhamster.tv/video/sample-scene/"


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


def test_suitable_urls():
    assert re.match(plugin.XHamsterTvIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.XHamsterTvIE._VALID_URL,
        "https://www.xhamster.tv/video/sample-scene")
    assert re.match(
        plugin.XHamsterTvIE._VALID_URL,
        "https://xhamster.tv/de/video/sample-scene/")
    assert re.match(
        plugin.XHamsterTvIE._VALID_URL,
        "https://xhamster.tv/gay/video/sample-scene/")
    assert not re.match(
        plugin.XHamsterTvIE._VALID_URL,
        "https://xhamster.tv/model/laina-lancer/")
    assert not re.match(
        plugin.XHamsterTvIE._VALID_URL,
        "https://xhamster.com/videos/sample-scene-11497663")


def test_iframe_and_id_helpers():
    assert plugin._extract_iframe(VIDEO_HTML) == "https://xh.video/e/_C3r"
    assert plugin._xhamster_id(
        "https://xhamster.com/embed/11497663?xh_proxy=1") == "11497663"
    assert plugin._xhamster_id(
        "https://xhamster.com/videos/sample-scene-11497663") == "11497663"
    assert plugin._xhamster_id(
        "https://xhamster46.desi/embed/11497663?xh_proxy=1") == "11497663"
    assert plugin._xhamster_id(
        "https://xhamster46.desi/videos/sample-scene-11497663") == "11497663"
    assert plugin._xhamster_id("https://example.com/embed/1") is None
    assert plugin._extract_iframe("<html><body>none</body></html>") == ""


def test_page_metadata():
    metadata = plugin._page_metadata(VIDEO_HTML, SCENE_URL)

    assert metadata["title"] == "Sample Scene"
    assert metadata["duration"] == 3650
    assert metadata["upload_date"] == "20190427"
    assert metadata["thumbnail"] == (
        "https://xhamster.tv/thumbs/4506/038_sample.jpg")
    assert metadata["webpage_url"] == SCENE_URL


def test_real_extract_delegates_to_xhamster(monkeypatch):
    ie = plugin.XHamsterTvIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        calls.append(url)
        if "xh.video" in url:
            return (
                "<html>embed page</html>",
                FakeURLHandle(
                    "https://xhamster.com/embed/11497663?xh_proxy=1"),
            )
        return VIDEO_HTML, FakeURLHandle(url)

    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)
    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)

    result = ie._real_extract(SCENE_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == "https://xhamster.com/videos/11497663"
    assert result["id"] == "11497663"
    assert result["title"] == "Sample Scene"
    assert result["duration"] == 3650
    assert result["upload_date"] == "20190427"
    assert result["age_limit"] == 18
    assert calls == ["https://xh.video/e/_C3r"]


def test_real_extract_accepts_direct_xhamster_embed(monkeypatch):
    ie = plugin.XHamsterTvIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (
        '<html><head><meta property="og:title" content="Direct Scene">'
        "</head><body>"
        '<iframe src="https://xhamster.com/embed/42"></iframe></body></html>'
    )
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: page)

    def fail(*args, **kwargs):
        raise AssertionError("direct embed should not need a second request")

    monkeypatch.setattr(ie, "_download_webpage_handle", fail)

    result = ie._real_extract(SCENE_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == "https://xhamster.com/videos/42"
    assert result["title"] == "Direct Scene"


def test_real_extract_requires_iframe(monkeypatch):
    ie = plugin.XHamsterTvIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *a, **k: "<html><body>no player</body></html>")

    with pytest.raises(ExtractorError, match="player iframe"):
        ie._real_extract(SCENE_URL)
