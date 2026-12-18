import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "camsoda.py")
SPEC = importlib.util.spec_from_file_location("camsoda_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_URL = (
    "https://www.camsoda.com/porn/video/"
    "kyler_quinn_loves_big_black_cock")
CLIP_URL = (
    "https://www.camsoda.com/jessiemegan/media/"
    "flash-tits-in-public/6179272")
PAID_CLIP_URL = (
    "https://www.camsoda.com/jessiemegan/media/"
    "squirt-in-you/12776196")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def ie(cls):
    return cls(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_urls():
    assert re.match(plugin.CamsodaVideoIE._VALID_URL, VIDEO_URL)
    assert not re.match(plugin.CamsodaClipIE._VALID_URL, VIDEO_URL)
    assert re.match(plugin.CamsodaClipIE._VALID_URL, CLIP_URL)
    assert re.match(plugin.CamsodaClipIE._VALID_URL, PAID_CLIP_URL)
    assert not re.match(plugin.CamsodaVideoIE._VALID_URL, CLIP_URL)


def test_free_video_extract(monkeypatch):
    extractor = ie(plugin.CamsodaVideoIE)
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: fixture("porn_scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest == (
            "https://public-media.livemediahost.com/media/"
            "exclusive-videos/720/index.m3u8")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-720"}]

    monkeypatch.setattr(extractor, "_extract_m3u8_formats", fake_formats)
    info = extractor._real_extract(VIDEO_URL)

    assert info["id"] == "720"
    assert info["title"] == "Kyler Quinn Loves Big Black Cock"
    assert info["duration"] == 598
    assert info["upload_date"] == "20240306"
    assert info["thumbnail"].endswith("/exclusive-videos/720/thumb_20240306211955.jpg")
    assert info["age_limit"] == 18
    assert "BBC" in info["tags"]
    assert info["cast"] == ["Kyler Quinn", "BrickZilla"]
    assert info["formats"][0]["format_id"] == "hls-720"


def test_free_clip_extract(monkeypatch):
    extractor = ie(plugin.CamsodaClipIE)
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: fixture("media_scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest.startswith(
            "https://vodedge1-ord.livemediahost.com/media/user/"
            "videos/6179272/6179272.mp4/index.m3u8")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-720"}]

    monkeypatch.setattr(extractor, "_extract_m3u8_formats", fake_formats)
    info = extractor._real_extract(CLIP_URL)

    assert info["id"] == "6179272"
    assert info["title"] == "FLASH TITS IN PUBLIC"
    assert info["duration"] == 67
    assert info["upload_date"] == "20211126"
    assert info["uploader"] == "JessieMegan"
    assert info["uploader_id"] == "jessiemegan"
    assert info["age_limit"] == 18
    assert info["http_headers"]["Referer"] == CLIP_URL
    assert info["formats"][0]["format_id"] == "hls-720"


def test_paid_clip_is_rejected(monkeypatch):
    extractor = ie(plugin.CamsodaClipIE)
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: fixture("clip_paid.html"))

    with pytest.raises(ExtractorError) as excinfo:
        extractor._real_extract(PAID_CLIP_URL)
    assert "token-priced" in str(excinfo.value)
