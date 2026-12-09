import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "sugardaddyporn.py"
)
SPEC = importlib.util.spec_from_file_location("sugardaddyporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def _payload():
    return {
        "tags": [
            {"name": "bi"},
            {"name": "Bi"},
            {"name": "outdoor"},
        ],
        "video": {
            "id": 1234,
            "title": "  A <em>Scene</em> &amp; More  ",
            "slug": "a-scene-and-more",
            "duration": "12:34",
            "dateRelease": "2024-05-06",
            "description": "<p>Line one<br>line two</p>",
            "mainPhoto": "https://cdn.example/main.jpg",
            "smallMainPhoto": "https://cdn.example/small.jpg",
            "models": [
                {"name": "Alex Doe", "slug": "alex-doe"},
                {"name": "Alex Doe", "slug": "alex-doe"},
                {"name": "Sam Roe", "slug": "sam-roe"},
            ],
            "schema": (
                '{"@type": "VideoObject", '
                '"url": "https://www.sugardaddyporn.com/video/a-scene-and-more", '
                '"uploadDate": "2024-05-06T00:00:00+00:00"}'
            ),
        },
        "hlsStream": "https://cdn.example/trailer/list.m3u8",
        "previewSprites": [
            {"sprite": "https://cdn.example/sprite-1.jpg"},
        ],
        "streams": [],
        "downloadStreams": [],
    }


def test_valid_urls():
    for url in (
        "https://www.sugardaddyporn.com/video/a-scene-and-more",
        "https://sugardaddyporn.com/video/a-scene-and-more",
        "http://www.sugardaddyporn.com/video/a-scene-and-more/",
    ):
        assert re.match(plugin.SugarDaddyPornIE._VALID_URL, url)


def test_rejects_non_video_urls():
    for url in (
        "https://www.sugardaddyporn.com/",
        "https://www.sugardaddyporn.com/model/alex-doe",
        "https://www.sugardaddyporn.com/embed/1234",
        "https://api.hotguysfuck.com/api/video?slug=a-scene-and-more",
    ):
        assert not re.match(plugin.SugarDaddyPornIE._VALID_URL, url)


def test_site_header_matches_catalogue():
    assert plugin.SITE_ID == "4"
    assert plugin.BASE_URL == "https://www.sugardaddyporn.com"


def test_iso_date():
    assert plugin._iso_date("2024-05-06T00:00:00+00:00") == "20240506"
    assert plugin._iso_date("May 6") is None


def test_parse_payload_metadata():
    info = plugin._parse_payload(
        _payload(), "https://www.sugardaddyporn.com/video/a-scene-and-more")

    assert info["id"] == "1234"
    assert info["display_id"] == "a-scene-and-more"
    assert info["title"] == "A Scene & More"
    assert info["uploader"] == "Sugar Daddy Porn"
    assert info["description"] == "Line one line two"
    assert info["duration"] == 754
    assert info["upload_date"] == "20240506"
    assert info["cast"] == ["Alex Doe", "Sam Roe"]
    assert info["tags"] == ["bi", "outdoor"]
    assert info["webpage_url"] == (
        "https://www.sugardaddyporn.com/video/a-scene-and-more")
    assert info["_hls_url"] == "https://cdn.example/trailer/list.m3u8"
    assert [thumb["id"] for thumb in info["thumbnails"]] == [
        "main", "small", "preview-1"]
    assert info["thumbnails"][0]["preference"] == 1


def test_parse_payload_stream_formats():
    payload = _payload()
    payload["streams"] = [{
        "url": "https://cdn.example/720.mp4",
        "quality": "720p",
        "format": "mp4",
    }]
    payload["downloadStreams"] = [{
        "url": "https://cdn.example/1080.m3u8",
        "format": "hls",
        "label": "1080p",
    }]

    formats = plugin._parse_payload(payload, "https://example/")[
        "_direct_formats"]

    assert formats[0]["url"] == "https://cdn.example/720.mp4"
    assert formats[0]["height"] == 720
    assert formats[0]["ext"] == "mp4"
    assert formats[0]["format_id"] == "http-720p"
    assert formats[1]["url"] == "https://cdn.example/1080.m3u8"
    assert formats[1]["protocol"] == "m3u8_native"
    assert formats[1]["ext"] == "mp4"
    assert formats[1]["format_id"] == "hls-1080p"


def test_parse_payload_missing_video_raises():
    with pytest.raises(plugin.ExtractorError):
        plugin._parse_payload({"error": "Not found"}, "https://example/")
    with pytest.raises(plugin.ExtractorError):
        plugin._parse_payload({"video": {"slug": "no-title"}}, "https://example/")


def test_real_extract_uses_api_and_site_header():
    ie = plugin.SugarDaddyPornIE()
    calls = {}

    def fake_json(url, video_id, **kwargs):
        calls["url"] = url
        calls["id"] = video_id
        calls["query"] = kwargs.get("query")
        calls["headers"] = kwargs.get("headers")
        return _payload()

    def fake_m3u8(hls_url, video_id, ext, **kwargs):
        calls["hls_url"] = hls_url
        return [{
            "url": "https://cdn.example/720.m3u8",
            "format_id": "hls-720p",
            "height": 720,
            "ext": "mp4",
        }]

    ie._download_json = fake_json
    ie._extract_m3u8_formats = fake_m3u8

    info = ie._real_extract(
        "https://www.sugardaddyporn.com/video/a-scene-and-more")

    assert calls["url"] == plugin.API_URL
    assert calls["id"] == "a-scene-and-more"
    assert calls["query"] == {"slug": "a-scene-and-more"}
    assert calls["headers"]["SITE"] == "4"
    assert calls["hls_url"] == "https://cdn.example/trailer/list.m3u8"
    assert info["formats"][0]["url"] == "https://cdn.example/720.m3u8"
    assert info["age_limit"] == 18
    assert "_hls_url" not in info
    assert "_direct_formats" not in info


def test_real_extract_falls_back_to_raw_hls():
    ie = plugin.SugarDaddyPornIE()
    ie._download_json = lambda *args, **kwargs: _payload()
    ie._extract_m3u8_formats = lambda *args, **kwargs: []

    info = ie._real_extract(
        "https://www.sugardaddyporn.com/video/a-scene-and-more")

    assert info["formats"][0] == {
        "url": "https://cdn.example/trailer/list.m3u8",
        "format_id": "hls",
        "ext": "mp4",
        "protocol": "m3u8_native",
        "http_headers": {
            "Referer": "https://www.sugardaddyporn.com/video/a-scene-and-more",
        },
    }
