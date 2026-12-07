import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "prnvids.py"
)
SPEC = importlib.util.spec_from_file_location("prnvids_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://prnvids.com/anal-intercourse/"
    "he-is-fucking-my-ass-close-up-cum-in-my-ass/"
)


def test_valid_urls():
    assert re.match(plugin.PrnVidsIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.PrnVidsIE._VALID_URL,
        "https://prnvids.com/sex-orgy/home-orgy-anal/")


def test_external_embed_is_transparent(monkeypatch):
    ie = plugin.PrnVidsIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    result = ie._real_extract(SCENE_URL)

    assert result["_type"] == "url_transparent"
    assert result["id"] == "112344"
    assert result["title"] == "He is fucking my ass close up Cum in my ass"
    assert result["url"] == "https://xhamster.com/embed/xhlgD8O"


def test_direct_source(monkeypatch):
    ie = plugin.PrnVidsIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = """
    <article id="post-1" class="category-anal tag-test"
      itemprop="video" itemscope itemtype="https://schema.org/VideoObject">
      <meta itemprop="name" content="Direct Scene">
      <meta itemprop="embedURL" content="https://prnvids.com/a/b.mp4">
      <meta itemprop="thumbnailUrl" content="https://prnvids.com/a/b.jpg">
      <meta itemprop="duration" content="PT1M5S">
      <meta itemprop="uploadDate" content="2026-12-01T00:00:00+00:00">
    </article>
    """

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract("https://prnvids.com/a/b/")

    assert info["id"] == "1"
    assert info["title"] == "Direct Scene"
    assert info["duration"] == 65
    assert info["upload_date"] == "20261201"
    assert info["formats"][0]["url"] == "https://prnvids.com/a/b.mp4"
    assert info["formats"][0]["ext"] == "mp4"
