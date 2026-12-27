import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "justsextube.py"
)
SPEC = importlib.util.spec_from_file_location("justsextube_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.justsextube.com/?video=pYEQLRpJFzo&c=bisexual"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.JustSexTubeIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.JustSexTubeIE._VALID_URL,
        "https://justsextube.com/?c=bisexual&video=pYEQLRpJFzo")
    assert re.match(
        plugin.JustSexTubeIE._VALID_URL,
        "https://www.justsextube.com/c/?g=sFWd4V2cpJWPjZCeqlnQ3dXZJ"
        "NEOx1zblRWa29zL&t=239042&i=104136036&c=bisexual")
    assert not re.match(
        plugin.JustSexTubeIE._VALID_URL,
        "https://www.justsextube.com/?q=young")


def test_real_extract_falls_back_to_direct(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.JustSexTubeIE(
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
    assert info["id"] == "pYEQLRpJFzo"
    assert info["formats"][0]["format_id"] == "hls"


def test_real_extract(monkeypatch):
    ie = plugin.JustSexTubeIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    def fake_formats(manifest, video_id, ext, **kwargs):
        assert manifest.startswith(
            "https://dl.justsextube.com/hls/v1/p/pYEQLRpJFzo/")
        return [{"url": manifest, "ext": "mp4", "format_id": "hls-402"}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_formats)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "pYEQLRpJFzo"
    assert info["title"] == (
        "young amateur teen bisex threesome - boy stud girl")
    assert info["thumbnail"] == "https://dl.justsextube.com/vs/55448899.jpg"
    assert info["age_limit"] == 18
    assert info["duration"] == 424
    assert info["tags"] == [
        "bisexual", "Small Tits", "Bisexual Male", "Teen",
        "Handjob", "Blowjob", "Threesome", "Czech"]
    assert len(info["formats"]) == 1
