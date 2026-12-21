import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
)
SPEC = importlib.util.spec_from_file_location("kvs_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"

PORNTREX_URL = "https://www.porntrex.com/video/3427437/blonde-babe8"
XOZILLA_URL = (
    "https://www.xozilla.com/videos/847306/"
    "realityjunkies-my-naughty-stepsister-2-scene-1-"
    "wake-up-call-1-gianna-gem/"
)
SEXVID_URL = (
    "https://www.sexvid.xxx/"
    "hot-video-with-the-busty-arabian-porn-slut-mia-khalifa.html"
)


def make_ie(ie_class):
    return ie_class(YoutubeDL({"quiet": True, "no_warnings": True}))


def extract(monkeypatch, ie_class, url, fixture):
    ie = make_ie(ie_class)
    page = (FIXTURES / fixture).read_text(encoding="utf-8")
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(url)
    assert requested == [url]
    return info


def test_babestube_valid_urls():
    for url in (
        "https://www.babestube.com/videos/290372/slug/",
        "https://www.babestube.com/embed/290372",
    ):
        assert re.match(plugin.BabesTubeIE._VALID_URL, url)


def test_porngem_valid_urls():
    for url in (
        "https://www.porngem.com/videos/some-title-136764/",
        "https://www.porngem.com/embed/136764",
    ):
        assert re.match(plugin.PornGemIE._VALID_URL, url)


def test_flashvars_skip_redirect_only_hd_url():
    ie = make_ie(plugin.PornGemIE)
    formats = ie._flashvars_formats({
        "video_url": "https://cdn.example/480.mp4",
        "video_url_text": "480p",
        "video_alt_url": "https://www.porngem.com/videos/title-1/",
        "video_alt_url_text": "720p",
        "video_alt_url_redirect": "1",
        "postfix": ".mp4",
    }, "https://www.porngem.com/videos/title-1/")
    assert [fmt["url"] for fmt in formats] == ["https://cdn.example/480.mp4"]


def test_parse_flashvars_tolerates_js_interpolation():
    block = """
    {
        video_id: '1',
        video_title: 'Before',
        video_url: '/get_file/1/video.mp4/',
        video_url_text: '720p',
        adv_pre_vast: '/orca/?r=1&keywords=' + current_keyword,
        video_alt_url: '/get_file/1/video_480p.mp4/',
        video_alt_url_text: '480p',
        preview_url: '//cdn.example.test/preview.jpg',
        duration: '90'
    }
    """

    flashvars = plugin._parse_flashvars(block)

    assert flashvars["video_id"] == "1"
    assert flashvars["video_url"] == "/get_file/1/video.mp4/"
    assert flashvars["video_alt_url"] == "/get_file/1/video_480p.mp4/"
    assert flashvars["duration"] == "90"
    assert "adv_pre_vast" not in flashvars


def test_helpers():
    assert plugin._parse_duration("08:00") == 480
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._parse_duration("33min 52sec") == 2032
    assert plugin._parse_duration("900") == 900
    assert plugin._upload_date("2025-01-07 22:40:01") == "20250107"
    assert plugin._upload_date("5 hours ago") is None
    assert plugin._split_list("Blonde, Babe, blonde") == ["Blonde", "Babe"]


@pytest.mark.parametrize(
    "url",
    [
        PORNTREX_URL,
        "https://porntrex.com/video/3427437/blonde-babe8/",
        "https://www.porntrex.com/embed/3427437",
    ],
)
def test_porntrex_valid_url(url):
    assert re.match(plugin.PorntrexIE._VALID_URL, url)


@pytest.mark.parametrize(
    "url",
    [
        XOZILLA_URL,
        "https://xozilla.com/videos/847306/example/",
        "https://www.xozilla.com/embed/847306",
    ],
)
def test_xozilla_valid_url(url):
    assert re.match(plugin.XozillaIE._VALID_URL, url)


@pytest.mark.parametrize(
    "url",
    [
        SEXVID_URL,
        "https://sexvid.xxx/hot-video-with-the-busty-arabian-porn-slut-mia-khalifa.html",
    ],
)
def test_sexvid_valid_url(url):
    assert re.match(plugin.SexVidIE._VALID_URL, url)


def test_porntrex_extract(monkeypatch):
    info = extract(monkeypatch, plugin.PorntrexIE, PORNTREX_URL, "porntrex.html")

    assert info["id"] == "3427437"
    assert info["title"] == "blonde babe 6"
    assert info["webpage_url"] == PORNTREX_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 2032
    assert info["thumbnail"] == (
        "https://ptx.cdntrex.com/contents/videos_screenshots/"
        "3427000/3427437/preview.jpg"
    )
    assert info["categories"] == ["Blonde", "Babe", "Hardcore"]
    assert info["tags"] == ["blonde", "Babe", "blonde babe", "sky pierce"]
    assert info["uploader"] == "EdwardPierce1999"
    assert "upload_date" not in info
    assert "cast" not in info

    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "480p",
        "720p HD",
        "1080p FHD",
    ]
    assert [fmt["height"] for fmt in info["formats"]] == [480, 720, 1080]
    assert {fmt["ext"] for fmt in info["formats"]} == {"mp4"}
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": PORNTREX_URL}
        assert fmt["url"].startswith("https://www.porntrex.com/get_file/")


