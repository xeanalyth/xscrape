import importlib.util
import os
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "alohatube.py"
)
SPEC = importlib.util.spec_from_file_location("alohatube_plugin", PLUGIN)
alohatube = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(alohatube)

TARGET_URL = (
    "https://www.3movs.com/videos/469730/"
    "skinny-big-tits-hot-cute-teen-stepsister-fucked-in-the-shower/"
    "?site_id=002319"
)
OUT_URL = (
    "https://www.alohatube.com/ktm/view.cgi?gid=240255123"
    "&u=" + TARGET_URL
)


@pytest.fixture
def extractor():
    return alohatube.AlohatubeIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    OUT_URL,
    "https://alohatube.com/ktm/view.cgi?gid=1&u=https://example.com/v/1",
    "http://www.alohatube.com/ktm/view.cgi?gid=1&u=https://example.com/v/1",
])
def test_suitable_urls(url):
    assert alohatube.AlohatubeIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.alohatube.com/",
    "https://www.alohatube.com/top/",
    "https://www.alohatube.com/new/2/",
    "https://example.com/ktm/view.cgi?gid=1&u=https://example.com/v/1",
])
def test_unsuitable_urls(url):
    assert not alohatube.AlohatubeIE.suitable(url)


def test_decode_target():
    assert alohatube.decode_target(OUT_URL) == TARGET_URL
    assert alohatube.decode_target(
        "https://www.alohatube.com/top/") is None
    assert alohatube.decode_target(
        "https://www.alohatube.com/ktm/view.cgi?gid=1&u=javascript:alert(1)"
    ) is None


def test_extract_returns_url_result(extractor):
    info = extractor._real_extract(OUT_URL)
    assert info["_type"] == "url"
    assert info["url"] == TARGET_URL


def test_extract_direct_media(extractor):
    url = (
        "https://www.alohatube.com/ktm/view.cgi?gid=7"
        "&u=https://cdn.example/video.mp4"
    )
    info = extractor._real_extract(url)
    assert info["id"] == "7"
    assert info["url"] == "https://cdn.example/video.mp4"
    assert info["ext"] == "mp4"


def test_extract_rejects_invalid_payload(extractor):
    with pytest.raises(ExtractorError):
        extractor._real_extract(
            "https://www.alohatube.com/ktm/view.cgi?gid=1&u=bad")


def test_extractor_does_not_download(extractor):
    def fail(*args, **kwargs):
        raise AssertionError("Alohatube extractor must not perform network I/O")

    extractor._download_webpage = fail
    extractor._download_json = fail
    info = extractor._real_extract(OUT_URL)
    assert info["url"] == TARGET_URL


def test_resolves_gid_only_redirect(extractor, monkeypatch):
    class Response:
        url = TARGET_URL

        def close(self):
            pass

    captured = {}

    def fake_request(request, video_id, **kwargs):
        captured["url"] = request.url
        captured["method"] = request.method
        return Response()

    monkeypatch.setattr(extractor, "_request_webpage", fake_request)
    url = "https://www.alohatube.com/ktm/view.cgi?gid=240255123"
    info = extractor._real_extract(url)
    assert captured == {"url": url, "method": "HEAD"}
    assert info["_type"] == "url"
    assert info["url"] == TARGET_URL
