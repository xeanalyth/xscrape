import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN_DIR = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor")
EMP_SPEC = importlib.util.spec_from_file_location(
    "empflix_yt_dlp", PLUGIN_DIR / "empflix.py")
emp = importlib.util.module_from_spec(EMP_SPEC)
EMP_SPEC.loader.exec_module(emp)
TNA_SPEC = importlib.util.spec_from_file_location(
    "tnaflix_yt_dlp", PLUGIN_DIR / "tnaflix.py")
tna = importlib.util.module_from_spec(TNA_SPEC)
TNA_SPEC.loader.exec_module(tna)

EMP_FIXTURES = Path(__file__).parent / "fixtures" / "empflix"
EMP_SCENE_URL = (
    "https://www.empflix.com/fr/bigcock-porn/"
    "sexy-petite-blonde-teen-piper-perri/video1840439"
    "?utm_medium=organic&utm_source=yasmartcamera")


def emp_fixture(name):
    return (EMP_FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return emp.EMPFlixIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_emp_valid_urls():
    cases = [
        (EMP_SCENE_URL, {"id": "1840439",
                         "display_id": "sexy-petite-blonde-teen-piper-perri"}),
        (
            "https://www.empflix.com/bigcock-porn/slug/video562296",
            {"id": "562296", "display_id": "slug"},
        ),
        (
            "https://www.empflix.com/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://www.empflix.com/fr/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://player.empflix.com/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://www.empflix.com/videos/Amateur-Finger-Fuck-33051.html",
            {"legacy_id": "33051"},
        ),
    ]
    for url, expected in cases:
        match = re.match(emp.EMPFlixIE._VALID_URL, url)
        assert match, url
        for key, value in expected.items():
            assert match.group(key) == value


def test_emp_invalid_urls():
    for url in (
        "https://www.empflix.com/",
        "https://www.empflix.com/search?what=piper",
        "https://www.empflix.com/profile/Riley-Reid",
        "https://www.tnaflix.com/bigcock-porn/slug/video1840439",
        "https://example.com/bigcock-porn/slug/video1840439",
    ):
        assert not re.match(emp.EMPFlixIE._VALID_URL, url), url


def test_emp_real_extract(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: emp_fixture("scene.html"))

    info = ie._real_extract(EMP_SCENE_URL)

    assert info["id"] == "1840439"
    assert info["display_id"] == "sexy-petite-blonde-teen-piper-perri"
    assert info["title"] == "Sexy Petite Blonde Teen Piper Perri"
    assert info["description"] == "Sexy Petite Blonde Teen Piper Perri"
    assert info["duration"] == 480
    assert info["upload_date"] == "20180128"
    assert info["age_limit"] == 18
    assert info["uploader"] == "vilolo"
    assert info["tags"] == [
        "Big Cock", "Blonde", "Blowjobs & Oral Sex", "Hardcore Porn",
        "Petite", "Porn Stars", "Teens 18+"]
    assert info["thumbnails"][0]["url"] == (
        "https://img.empflix.com/a16:8q80w356r/"
        "201/18/40/1840439/thumbs/17.jpg")
    assert info["webpage_url"] == EMP_SCENE_URL.split("?", 1)[0]

    formats = {entry["format_id"]: entry for entry in info["formats"]}
    assert set(formats) == {"720p", "480p", "360p", "240p", "144p"}
    assert formats["720p"]["height"] == 720
    assert formats["720p"]["ext"] == "mp4"
    assert formats["720p"]["url"].startswith(
        "https://sl201.empflix.com/18/40/1840439/"
        "sexy-petite-blonde-teen-piper-perri-720p.mp4?"
        "rs=269k&rb=2075k&secure=")
    assert formats["720p"]["http_headers"]["Referer"] == EMP_SCENE_URL


def test_emp_ajax_player_fallback(monkeypatch):
    ie = make_extractor()
    minimal = (
        "<title>Example EMPFlix Porn Videos</title>"
        "<script type=\"application/ld+json\">"
        '{"@type":"VideoObject","name":"Example"}</script>')
    requested = []

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(url)
        return {"success": True, "html": emp_fixture("scene.html")}

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: minimal)
    monkeypatch.setattr(ie, "_download_json", fake_json)

    info = ie._real_extract(EMP_SCENE_URL)
    assert requested == [
        "https://www.empflix.com/ajax/video-player/1840439"]
    assert info["title"] == "Example"
    assert len(info["formats"]) == 5


def test_emp_missing_formats_raises(monkeypatch):
    ie = make_extractor()
    minimal = (
        '<meta property="og:title" content="Example">'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>')

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: minimal)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda *args, **kwargs: {"success": True, "html": ""})

    with pytest.raises(ExtractorError, match="player configuration"):
        ie._real_extract(EMP_SCENE_URL)


def test_emp_clean_title():
    assert emp._clean_title(
        "Sexy Petite Blonde Teen Piper Perri EMPFlix Porn Videos") == (
        "Sexy Petite Blonde Teen Piper Perri")
    assert emp._clean_title(
        "Example - EMPFlix.com") == "Example"
    assert emp._clean_title("") is None
    assert emp._clean_title(None) is None


def test_emp_scene_only_classes():
    assert emp.__all__ == ["EMPFlixIE"]