def test_xozilla_extract(monkeypatch):
    info = extract(monkeypatch, plugin.XozillaIE, XOZILLA_URL, "xozilla.html")

    assert info["id"] == "847306"
    assert info["title"] == (
        "RealityJunkies - My Naughty Stepsister 2 Scene 1 - "
        "Wake Up Call! 1 - Gianna Gem"
    )
    assert info["webpage_url"] == XOZILLA_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 900
    assert info["thumbnail"] == (
        "https://i.xozilla.com/contents/videos_screenshots/"
        "847000/847306/preview.jpg"
    )
    assert info["categories"][:3] == ["Wake up", "Naughty", "Stepsister"]
    assert "creampie" in info["tags"]
    assert info["cast"] == ["Robby Echo", "Gianna Gem"]
    assert info["uploader"] == "RealityJunkies"
    assert "description" not in info
    assert "upload_date" not in info

    assert [fmt["format_id"] for fmt in info["formats"]] == ["540p", "720p"]
    assert [fmt["height"] for fmt in info["formats"]] == [540, 720]
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": XOZILLA_URL}
        assert fmt["url"].startswith("https://www.xozilla.com/get_file/")


def test_sexvid_extract(monkeypatch):
    """SexVid's flashvars contain ``... + current_keyword`` (not valid JSON)."""
    info = extract(monkeypatch, plugin.SexVidIE, SEXVID_URL, "sexvid.html")

    assert info["id"] == "92390"
    assert info["title"] == (
        "Hot video with the busty Arabian porn slut Mia Khalifa"
    )
    assert info["webpage_url"] == SEXVID_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 424
    assert info["upload_date"] == "20250107"
    assert info["description"].startswith("This is one of thea earlier videos")
    assert info["thumbnail"] == (
        "https://cdn1.sexvid.xxx/contents/videos_screenshots/"
        "92000/92390/preview.jpg"
    )
    assert info["categories"][:3] == ["Arab", "Babes", "Big Ass"]
    assert info["cast"] == ["Mia Khalifa"]
    assert "uploader" not in info

    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "480p"]
    assert [fmt["height"] for fmt in info["formats"]] == [720, 480]
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": SEXVID_URL}
        assert fmt["url"].startswith("https://www.sexvid.xxx/get_file/")


def test_teenporn24_valid_url():
    url = "https://teenporn24.net/videos/1234/test-scene/"
    for candidate in (
        url,
        "https://mac.teenporn24.net/videos/1234/test-scene/",
        "https://teenporn24.net/embed/1234",
    ):
        assert re.match(plugin.TeenPorn24IE._VALID_URL, candidate)


