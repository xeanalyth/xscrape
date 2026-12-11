import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xcavy.py"
)
SPEC = importlib.util.spec_from_file_location("xcavy_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://xcavy.com/videos/1652/"
    "lala-and-the-bizarre-dungeon-gallery/"
)


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.xcavy.com/videos/1652/example/",
        "https://xcavy.com/embed/1652",
    ):
        assert re.match(plugin.XcavyIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.XcavyIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1652"
    assert info["title"] == (
        "Lala and the Bizarre Dungeon Gallery - hentai bdsm videos")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 878
    assert info["upload_date"] == "20200820"
    assert info["thumbnail"] == (
        "https://xcavy.com/contents/videos_screenshots/1000/1652/preview.jpg")
    assert info["categories"][:3] == ["Blowjob", "Bukkake", "Compilation"]
    assert "Anime BDSM" in info["categories"]
    assert "tentical hentai" in info["tags"]
    assert "description" not in info

    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "source"
    assert fmt["ext"] == "mp4"
    assert fmt["url"].startswith(
        "https://xcavy.com/get_file/2/")
    assert fmt["http_headers"] == {"Referer": SCENE_URL}
