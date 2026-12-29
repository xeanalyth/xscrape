import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "extrememoviepass.py"
)
FIXTURE = Path(__file__).parent / "fixtures" / "tokenize_scene.json"
SPEC = importlib.util.spec_from_file_location(
    "extrememoviepass_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SCENE_URL = (
    "https://allthoseboobs.com/videos/carmen-screws-with-dildo")


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://www.allthoseboobs.com/videos/carmen-screws-with-dildo",
    "https://extrememoviepass.com/videos/carmen-screws-with-dildo",
    "https://vidzflix.com/videos/carmen-screws-with-dildo/",
    "https://deep-throat.tv/videos/carmen-screws-with-dildo?ref=1",
    "https://realporn.xxx/videos/carmen-screws-with-dildo#top",
])
def test_valid_url(url):
    assert re.match(plugin.ExtremeMoviePassIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://example.com/videos/carmen-screws-with-dildo",
    "https://allthoseboobs.com/models/carmen-collins",
    "https://allthoseboobs.com/t7/scenes/atb_carmen_01_vids.html",
])
def test_invalid_url(url):
    assert not re.match(plugin.ExtremeMoviePassIE._VALID_URL, url)


def test_extract_uses_tokenize_api_and_hls(monkeypatch):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    calls = {}

    ie = plugin.ExtremeMoviePassIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_json(url, video_id, **kwargs):
        calls["url"] = url
        calls["video_id"] = video_id
        calls["kwargs"] = kwargs
        return data

    def fake_m3u8(url, video_id, ext, **kwargs):
        calls["hls"] = url
        calls["hls_ext"] = ext
        calls["hls_kwargs"] = kwargs
        return [{
            "url": "https://content.vidzflix.yypcdn.com/240p/playlist.m3u8",
            "ext": "mp4",
            "height": 240,
            "format_id": "hls-240",
        }]

    monkeypatch.setattr(ie, "_download_json", fake_json)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)

    info = ie._real_extract(SCENE_URL)

    assert calls["url"] == (
        "https://allthoseboobs.com/api/scenes/tokenize/"
        "carmen-screws-with-dildo?tokenize=videos")
    assert calls["video_id"] == "carmen-screws-with-dildo"
    assert calls["kwargs"]["headers"]["Referer"] == SCENE_URL
    assert calls["hls"] == data["hls_playlist"]
    assert calls["hls_ext"] == "mp4"
    assert calls["hls_kwargs"]["headers"]["Referer"] == SCENE_URL

    assert info["id"] == "carmen-screws-with-dildo"
    assert info["title"] == "Carmen screws with dildo"
    assert info["description"] == "Atb Carmen-01"
    assert info["upload_date"] == "20260915"
    assert info["duration"] == 944
    assert info["thumbnail"] == (
        "https://thumbs.vidzflix.yppcdn.com/6/a/3/d/c/"
        "6a3dca684d4d7/poster_20008.jpg")
    assert info["cast"] == ["Carmen Collins", "Cindy Dollar"]
    assert info["tags"] == [
        "Babes", "Big Boobs", "Big Breast", "Big Tit", "Boobs",
        "Czech", "Masturbation", "Movies", "Nipples", "Nude", "Teen",
    ]
    assert info["age_limit"] == 18
    assert info["formats"][0]["height"] == 240
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL


def test_extract_rejects_missing_playlist(monkeypatch):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["hls_playlist"] = None
    ie = plugin.ExtremeMoviePassIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_json", lambda *a, **k: data)

    with pytest.raises(ExtractorError):
        ie._real_extract(SCENE_URL)
