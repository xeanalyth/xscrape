"""yt-dlp extractor tests for MAX.PORN."""

import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins" / "extractor" / "maxporn.py"
)
SPEC = importlib.util.spec_from_file_location("maxporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://max.porn/videos/621030/"
    "glamorous-monika-may-hot-milf-movie-metart-x/"
)
EMBED_URL = "https://max.porn/embed/621030"


def test_valid_urls():
    for url in (
        SCENE_URL,
        SCENE_URL.rstrip("/"),
        "https://www.max.porn/videos/621030/slug/?utm_source=x",
        EMBED_URL,
        "https://max.porn/embed/621030/",
    ):
        assert re.match(plugin.MaxPornIE._VALID_URL, url)
    assert not re.match(
        plugin.MaxPornIE._VALID_URL, "https://max.porn/models/monika-may/")


def test_extract(monkeypatch):
    ie = plugin.MaxPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: SCENE_HTML,
    )

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "621030"
    assert info["title"] == (
        "Intense Orgasm film with gorgeous Monika May from MetArt X")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 506
    assert info["upload_date"] == "20250809"
    assert info["thumbnail"] == (
        "https://static.max.porn/contents/videos_screenshots/"
        "621000/621030/640x360/1.jpg")
    assert info["cast"] == ["Monika May"]
    assert "monika may" in {tag.casefold() for tag in info["tags"]}
    assert "description" not in info

    by_height = {fmt.get("height"): fmt for fmt in info["formats"]}
    assert set(by_height) == {360, 480, 720}
    assert len(info["formats"]) == 3
    assert by_height[720]["url"] == (
        "https://max.porn/get_file/13/"
        "94b35fcff0afe4a0c969b3b6f3de71dd/621000/621030/621030_720p.mp4/")
    assert by_height[720]["format_id"] == "720p"
    assert by_height[720]["ext"] == "mp4"
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": SCENE_URL}


def test_extract_embed_resolves_canonical_scene(monkeypatch):
    ie = plugin.MaxPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_download(page_url, video_id, *args, **kwargs):
        calls.append(page_url)
        return EMBED_HTML if "/embed/" in page_url else SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)

    info = ie._real_extract(EMBED_URL)

    assert calls == [EMBED_URL, SCENE_URL]
    assert info["webpage_url"] == SCENE_URL
    assert info["title"] == (
        "Intense Orgasm film with gorgeous Monika May from MetArt X")
    assert len(info["formats"]) == 3


def test_extract_falls_back_to_json_ld_content_url(monkeypatch):
    markup = re.sub(r"<source\b[^>]*>", "", SCENE_HTML)
    ie = plugin.MaxPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: markup,
    )

    info = ie._real_extract(SCENE_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"] == (
        "https://max.porn/get_file/13/"
        "f8af1e7ae58391ddccf8af2b8dd8454e/621000/621030/621030.mp4/")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"] == {"Referer": SCENE_URL}
