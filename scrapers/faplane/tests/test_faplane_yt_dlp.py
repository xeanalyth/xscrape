import importlib.util
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "faplane.py"
)
SPEC = importlib.util.spec_from_file_location("faplane_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

VIDEO_URL = (
    "https://faplane.com/video/142648/"
    "skinny-teenager-fucks-like-a-champ-5b544da4/"
)
POSTER = (
    "https://b.trueamateurporn.org/thumbnails/"
    "5b544da4-2dc0-4ff2-bbb4-c9b8ec35ea3e/poster.jpg")
SOURCE = (
    "https://b.trueamateurporn.org/sources/"
    "5b544da4-2dc0-4ff2-bbb4-c9b8ec35ea3e/source.mp4")

API_DATA = {
    "id": "5b544da4-2dc0-4ff2-bbb4-c9b8ec35ea3e",
    "title": "Skinny teenager fucks like a champ",
    "slug": "skinny-teenager-fucks-like-a-champ-5b544da4",
    "public_id": 142648,
    "description": "Tiny blonde teen Rachel James.",
    "content_url": SOURCE,
    "thumbnail_url": POSTER,
    "duration_seconds": 480,
    "created_at": "2026-10-29T13:45:03.920337Z",
    "width": 1920,
    "height": 1080,
    "status": "published",
    "access_level": "free",
}

PAGE_HTML = """<!DOCTYPE html>
<html><head>
<title>Skinny teenager fucks like a champ \u00b7 Faplane</title>
<meta property="og:title" content="Skinny teenager fucks like a champ" />
<meta property="og:description" content="Tiny blonde teen Rachel James." />
<meta property="og:image" content="POSTER" />
<meta property="og:video" content="SOURCE" />
</head><body>
<video src="SOURCE" poster="POSTER"></video>
</body></html>
""".replace("POSTER", POSTER).replace("SOURCE", SOURCE)


def make_extractor(api=API_DATA, page=PAGE_HTML):
    ie = plugin.FaplaneIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_json(url, video_id, *args, **kwargs):
        calls.append(("json", url))
        return api

    def fake_page(url, video_id, *args, **kwargs):
        calls.append(("page", url))
        return page

    ie._download_json = fake_json
    ie._download_webpage = fake_page
    return ie, calls


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.faplane.com/video/142648/skinny-teenager-fucks-like-a-champ-5b544da4",
    "https://faplane.com/video/142648",
])
def test_suitable_urls(url):
    assert plugin.FaplaneIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://faplane.com/",
    "https://faplane.com/model/rachel-james",
    "https://faplane.com/video/",
    "https://example.com/video/142648/slug/",
])
def test_unsuitable_urls(url):
    assert not plugin.FaplaneIE.suitable(url)


def test_helpers():
    assert plugin._clean_title(
        "Skinny teenager fucks like a champ \u00b7 Faplane") == (
            "Skinny teenager fucks like a champ")
    assert plugin._clean_title("<b>A</b> &amp; B") == "A & B"
    assert plugin._upload_date("2026-10-29T13:45:03.920337Z") == "20261029"
    assert plugin._upload_date(None) is None


def test_extract_from_api():
    ie, calls = make_extractor()
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "142648"
    assert info["display_id"] == "skinny-teenager-fucks-like-a-champ-5b544da4"
    assert info["title"] == "Skinny teenager fucks like a champ"
    assert info["duration"] == 480
    assert info["upload_date"] == "20261029"
    assert info["thumbnail"] == POSTER
    assert info["description"] == "Tiny blonde teen Rachel James."
    assert info["formats"] == [{
        "url": SOURCE,
        "format_id": "source",
        "ext": "mp4",
        "width": 1920,
        "height": 1080,
    }]
    assert [kind for kind, _url in calls] == ["json"]


def test_extract_falls_back_to_page():
    ie, calls = make_extractor(api=None)
    info = ie._real_extract(VIDEO_URL)

    assert info["title"] == "Skinny teenager fucks like a champ"
    assert info["thumbnail"] == POSTER
    assert info["formats"][0]["url"] == SOURCE
    assert [kind for kind, _url in calls] == ["json", "page"]


def test_page_fallback_reads_video_element():
    page = """<html><head><title>Scene \u00b7 Faplane</title></head>
    <body><video poster="POSTER" src="SOURCE"></video></body></html>""".replace(
        "POSTER", POSTER).replace("SOURCE", SOURCE)
    ie, _calls = make_extractor(api=None, page=page)
    info = ie._real_extract("https://faplane.com/video/142648/")

    assert info["title"] == "Scene"
    assert info["thumbnail"] == POSTER
    assert info["formats"][0]["url"] == SOURCE


def test_extract_raises_without_source():
    paid = {**API_DATA, "content_url": None, "access_level": "paid"}
    page = "<html><head><title>Paid scene \u00b7 Faplane</title></head></html>"
    ie, _calls = make_extractor(api=paid, page=page)

    with pytest.raises(plugin.ExtractorError, match="no video source"):
        ie._real_extract(VIDEO_URL)
