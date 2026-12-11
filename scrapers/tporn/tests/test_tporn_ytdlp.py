import importlib.util
import os
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "tporn.py"
)
SPEC = importlib.util.spec_from_file_location("tporn_plugin", PLUGIN)
tporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tporn)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
VIDEO_URL = (
    "https://tporn.xxx/en/video/49291410/"
    "deliverance-hot-wife-interrogation-episode-872/"
)
EMBED_URL = "https://videopornl.com/embed/3762805/?promo=33991"


@pytest.fixture
def extractor():
    return tporn.TpornIE(YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.tporn.xxx/en/video/49291410/deliverance-hot-wife/",
    "https://tporn.xxx/video/49291410/foo/",
    "http://tporn.xxx/en/video/1/x/",
])
def test_suitable_urls(url):
    assert tporn.TpornIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://tporn.xxx/",
    "https://tporn.xxx/en/search/foo/1/",
    "https://tporn.xxx/en/pornstars/rocco-siffredi/popular-now/1/",
    "https://example.com/en/video/1/x/",
])
def test_unsuitable_urls(url):
    assert not tporn.TpornIE.suitable(url)


def test_json_ld_video():
    ld = tporn._json_ld_video(VIDEO_HTML)
    assert ld["embedUrl"] == EMBED_URL
    assert ld["uploadDate"].startswith("2026-12-07")


def test_extract_returns_url_result(extractor, monkeypatch):
    monkeypatch.setattr(
        extractor, "_download_webpage", lambda *args, **kwargs: VIDEO_HTML)
    info = extractor._real_extract(VIDEO_URL)
    assert info["_type"] == "url"
    assert info["url"] == EMBED_URL


def test_extract_missing_embed(extractor, monkeypatch):
    monkeypatch.setattr(
        extractor, "_download_webpage", lambda *args, **kwargs: "<html></html>")
    from yt_dlp.utils import ExtractorError
    with pytest.raises(ExtractorError):
        extractor._real_extract(VIDEO_URL)


MANYSEX_URL = "https://manysex.tube/embed/3197053/?promo=33991"
MANYSEX_VIDEO_URL = "https://videomanysex.com/embed/3197053/?promo=33991"
MANYSEX_ENCODED = (
    "L2dldF9maWxlLz\u0415vNzNm\u041cT\u041c5YzczOWRmZjU2ZWUyOWZl"
    "\u041cjRkZDUzNzc5ZDRl\u041cTVlZDNlOGQxLz\u041cxOTcw\u041cD"
    "\u0410v\u041cz\u04155Nz\u04101\u041cy8z\u041cTk3\u041cDUzLm1w"
    "N\u04218,ZD00OD\u0410mYnI9\u041cTQyJnRpPT\u04153OTY3\u041cjg2"
    "\u041cT\u0415~"
)


@pytest.fixture
def manysex_extractor():
    return tporn.ManysexIE(YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    MANYSEX_URL,
    MANYSEX_VIDEO_URL,
    "https://manysex.com/video/3197053/some-slug/",
    "http://www.manysex.tube/embed/1/",
])
def test_manysex_suitable_urls(url):
    assert tporn.ManysexIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://tporn.xxx/en/video/49291410/x/",
    "https://manysex.tube/",
    "https://example.com/embed/1/",
])
def test_manysex_unsuitable_urls(url):
    assert not tporn.ManysexIE.suitable(url)


def test_base164_decode():
    decoded = tporn._base164_decode(MANYSEX_ENCODED)
    assert decoded.startswith("/get_file/1/")
    assert decoded.endswith("3197053.mp4/?d=480&br=142&ti=1796728611")


def test_manysex_extract(manysex_extractor, monkeypatch):
    metadata = {
        "video": {
            "video_id": "3197053",
            "title": "Blonde Small Tits Russian Teen (18+)",
            "duration": "8:00",
            "post_date": "2025-02-24 01:42:25",
            "thumb": "https://mstn.example/thumb.jpg",
            "user": {"username": "James James"},
            "channel": {"title": "MonsterMales"},
            "models": {"24117": {"title": "Timo Hardy"}},
            "tags": {"735": {"title": "anal fuck"}},
            "categories": [{"title": "POV"}],
        },
    }
    files = [{"video_url": MANYSEX_ENCODED}]
    calls = {}

    def fake_json(url, video_id, **kwargs):
        calls[url] = kwargs
        return metadata if "api/json/video" in url else files

    monkeypatch.setattr(manysex_extractor, "_download_json", fake_json)
    monkeypatch.setattr(
        manysex_extractor, "_extract_m3u8_formats",
        lambda *args, **kwargs: [{
            "format_id": "hls-480", "url": args[0], "ext": "mp4",
        }])

    info = manysex_extractor._real_extract(MANYSEX_URL)

    assert info["id"] == "3197053"
    assert info["title"] == "Blonde Small Tits Russian Teen (18+)"
    assert info["duration"] == 480
    assert info["cast"] == ["Timo Hardy"]
    assert info["tags"] == ["anal fuck", "POV"]
    assert info["channel"] == "MonsterMales"
    assert info["formats"][0]["http_headers"]["Referer"] == (
        "https://manysex.tube/")
    assert ("https://manysex.tube/api/json/video/86400/3000000/"
            "3197000/3197053.json") in calls
    assert calls["https://manysex.tube/api/videofile.php"]["query"] == {
        "video_id": "3197053", "lifetime": "86400000"}
