import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "worldphq.py"
)
SPEC = importlib.util.spec_from_file_location("worldphq_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.worldphq.com/?video=jozwkgN4bvz&category=hardcore"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.WorldPHQIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.WorldPHQIE._VALID_URL,
        "https://worldphq.com/?category=hardcore&video=jozwkgN4bvz")
    assert not re.match(
        plugin.WorldPHQIE._VALID_URL,
        "https://www.worldphq.com/?k=skyla")


def test_real_extract_falls_back_to_direct(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.WorldPHQIE(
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
    assert info["id"] == "jozwkgN4bvz"
    assert info["formats"][0]["format_id"] == "hls"


def test_real_extract(monkeypatch):
    ie = plugin.WorldPHQIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest.startswith(
            "https://pix.worldphq.com/hls/v1/p/jozwkgN4bvz/")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-402"}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_formats)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "jozwkgN4bvz"
    assert info["title"] == "xxxteenworld - free teenie porn video 25"
    assert info["thumbnail"] == "https://pix.worldphq.com/vs/37058228.jpg"
    assert info["age_limit"] == 18
    assert info["tags"] == ["hardcore", "Doggystyle", "Blonde"]
    assert len(info["formats"]) == 1
