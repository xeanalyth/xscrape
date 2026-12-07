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
