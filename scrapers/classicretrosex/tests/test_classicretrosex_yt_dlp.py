import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "classicretrosex.py"
)
SPEC = importlib.util.spec_from_file_location(
    "classicretrosex_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.classicretrosex.com/?v=CYSGQxpWVEG&cat=babes")
RELATED_URL = (
    "https://www.classicretrosex.com/c/?"
    "g=example&t=41326&i=74425235&c=babes")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.ClassicRetroSexIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.ClassicRetroSexIE._VALID_URL,
        "https://classicretrosex.com/?cat=babes&v=CYSGQxpWVEG")
    assert re.match(plugin.ClassicRetroSexIE._VALID_URL, RELATED_URL)
    assert not re.match(
        plugin.ClassicRetroSexIE._VALID_URL,
        "https://www.classicretrosex.com/?search=teen")


def test_real_extract_falls_back_to_direct(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.ClassicRetroSexIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))

    def blocked(url, video_id, *args, **kwargs):
        raise ExtractorError("HTTP Error 403")

    monkeypatch.setattr(ie, "_download_webpage", blocked)
    monkeypatch.setattr(
        ie, "_download_direct",
        lambda url, video_id: fixture("scene.html"))
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda manifest, video_id, ext, **kwargs: [
            {"url": manifest, "ext": "mp4", "format_id": "hls"}])

    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "CYSGQxpWVEG"
    assert info["formats"][0]["format_id"] == "hls"


def test_real_extract(monkeypatch):
    ie = plugin.ClassicRetroSexIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest.startswith(
            "https://pic.classicretrosex.com/hls/v1/p/CYSGQxpWVEG/")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-720"}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_formats)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "CYSGQxpWVEG"
    assert info["title"] == (
        "Xxxteenworld - Free Teen Pornography Movie 27")
    assert info["thumbnail"] == (
        "https://pic.classicretrosex.com/vs/58578868.jpg")
    assert info["duration"] == 468
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["tags"] == [
        "babes", "Blowjob", "Babe", "Brunette", "Cumshot"]
    assert len(info["formats"]) == 1


def test_related_url_uses_gid(monkeypatch):
    ie = plugin.ClassicRetroSexIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda *args, **kwargs: [
            {"url": "https://example.test/master.m3u8", "ext": "mp4"}])

    info = ie._real_extract(RELATED_URL)
    assert info["id"] == "example"
