import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "myvidster.py"
)
SPEC = importlib.util.spec_from_file_location("myvidster_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.myvidster.com/video/798488811/"
    "MateoTomas_Nude_Leaks_Big_Orgies_Gangbangs_And_Group_Fucks_"
    "Slutty_Insatiable_Facials_And_Dick_Sucking_Spermy_Fills_Handsome_"
    "Masculine_DILFs_Love_Fucking_19"
)


def test_valid_urls():
    for url in (
        SCENE_URL,
        SCENE_URL.replace("/video/", "/vsearch/", 1),
        SCENE_URL.replace("/video/", "/mobile/video/", 1),
    ):
        assert re.match(plugin.MyVidsterIE._VALID_URL, url)


def test_extract_resolved_source(monkeypatch):
    ie = plugin.MyVidsterIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    monkeypatch.setattr(
        ie, "_resolve_source",
        lambda urls, video_id: (
            ["https://cdn.example.test/video.mp4"],
            "https://giptqbn.com/e/example",
        ),
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "798488811"
    assert info["title"] == (
        "MateoTomas Nude Leaks, Big Orgies Gangbangs And Group Fucks, "
        "Slutty Insatiable Facials And Dick Sucking Spermy Fills, "
        "Handsome Masculine DILFs Love Fucking (19)")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["upload_date"] == "20261207"
    assert info["uploader"] == "VikingStudFucker"
    assert info["thumbnail"].startswith(
        "https://cdn2.myvidster.com/user/thumbs/")
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["url"] == "https://cdn.example.test/video.mp4"
    assert fmt["ext"] == "mp4"
    assert fmt["http_headers"] == {
        "Referer": "https://giptqbn.com/e/example"}


def test_media_from_page_prefers_streaming_url():
    page = """
    <script>
    var data = {"streaming_url": "https://cdn.example.test/master.m3u8"};
    </script>
    <iframe src="https://embed.example.test/e/abc"></iframe>
    """
    assert plugin._media_from_page(page, "https://embed.example.test/e/abc")[
        0] == "https://cdn.example.test/master.m3u8"


def test_embed_links():
    page = '<iframe src="//player.example.test/e/abc"></iframe>'
    links = plugin._embed_links(page, "https://source.example.test/v/abc")
    assert "https://player.example.test/e/abc" in links
