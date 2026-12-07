import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "pornmegaload.py"
)
SPEC = importlib.util.spec_from_file_location("pornmegaload_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_18_HTML = (FIXTURES / "scene_18eighteen.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.pornmegaload.com/hd-porn-scenes/Blu-Diamond/53895/")
SCENE_18_URL = (
    "https://www.18eighteen.com/xxx-teen-videos/Megan-Salinas/39152/")


def extract(monkeypatch, url, fixture):
    ie = plugin.PornMegaloadIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / fixture).read_text(encoding="utf-8")
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(url)
    assert requested == [url]
    return info


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://pornmegaload.com/hd-porn-scenes/Blu-Diamond/53895",
    SCENE_18_URL,
    "https://www.scoreland.com/big-boob-videos/Hitomi/35528/",
    "https://www.50plusmilfs.com/hd-porn-scenes/example/123/",
])
def test_valid_url(url):
    assert re.match(plugin.PornMegaloadIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://www.pornmegaload.com/porn-models/Blu-Diamond/6968/",
    "https://www.pornmegaload.com/male-performer/Juan-Largo/8218/",
    "https://www.pornmegaload.com/hd-porn-scenes/",
    "https://example.com/hd-porn-scenes/a/1/",
])
def test_invalid_url(url):
    assert not re.match(plugin.PornMegaloadIE._VALID_URL, url)


def test_helpers():
    assert plugin._parse_duration("23:20") == 1400
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2026-11-23T16:00:00+00:00") == "20261123"
    assert plugin._upload_date("Last Week") is None
    assert plugin._clean_text("<b>Big</b>  Texas") == "Big Texas"


def test_extract_scene(monkeypatch):
    info = extract(monkeypatch, SCENE_URL, "scene.html")

    assert info["id"] == "53895"
    assert info["title"] == "Big Texas Anal"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 1400
    assert info["upload_date"] == "20261123"
    assert info["uploader"] == "Bootylicious Mag"
    assert info["cast"] == ["Blu Diamond", "Juan Largo"]
    assert "Anal" in info["tags"]
    assert info["thumbnail"] == (
        "https://cdn77.scoreuniverse.com/modeldir/data/posting/"
        "53/895/posting_53895_lg.jpg")
    assert info["description"].startswith("They say the stars at night")

    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "SD 360p", "HD 720p"]
    assert [fmt["height"] for fmt in info["formats"]] == [360, 720]
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": SCENE_URL}
        assert "/Trailers/pornmegaload/mp4/" in fmt["url"]


def test_extract_member_site_scene(monkeypatch):
    info = extract(monkeypatch, SCENE_18_URL, "scene_18eighteen.html")

    assert info["id"] == "39152"
    assert info["title"].startswith("Bitchy MILF Rocks")
    assert info["upload_date"] == "20261201"
    assert info["duration"] == 1395
    assert info["uploader"] == "Naughty Mag"
    assert info["cast"] == [
        "Megan Salinas", "Raven LeChance", "Zoey Foxx"]


def test_no_formats_raises(monkeypatch):
    ie = plugin.PornMegaloadIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: "<html></html>")

    with pytest.raises(yt_dlp.utils.ExtractorError):
        ie._real_extract(SCENE_URL)
