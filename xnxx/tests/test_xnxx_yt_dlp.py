import importlib.util
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xnxx.py"
SPEC = importlib.util.spec_from_file_location("xnxx_plugin", PLUGIN)
xnxx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xnxx)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "ytdlp_video.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "ytdlp_embed.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
PLAYER_JSON = json.loads(
    (FIXTURES / "ytdlp_getvideo.json").read_text(encoding="utf-8"))

VIDEO_URL = "https://www.xnxx.com/video-55awb78/skyrim_test_video"
MODEL_URL = "https://www.xnxx.com/video-1ivs5yd9/step_dad_proves_i_m_not_a_lesbian_-_familytherapy"


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


@pytest.fixture
def extractor(monkeypatch):
    ydl = YoutubeDL({"quiet": True, "no_warnings": True})
    ie = xnxx.XNXXIE(ydl)
    page_calls = []
    api_calls = []
    m3u8_calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        page_calls.append(url)
        return VIDEO_HTML, FakeURLHandle(
            "https://www.xnxx.com/video-55awb78/skyrim_test_video")

    def fake_json(url, video_id, *args, **kwargs):
        api_calls.append((url, video_id, kwargs))
        return PLAYER_JSON

    def fake_m3u8(url, video_id, *args, **kwargs):
        m3u8_calls.append((url, kwargs.get("m3u8_id")))
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id"),
            "ext": "mp4",
            "height": 720,
            "vcodec": "h264",
            "acodec": "aac",
        }]

    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    return ie, page_calls, api_calls, m3u8_calls


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://xnxx.com/video-55awb78/skyrim_test_video",
    "https://www.xnxx.com/video55awb78/skyrim_test_video",
    "https://www.xnxx.com/video.55awb78/skyrim_test_video",
    "https://www.xnxx.com/video-55awb78",
    "https://video.xnxx.com/video1135332/lida_naked_funny_actress_5_",
    "https://www.xnxx.com/embedframe/55awb78",
    "https://www.xnxx.es/video-55awb78/skyrim_test_video",
    "https://www.xnxx.gold/video-55awb78/skyrim_test_video",
    "https://www.xnxx3.com/video-55awb78/",
])
def test_suitable_urls(url):
    assert xnxx.XNXXIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.xnxx.com/",
    "https://www.xnxx.com/search/teen",
    "https://www.xnxx.com/pornstar/alex-adams",
    "https://example.com/video-55awb78/skyrim_test_video",
])
def test_unsuitable_urls(url):
    assert not xnxx.XNXXIE.suitable(url)


def test_embed_and_mirror_extractor():
    assert xnxx.XNXXEmbedIE.suitable("https://www.xnxx.com/embedframe/55awb78")
    assert xnxx.XNXXEmbedIE.suitable(
        "https://www.xnxx.es/video-55awb78/skyrim_test_video")
    assert xnxx.XNXXEmbedIE.suitable(
        "https://www.xnxx.gold/video-55awb78/skyrim_test_video")
    assert xnxx.XNXXEmbedIE.suitable(
        "https://www.xnxx.com/video.55awb78/skyrim_test_video")
    assert not xnxx.XNXXEmbedIE.suitable(VIDEO_URL)
    assert xnxx.XNXXEmbedIE.ie_key() == "XNXXEmbed"


def test_embed_extractor_delegates_to_same_logic(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor
    embed_ie = xnxx.XNXXEmbedIE(ie._downloader)
    embed_ie._download_webpage_handle = ie._download_webpage_handle
    embed_ie._download_json = ie._download_json
    embed_ie._extract_m3u8_formats = ie._extract_m3u8_formats

    info = embed_ie._real_extract(
        "https://www.xnxx.com/embedframe/55awb78")

    assert info["id"] == "55awb78"
    assert info["title"] == "Skyrim Test Video"
    assert info["formats"]


def test_extracts_current_player_payload(extractor):
    ie, page_calls, api_calls, m3u8_calls = extractor

    info = ie._real_extract(VIDEO_URL)

    assert page_calls == ["https://www.xnxx.com/video-55awb78/x"]
    assert api_calls
    assert api_calls[0][0] == (
        "https://www.xnxx.com/html5player/getvideo/55awb78/21")
    assert api_calls[0][1] == "55awb78"
    assert m3u8_calls

    assert info["id"] == "55awb78"
    assert info["title"] == "Skyrim Test Video"
    assert info["duration"] == 469
    assert info["upload_date"] == "20140801"
    assert isinstance(info["timestamp"], int)
    assert info["uploader"] == "glurp"
    assert info["uploader_id"] == "9120052"
    assert info["uploader_url"] == "https://www.xnxx.com/porn-maker/glurp"
    assert info["cast"] == []
    assert info["age_limit"] == 18
    assert info["view_count"] == 771321
    assert info["like_count"] == 177
    assert info["dislike_count"] == 58
    assert info["comment_count"] == 8
    assert "skyrim" in info["tags"]
    assert "toons" in info["categories"]
    assert info["webpage_url"] == (
        "https://www.xnxx.com/video-55awb78/skyrim_test_video")
    assert any("xn_12_t.jpg" in thumb["url"] for thumb in info["thumbnails"])
    assert any("mozaique_full.jpg" in thumb["url"] for thumb in info["thumbnails"])
    assert len(info["formats"]) == 3
    assert {fmt["format_id"] for fmt in info["formats"]} == {
        "hls", "http-high", "http-low"}
    assert all(
        fmt.get("http_headers", {}).get("Referer")
        for fmt in info["formats"])


def test_embedframe_url_is_normalised_to_video_page(extractor):
    ie, page_calls, _api_calls, _m3u8_calls = extractor

    info = ie._real_extract("https://www.xnxx.com/embedframe/55awb78")

    assert page_calls == ["https://www.xnxx.com/video-55awb78/x"]
    assert info["id"] == "55awb78"
    assert info["formats"]


def test_inline_embed_formats_are_used(extractor):
    ie, _page_calls, api_calls, m3u8_calls = extractor

    formats = ie._extract_inline_formats(
        EMBED_HTML, "55awb78", "https://www.xnxx.com/embedframe/55awb78")

    assert not api_calls
    assert m3u8_calls
    assert {fmt["format_id"] for fmt in formats} == {
        "hls", "http-low", "http-high"}
    assert any(fmt["format_id"] == "hls" for fmt in formats)


def test_extracts_cast_from_video_models(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor

    def fake_handle(url, video_id, *args, **kwargs):
        return MODEL_HTML, FakeURLHandle(url)

    ie._download_webpage_handle = fake_handle

    info = ie._real_extract(MODEL_URL)

    assert info["id"] == "1ivs5yd9"
    assert info["title"] == "Step Dad Proves I'm Not A Lesbian - FamilyTherapy"
    assert info["cast"] == ["Alex Adams", "Myra Moans"]
    assert info["uploader"] == "alex_adams"
    assert info["duration"] == 594
    assert "POV" in info["tags"]
    assert info["age_limit"] == 18


def test_no_formats_raises(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor

    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        "<html></html>", FakeURLHandle(url))
    ie._download_json = lambda *args, **kwargs: {}

    with pytest.raises(ExtractorError, match="No video formats found"):
        ie._real_extract(VIDEO_URL)