def test_teenporn24_extract(monkeypatch):
    url = "https://mac.teenporn24.net/videos/1234/test-scene/"
    info = extract(
        monkeypatch, plugin.TeenPorn24IE, url, "teenporn24.html")

    assert info["id"] == "1234"
    assert info["title"] == "Test Scene"
    assert info["webpage_url"] == "https://teenporn24.net/videos/1234/test-scene/"
    assert info["duration"] == 1421
    assert info["categories"] == ["Category A", "Category B"]
    assert info["tags"] == ["Tag A", "Tag B"]
    assert info["cast"] == ["Model One", "Model Two"]
    assert info["thumbnail"] == (
        "https://teenporn24.net/contents/videos_screenshots/1000/1234/preview.jpg"
    )
    assert [fmt["url"] for fmt in info["formats"]] == [
        "https://teenporn24.net/get_file/1/hash/1000/1234/1234.mp4/"
    ]


def test_sexvid_flashvars_skips_interpolated_field():
    webpage = (FIXTURES / "sexvid.html").read_text(encoding="utf-8")
    flashvars = plugin._find_flashvars(webpage)

    assert flashvars is not None
    assert flashvars["video_id"] == "92390"
    assert flashvars["video_url_text"] == "720p"
    assert "adv_pre_vast" not in flashvars
    assert flashvars["adv_pre_vast_alt"] == "/orca/vast.php?sub=111111"


def test_json_api_mode(monkeypatch):
    class ExampleJsonIE(plugin._KvsTubeIE):
        _SITE = "example.test"
        _VALID_URL = r"https?://example\.test/videos/(?P<id>\d+)"
        _USE_JSON_API = True

    ie = make_ie(ExampleJsonIE)
    video = {
        "title": "Example Video",
        "dir": "example-video",
        "file_dimensions": "1920x1080",
        "thumb": "/contents/preview.jpg",
        "duration": "120",
        "post_date": "2026-12-03 10:00:00",
        "description": "An example.",
        "categories": {"1": {"title": "Category"}},
        "tags": [{"title": "Tag"}],
        "models": [{"title": "Model"}],
        "channel": {"title": "Studio"},
    }

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return {"video": video}
        if "/api/videofile.php" in url:
            return [
                {
                    "format": ".mp4",
                    "video_url": "https://cdn.example.test/video.mp4",
                }
            ]
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract("https://example.test/videos/123456/slug/")

    assert info["id"] == "123456"
    assert info["title"] == "Example Video"
    assert info["duration"] == 120
    assert info["upload_date"] == "20261203"
    assert info["uploader"] == "Studio"
    assert info["categories"] == ["Category"]
    assert info["tags"] == ["Tag"]
    assert info["cast"] == ["Model"]
    assert info["formats"][0]["url"] == "https://cdn.example.test/video.mp4"
    assert info["formats"][0]["height"] == 1080


def test_solver_page_uses_named_session(monkeypatch):
    calls = []

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.append((endpoint, payload, timeout, kwargs))
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(
        plugin, "_request_with_session_shared", fake_request)
    assert plugin._solver_page("https://www.love4porn.com/video/1/") == (
        "<html/>")
    assert len(calls) == 1
    assert calls[0][3]["session"] == plugin.FLARESOLVERR_SESSION
    assert calls[0][2] == plugin.FLARESOLVERR_TIMEOUT / 1000 + 10


def test_solver_page_byparr_uses_headers_and_get_only(monkeypatch):
    import json

    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://byparr:8191/v1")
    calls = []

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status": "ok", "solution": {"response": "<html/>"}}'

    class _Opener:
        def open(self, request, timeout=None):
            calls.append((
                json.loads(request.data.decode("utf-8")),
                {k.lower(): v for k, v in request.headers.items()},
            ))
            return _Response()

    monkeypatch.setattr(
        plugin.urllib.request, "build_opener", lambda *a, **k: _Opener())
    url = "https://www.love4porn.com/video/1056100/slug/"
    assert plugin._solver_page(
        url, "http://user:p%40ss@proxy.example:3128") == "<html/>"
    assert len(calls) == 1
    payload, headers = calls[0]
    assert payload["cmd"] == "request.get"
    assert payload["url"] == url
    assert "session" not in payload and "proxy" not in payload
    assert headers["x-proxy-server"] == "http://proxy.example:3128"
    assert headers["x-proxy-username"] == "user"
    assert headers["x-proxy-password"] == "p@ss"