@pytest.mark.parametrize("url, expected", [
    (
        "https://www.tnaflix.com/hd-videos/"
        "NEBRASKACOEDS-pulling-a-train-on-that-hoe/video1040018",
        {"display_id": "NEBRASKACOEDS-pulling-a-train-on-that-hoe",
         "id": "1040018"},
    ),
    (
        "http://www.tnaflix.com/porn-stars/"
        "Carmella-Decesare-striptease/video553878",
        {"display_id": "Carmella-Decesare-striptease", "id": "553878"},
    ),
    (
        "https://www.tnaflix.com/teen-porn/Educational-xxx-video/video6538",
        {"display_id": "Educational-xxx-video", "id": "6538"},
    ),
    (
        "https://tnaflix.com/amateur-porn/bunzHD-Ms.Donk/video358632",
        {"display_id": "bunzHD-Ms.Donk", "id": "358632"},
    ),
    (
        "https://player.tnaflix.com/video/6538",
        {"embed_id": "6538"},
    ),
])
def test_tna_valid_urls(url, expected):
    match = re.match(tna.TNAFlixIE._VALID_URL, url)
    assert match, url
    for key, value in expected.items():
        assert match.group(key) == value


@pytest.mark.parametrize("url", [
    "https://www.tnaflix.com/",
    "https://www.tnaflix.com/hd-videos/",
    "https://www.tnaflix.com/hd-videos/slug/video",
    "https://www.empflix.com/amateur-porn/slug/video33051",
    "https://player.empflix.com/video/33051",
    "https://www.tnaflix.example.com/hd-videos/slug/video1040018",
])
def test_tna_invalid_urls(url):
    assert not re.match(tna.TNAFlixIE._VALID_URL, url)


def test_tna_thumbnail_urls():
    xml = """
    <config>
      <timeline>
        <imagePattern>https://cdn.example/thumb#.jpg</imagePattern>
        <imageFirst>1</imageFirst>
        <imageLast>3</imageLast>
        <imageWidth>160</imageWidth>
        <imageHeight>90</imageHeight>
      </timeline>
    </config>
    """
    thumbs = tna._thumbnail_urls(ET.fromstring(xml))
    assert thumbs == [
        {"url": "https://cdn.example/thumb1.jpg", "width": 160, "height": 90},
        {"url": "https://cdn.example/thumb2.jpg", "width": 160, "height": 90},
        {"url": "https://cdn.example/thumb3.jpg", "width": 160, "height": 90},
    ]


@pytest.mark.parametrize("xml", [
    "<config/>",
    "<config><timeline><imageFirst>1</imageFirst></timeline></config>",
    (
        "<config><timeline><imagePattern>https://x/#.jpg</imagePattern>"
        "<imageFirst>3</imageFirst><imageLast>1</imageLast></timeline></config>"
    ),
    (
        "<config><timeline><imagePattern>https://x/#.jpg</imagePattern>"
        "<imageFirst>x</imageFirst><imageLast>2</imageLast></timeline></config>"
    ),
])
def test_tna_thumbnail_urls_empty(xml):
    assert tna._thumbnail_urls(ET.fromstring(xml)) == []


def test_tna_config_url_flashvars():
    webpage = r'flashvars.config = escape("https://cdn.example/abc.fid");'
    cfg_url, query = tna._config_url(webpage, {}, "tnaflix", "1040018")
    assert cfg_url == "https://cdn.example/abc.fid"
    assert query == {}


def test_tna_config_url_hidden_input():
    webpage = '<input type="hidden" name="config" value="//cdn.example/abc.fid" />'
    cfg_url, _ = tna._config_url(webpage, {}, "tnaflix", "1")
    assert cfg_url == "//cdn.example/abc.fid"


def test_tna_config_url_vkey_nkey():
    webpage = "<html></html>"
    inputs = {"vkey": "abc123", "nkey": "456def"}
    cfg_url, query = tna._config_url(webpage, inputs, "tnaflix", "1040018")
    assert cfg_url == "https://cdn-fck.tnaflix.com/tnaflix/abc123.fid"
    assert query == {
        "key": "456def",
        "VID": "1040018",
        "premium": "1",
        "vip": "1",
        "alpha": "",
    }


def test_tna_config_url_missing():
    assert tna._config_url("<html></html>", {}, "tnaflix", "1") == (None, {})
    assert tna._config_url(
        "<html></html>", {"vkey": "abc"}, "tnaflix", "1") == (None, {})


def test_tna_page_source_formats():
    webpage = """
    <video data-vid="1040018" poster="https://cdn.example/poster.jpg"
        id="video-player">
      <source src="https://cdn.example/video-720p.mp4?secure=abc"
          type="video/mp4" size="720">
      <source src="https://cdn.example/video-360p.mp4?secure=def"
          type="video/mp4" size="360">
    </video>
    <video id="related"><source src="https://cdn.example/other.mp4"></video>
    """
    assert tna._page_source_formats(webpage) == [
        {
            "url": "https://cdn.example/video-720p.mp4?secure=abc",
            "format_id": "720p",
            "height": 720,
            "ext": "mp4",
        },
        {
            "url": "https://cdn.example/video-360p.mp4?secure=def",
            "format_id": "360p",
            "height": 360,
            "ext": "mp4",
        },
    ]
    assert tna._page_source_formats("<html></html>") == []


def test_tna_clean_title():
    assert tna._clean_title(
        "NEBRASKACOEDS - pulling a train (A. Train) - Tnaflix.com") == (
        "NEBRASKACOEDS - pulling a train (A. Train)")
    assert tna._clean_title(
        "Educational xxx video - TNAFlix Porn Videos") == (
        "Educational xxx video")
    assert tna._clean_title("") is None
    assert tna._clean_title(None) is None


def test_tna_scene_only_classes():
    assert tna.__all__ == ["TNAFlixIE"]
    assert not hasattr(tna, "EMPFlixIE")
    assert not hasattr(tna, "MovieFapIE")
