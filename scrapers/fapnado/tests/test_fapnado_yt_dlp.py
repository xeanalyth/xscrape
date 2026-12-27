import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "fapnado.py"
)
SPEC = importlib.util.spec_from_file_location("fapnado_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.fapnado.xxx/videos/116610/"
    "after-party-foursome-lustful-white-chicks-huge-black-dicks-"
    "escalates-quickly/"
)


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://www.fapnado.com/embed/116610/",
    "https://fapnado.xxx/videos/116610/x/",
])
def test_valid_url(url):
    assert re.match(plugin.FapnadoIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.FapnadoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "116610"
    assert info["title"] == (
        "After party foursome lustful white chicks & huge black dicks "
        "escalates quickly")
    assert info["upload_date"] == "20221011"
    assert info["duration"] == 750
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["thumbnail"] == (
        "https://www.fapnado.xxx/contents/videos_screenshots/"
        "116000/116610/preview.jpg")
    assert info["cast"] == [
        "Karlee Grey", "Abigail Mac", "Joss Lescaf", "Jason Luv"]
    assert "BBC" in info["categories"]
    assert "Squirting" in info["categories"]
    assert "group sex" in info["tags"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert "360p" in formats
    assert formats["360p"]["height"] == 360
    assert "hd" in formats
    assert formats["hd"]["preference"] == 1
    assert formats["360p"]["url"] == (
        "https://www.fapnado.xxx/get_file/3/"
        "3d01c38d0e354e17e6983b620b5820d8/116000/116610/"
        "116610_360p.mp4/?br=505")
    assert formats["hd"]["url"] == (
        "https://www.fapnado.xxx/get_file/3/"
        "15f44b798c2a40a544b5ef5a08da3cef/116000/116610/"
        "116610.mp4/?br=1431")


def test_extract_current_source_tags_and_data_layer(monkeypatch):
    ie = plugin.FapnadoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = """
        <html><head>
        <meta property="og:title" content="Current Scene">
        <meta property="og:url"
              content="https://www.fapnado.com/videos/627981/current-scene/">
        <script type="application/ld+json">
        {"@type": "VideoObject", "name": "Current Scene",
         "duration": "PT6M56S", "uploadDate": "2026-12-03T19:00:00Z"}
        </script></head><body>
        <video id="pll">
          <source src="https://www.fapnado.com/get_file/9/hash/627000/627981/627981_480p.mp4/?v=1"
                  type="video/mp4" title="Standard">
          <source src="https://www.fapnado.com/get_file/9/hash/627000/627981/627981_ac.mp4/?v=2"
                  type="video/mp4" title="HD">
        </video>
        <script>o.models = 'Mike Ox, Sadie Schafer';
        o.categories = 'Cheating, Interracial';</script>
        </body></html>
    """
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: webpage)

    info = ie._real_extract(
        "https://www.fapnado.com/videos/627981/current-scene/")

    assert info["id"] == "627981"
    assert info["duration"] == 416
    assert info["upload_date"] == "20261203"
    assert info["cast"] == ["Mike Ox", "Sadie Schafer"]
    assert info["categories"] == ["Cheating", "Interracial"]
    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(formats) == {"480p", "hd"}
    assert formats["480p"]["height"] == 480
    assert formats["hd"]["preference"] == 1


def test_extract_adds_missing_trailing_slash(monkeypatch):
    ie = plugin.FapnadoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_download(url, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    url = (
        "https://www.fapnado.xxx/videos/116610/"
        "after-party-foursome-lustful-white-chicks-huge-black-dicks-"
        "escalates-quickly"
    )
    info = ie._real_extract(url)
    assert requested == [
        "https://www.fapnado.com/videos/116610/"
        "after-party-foursome-lustful-white-chicks-huge-black-dicks-"
        "escalates-quickly/"]
    assert info["id"] == "116610"
