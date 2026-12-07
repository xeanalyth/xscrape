import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "definebabe.py"
)
SPEC = importlib.util.spec_from_file_location("definebabe_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://www.definebabe.com/video/2us2/"
    "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-"
    "Stockings-On/"
)


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.DefineBabeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://definebabe.com/video/2us2/"
    "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-Stockings-On/",
    "https://www.definebabe.com/video/2us2/"
    "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-Stockings-On",
])
def test_suitable_urls(url):
    assert plugin.DefineBabeIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.definebabe.com/video/",
    "https://www.definebabe.com/models/lw32/Miley-Miles/",
    "https://example.com/video/2us2/Naughty-Blonde-Girl/",
])
def test_unsuitable_urls(url):
    assert not plugin.DefineBabeIE.suitable(url)


def test_helpers():
    assert plugin._parse_duration("44:54") == 2694
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._parse_duration("") is None
    assert plugin._format_height("720p") == 720
    assert plugin._format_height("480p") == 480
    assert plugin._format_height("") is None
    assert plugin._split_names("a, b,,a") == ["a", "b"]


def test_player_file(extractor):
    ie, _ = extractor
    assert ie._player_file(VIDEO_HTML) == (
        "[720p]//www.definebabe.com/player/get_video.php?q=720p,"
        "[480p]//www.definebabe.com/player/get_video.php?q=480p")


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "2us2"
    assert info["display_id"] == (
        "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-"
        "Stockings-On")
    assert info["title"] == (
        "Naughty blonde girl Miley Miles gets fucked with her red "
        "stockings on")
    assert info["duration"] == 2694
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://s3.definebabe.com/t/6/407/"
        "30efde77b1c87378106682bc33db8a37_big.webp")
    assert info["uploader"] == "MYLF"
    assert info["uploader_url"] == "https://www.definebabe.com/reviews/Mylf/"
    assert info["cast"] == ["miley miles"]
    assert info["tags"] == [
        "blowjob", "doggystyle", "cowgirl", "reverse cowgirl",
        "missionary", "natural tits", "cumshot", "blonde", "facial",
        "masturbation", "fingering", "pov",
    ]
    assert info["upload_date"] is None
    assert info["timestamp"] is None

    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "480p"]
    assert info["formats"][0]["url"] == (
        "https://www.definebabe.com/player/get_video.php?q=720p")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["height"] == 720
    assert info["formats"][1]["height"] == 480
    assert info["formats"][0]["http_headers"]["Referer"] == VIDEO_URL
    assert requested == [VIDEO_URL]


def test_unlabelled_and_relative_player_urls(extractor):
    ie, _ = extractor
    file_value = (
        "//www.definebabe.com/player/get_video.php?q=720p,"
        "//cdn.example/video.mp4")
    formats = ie._formats_from_playerjs(file_value, VIDEO_URL)

    assert [fmt["format_id"] for fmt in formats] == ["720p", "format-1"]
    assert formats[0]["url"].startswith("https://www.definebabe.com/")
    assert formats[1]["ext"] == "mp4"
    assert formats[1].get("height") is None


def test_direct_source_fallback(monkeypatch):
    ie = plugin.DefineBabeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = VIDEO_HTML.replace(
        "new Playerjs({",
        "new SomethingElse({")
    webpage = re.sub(
        r"<script>.*?</script>", "", webpage, flags=re.S)
    webpage += (
        '<video controls><source src="//cdn.example/video.mp4" '
        'type="video/mp4"></video>')
    monkeypatch.setattr(ie, "_download_webpage", lambda *args, **kwargs: webpage)

    info = ie._real_extract(VIDEO_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"] == "https://cdn.example/video.mp4"
    assert info["formats"][0]["ext"] == "mp4"


def test_no_formats_raises(monkeypatch):
    ie = plugin.DefineBabeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = re.sub(r"<script>.*?</script>", "", VIDEO_HTML, flags=re.S)
    monkeypatch.setattr(ie, "_download_webpage", lambda *args, **kwargs: webpage)

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)
