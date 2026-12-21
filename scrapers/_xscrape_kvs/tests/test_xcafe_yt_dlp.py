import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
)
SPEC = importlib.util.spec_from_file_location("kvs_yt_dlp_xcafe", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xcafe.com/23724/"


def make_ie():
    return plugin.XCafeIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_xcafe_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.xcafe.com/23724/",
        "https://xcafe.com/embed/23724/",
    ):
        assert re.match(plugin.XCafeIE._VALID_URL, url)


def test_xcafe_extract(monkeypatch):
    ie = make_ie()
    page = (FIXTURES / "xcafe_scene.html").read_text(encoding="utf-8")
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(SCENE_URL)

    assert requested == [SCENE_URL]
    assert info["id"] == "23724"
    assert info["title"] == (
        "Long haired slim beauty Leila exposes her tight body in the wild")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 570
    assert info["upload_date"] == "20150524"
    assert info["thumbnail"] == (
        "https://i.xcafe.com/videos_screenshots/23000/23724/preview.jpg")
    assert info["categories"][:3] == ["Amateur", "Teen 18+", "Babe"]
    assert info["cast"] == ["Leila"]
    assert info["uploader"] == "WTF Pass"
    assert info["description"].startswith("Stunning brunette chick")
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "source"
    assert fmt["ext"] == "mp4"
    assert fmt["url"].startswith("https://xcafe.com/get_file/1/")
    assert fmt["http_headers"] == {"Referer": SCENE_URL}
