import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "redtube.py"
SPEC = importlib.util.spec_from_file_location("redtube_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.redtube.com/315495401",
        "http://it.redtube.com/66418",
        "https://www.redtube.com.br/103224331",
        "http://embed.redtube.com/?bgcolor=000000&id=1443286",
    ):
        match = re.match(plugin.RedTubeIE._VALID_URL, url)
        assert match, url
        assert match.group("id")


def test_valid_url_ids():
    cases = {
        "https://www.redtube.com/315495401": "315495401",
        "https://www.redtube.com.br/103224331": "103224331",
        "http://embed.redtube.com/?bgcolor=000000&id=1443286": "1443286",
    }
    for url, video_id in cases.items():
        assert re.match(plugin.RedTubeIE._VALID_URL, url).group("id") == video_id


def test_negative_urls():
    for url in (
        "https://www.redtube.com/pornstar/riley+reid",
        "https://www.redtube.com/",
        "https://www.redtube.com/not-a-number",
        "https://example.com/315495401",
    ):
        assert not re.match(plugin.RedTubeIE._VALID_URL, url), url


def test_tests_cover_supported_forms():
    urls = [test["url"] for test in plugin.RedTubeIE._TESTS]
    assert any("embed.redtube.com" in url for url in urls)
    assert any("redtube.com.br" in url for url in urls)
    assert any("it.redtube.com" in url for url in urls)


def test_media_requests_use_redtube_referer(monkeypatch):
    """The CDN returns 410 without a RedTube Referer, so extraction must set it."""
    ie = plugin.RedTubeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = (
        '<html><head><meta property="og:title" content="Test video">'
        '<meta property="og:image" content="https://cdn.example/t.jpg">'
        "</head><body><script>"
        'sources: {"720": "https://cdn.example/720.mp4"}'
        "</script></body></html>"
    )

    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: webpage)
    monkeypatch.setattr(
        ie, "_search_json_ld",
        lambda *a, **k: {"title": "Test video", "id": "265493981"})

    info = ie._real_extract("https://www.redtube.com/265493981")

    assert info["http_headers"]["Referer"] == "https://www.redtube.com/"
    assert info["formats"][0]["url"] == "https://cdn.example/720.mp4"
