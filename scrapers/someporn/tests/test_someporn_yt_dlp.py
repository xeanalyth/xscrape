import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "someporn.py"
)
SPEC = importlib.util.spec_from_file_location("someporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")

SCENE_URL = "https://some.porn/video/329328/damn-stepdad-you-have-a-massive-cock"


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://some.porn/embed/329328/damn-stepdad-you-have-a-massive-cock",
    "https://some.porn/gay/video/328136/let-me-fuck-the-ceos-twink-stepson",
    "https://some.porn/shemale/video/327039/test",
])
def test_valid_url(url):
    assert re.match(plugin.SomePornIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.SomePornIE._VALID_URL,
        "https://example.com/video/329328/test",
    )


def test_clean_title():
    assert plugin._clean_title(
        "Damn, stepdad you have a MASSIVE cock! | Some.Porn") == (
            "Damn, stepdad you have a MASSIVE cock!")
    assert plugin._clean_title("Some.Porn - Test Scene") == "Test Scene"
    assert plugin._clean_title("Test.Scene.mp4") == "Test.Scene"


def test_categories_and_cast():
    assert plugin._categories(SCENE_HTML) == [
        "cumshot", "old-young 18+", "Reality", "stepdad"]
    assert plugin._cast(SCENE_HTML) == ["GI Joey", "Amira Mae"]


def test_extract(monkeypatch):
    ie = plugin.SomePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    requested = []

    def fake_m3u8(url, video_id, *args, **kwargs):
        requested.append((url, video_id, kwargs.get("headers")))
        return [{
            "url": "https://cdn.example/master.m3u8",
            "ext": "mp4",
            "format_id": "hls-720p",
            "height": 720,
        }]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "329328"
    assert info["display_id"] == "damn-stepdad-you-have-a-massive-cock"
    assert info["title"] == "Damn, stepdad you have a MASSIVE cock!"
    assert info["duration"] == 480
    assert info["upload_date"] == "20261201"
    assert info["uploader"] == "Perved Family"
    assert info["uploader_id"] == "perved-family"
    assert info["uploader_url"] == (
        "https://some.porn/channels/perved-family")
    assert info["age_limit"] == 18
    assert info["thumbnail"] == (
        "https://thumbs.some.porn/mP/g1/u_/RO/R/screens/000.jpg")
    assert info["categories"] == [
        "cumshot", "old-young 18+", "Reality", "stepdad"]
    assert info["cast"] == ["GI Joey", "Amira Mae"]
    assert info["formats"][0]["height"] == 720
    assert requested[0][0] == (
        "https://s.cdn3x.com/get-playlist?id=329328&q=720p")
    assert requested[0][1] == "329328"
    assert requested[0][2]["Referer"] == SCENE_URL


def test_embed_uses_watch_url(monkeypatch):
    ie = plugin.SomePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_download(url, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda *args, **kwargs: [{"url": "https://cdn.example/master.m3u8"}],
    )

    info = ie._real_extract(
        "https://some.porn/embed/329328/"
        "damn-stepdad-you-have-a-massive-cock"
    )

    assert requested == [SCENE_URL]
    assert info["webpage_url"] == SCENE_URL


def test_hls_retries_transient_errors(monkeypatch):
    ie = plugin.SomePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    calls = []
    delays = []

    def flaky_m3u8(url, video_id, *args, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise plugin.ExtractorError("HTTP Error 502: Bad Gateway")
        return [{"url": "https://cdn.example/master.m3u8", "height": 720}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", flaky_m3u8)
    monkeypatch.setattr(
        ie, "_sleep", lambda delay, *a, **k: delays.append(delay))

    info = ie._real_extract(SCENE_URL)

    assert len(calls) == 2
    assert delays == [5]
    assert info["formats"][0]["height"] == 720


def test_hls_retries_are_bounded(monkeypatch):
    ie = plugin.SomePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    calls = []
    delays = []

    def always_404(url, video_id, *args, **kwargs):
        calls.append(url)
        raise plugin.ExtractorError("HTTP Error 404: Not Found")

    monkeypatch.setattr(ie, "_extract_m3u8_formats", always_404)
    monkeypatch.setattr(
        ie, "_sleep", lambda delay, *a, **k: delays.append(delay))

    with pytest.raises(plugin.ExtractorError, match="404"):
        ie._real_extract(SCENE_URL)

    assert len(calls) == plugin._HLS_RETRY_ATTEMPTS
    assert delays == [5, 15]


def test_hls_does_not_retry_permanent_errors(monkeypatch):
    ie = plugin.SomePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    calls = []

    def bad_request(url, video_id, *args, **kwargs):
        calls.append(url)
        raise plugin.ExtractorError("HTTP Error 400: Bad Request")

    monkeypatch.setattr(ie, "_extract_m3u8_formats", bad_request)
    monkeypatch.setattr(ie, "_sleep", lambda *a, **k: None)

    with pytest.raises(plugin.ExtractorError, match="400"):
        ie._real_extract(SCENE_URL)

    assert len(calls) == 1
