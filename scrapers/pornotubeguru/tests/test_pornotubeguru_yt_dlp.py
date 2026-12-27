import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "pornotubeguru.py"
)
SPEC = importlib.util.spec_from_file_location(
    "pornotubeguru_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.pornotubeguru.com/?v=OxNG97jD7Ns&c=bisexual"
RELATED_URL = (
    "https://www.pornotubeguru.com/c/?"
    "g=example&t=25800&i=40231200&c=bisexual")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.PornoTubeguruIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.PornoTubeguruIE._VALID_URL,
        "https://pornotubeguru.com/?c=bisexual&v=OxNG97jD7Ns")
    assert re.match(plugin.PornoTubeguruIE._VALID_URL, RELATED_URL)
    assert not re.match(
        plugin.PornoTubeguruIE._VALID_URL,
        "https://www.pornotubeguru.com/?search=teen")


def test_real_extract_falls_back_to_direct(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.PornoTubeguruIE(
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
    assert info["id"] == "OxNG97jD7Ns"
    assert info["formats"][0]["format_id"] == "hls"


def test_real_extract_uses_solver_after_challenge(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.PornoTubeguruIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))

    def challenged(url, video_id, *args, **kwargs):
        return "<html><title>Just a moment...</title></html>"

    def blocked(url, video_id):
        raise ExtractorError("HTTP Error 403")

    monkeypatch.setattr(ie, "_download_webpage", challenged)
    monkeypatch.setattr(ie, "_download_direct", blocked)
    monkeypatch.setattr(
        plugin, "_solver_page",
        lambda url, proxy: fixture("scene.html"))
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda manifest, video_id, ext, **kwargs: [
            {"url": manifest, "ext": "mp4", "format_id": "hls"}])

    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "OxNG97jD7Ns"
    assert info["formats"][0]["format_id"] == "hls"


def test_real_extract(monkeypatch):
    ie = plugin.PornoTubeguruIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest.startswith(
            "https://i.pornotubeguru.com/hls/v1/p/OxNG97jD7Ns/")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-720"}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_formats)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "OxNG97jD7Ns"
    assert info["title"] == (
        "young amateur teenage bisex threesome - boy boy girl")
    assert info["thumbnail"] == (
        "https://i.pornotubeguru.com/vs/55448899.jpg")
    assert info["duration"] == 424
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["tags"] == ["bisexual", "Teen", "Blowjob"]
    assert len(info["formats"]) == 1


def test_related_url_uses_gid(monkeypatch):
    ie = plugin.PornoTubeguruIE(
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
