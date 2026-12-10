import importlib.util
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.extractor.xvideos import XVideosQuickiesIE  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xvideos.py"
)
SPEC = importlib.util.spec_from_file_location("xvideos_plugin", PLUGIN)
xvideos = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xvideos)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video_desktop.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "video_embed.html").read_text(encoding="utf-8")
RPC = json.loads((FIXTURES / "rpc.json").read_text(encoding="utf-8"))

VIDEO_URL = (
    "https://www.xvideos.com/video.ahltct2658/hsf-straight/0/"
    "ass_traffic_gaping_asshole_for_this_anal_loving_nympho"
)
EMBED_URL = "https://www.xvideos.com/embedframe/ahltct2658"
RED_URL = (
    "https://www.xvideos.red/video.omibfea46ac/"
    "pretty_blonde_doll_dakota_skye_gets_her_pussy_and_ass_pounded"
)
CANONICAL_URL = (
    "https://www.xvideos.com/video.ahltct2658/"
    "ass_traffic_gaping_asshole_for_this_anal_loving_nympho"
)
RPC_URL = "https://www.xvideos.com/html5player/getvideo/ahltct2658/21"

GATED_HTML = """
<html><head><title>Verify your age</title></head>
<body><h1>You must verify your age to continue</h1></body></html>
"""


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


def _player_page(encoded_id="abc123", title="Test video", cdn=None):
    cdn_call = f"html5player.setIdCdnHLS('{cdn}');" if cdn else ""
    return f"""
<html><head><title>{title} - XVIDEOS.COM</title></head><body>
<script>
var html5player = new HTML5Player('html5video', '123', {{}});
html5player.setVideoTitle('{title}');
html5player.setEncodedIdVideo('{encoded_id}');
{cdn_call}
</script>
</body></html>
"""


@pytest.fixture
def extractor():
    return xvideos.XVideosIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def _install(monkeypatch, ie, desktop=VIDEO_HTML, mobile=VIDEO_HTML,
             rpc=None, hls_formats=None):
    requests = []
    json_calls = []
    hls_calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        user_agent = kwargs.get("headers", {}).get("User-Agent")
        requests.append((url, user_agent))
        body = desktop if user_agent == xvideos.DESKTOP_UA else mobile
        return body, FakeURLHandle(CANONICAL_URL if desktop is VIDEO_HTML
                                   else url)

    def fake_json(url, *args, **kwargs):
        json_calls.append(url)
        if isinstance(rpc, Exception):
            raise rpc
        return rpc if rpc is not None else {}

    def fake_m3u8(url, video_id, *args, **kwargs):
        hls_calls.append(url)
        if hls_formats is not None:
            return hls_formats
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id"),
            "ext": "mp4",
            "height": 720,
            "vcodec": "h264",
            "acodec": "aac",
        }]

    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    return requests, json_calls, hls_calls


def test_suitable_urls():
    for url in (
        VIDEO_URL,
        CANONICAL_URL,
        "https://www.xvideos.com/video.ahltct2658",
        "https://www.xvideos.com/video47258683/_",
        "https://m.xvideos.com/video.ahltct2658/_",
        "https://fr.xvideos.com/video.ahltct2658/_",
        "https://www.xvideos.es/video.ahltct2658/_",
        RED_URL,
        "https://www.xvideos.com/embedframe/ahltct2658",
        "https://flashservice.xvideos.com/embedframe/4588838",
        "http://static-hw.xvideos.com/swf/xv-player.swf?id_video=4588838",
    ):
        assert xvideos.XVideosIE.suitable(url), url


def test_unsuitable_urls():
    for url in (
        "https://example.com/video.ahltct2658",
        "https://www.xvideos.com/",
        "https://www.xvideos.com/tags/anal",
        "https://www.xvideos.com/profiles/lili_love",
    ):
        assert not xvideos.XVideosIE.suitable(url), url


def test_quickies_url_delegates_to_override():
    quickies = XVideosQuickiesIE(YoutubeDL({"quiet": True}))
    result = quickies._real_extract(
        "https://www.xvideos.com/lili_love#quickies/a/47258683")

    assert result["url"] == "https://www.xvideos.com/video47258683/_"
    assert result["ie_key"] == xvideos.XVideosIE.ie_key()
    assert xvideos.XVideosIE.suitable(result["url"])


def test_extracts_current_desktop_page(extractor, monkeypatch):
    requests, json_calls, hls_calls = _install(
        monkeypatch, extractor, rpc=RPC)

    info = extractor._real_extract(VIDEO_URL)

    # The current page has a player, so no mobile retry is needed.
    assert requests == [(VIDEO_URL, xvideos.DESKTOP_UA)]
    assert json_calls == [RPC_URL]
    assert hls_calls == [RPC["hls"]]

    assert info["id"] == "ahltct2658"
    assert info["display_id"] == "ahltct2658"
    assert info["title"] == (
        "Ass Traffic Gaping asshole for this anal loving nympho")
    assert info["duration"] == 909
    assert info["timestamp"] == 1424278290
    assert info["upload_date"] == "20150218"
    assert info["uploader"] == "Ass Traffic"
    assert info["uploader_id"] == "ass-traffic"
    assert info["uploader_url"] == "https://www.xvideos.com/ass-traffic"
    assert info["cast"] == ["Nomi Melone"]
    assert info["age_limit"] == 18
    assert info["view_count"] == 6731902
    assert info["like_count"] == 10200
    assert info["dislike_count"] == 4400
    assert info["comment_count"] == 42
    assert info["webpage_url"] == CANONICAL_URL
    assert "anal" in info["tags"]
    assert info["thumbnail"].startswith(
        "https://thumbs-gcore.xvideos-cdn.com/")
    assert len(info["thumbnails"]) >= 2

    formats = {format_info["format_id"]: format_info
               for format_info in info["formats"]}
    assert set(formats) == {"hls", "mp4-high", "mp4-low"}
    assert formats["hls"]["height"] == 720
    assert formats["mp4-high"]["height"] == 360
    assert formats["mp4-low"]["height"] == 240
    assert all(
        format_info["http_headers"]["Referer"] == CANONICAL_URL
        for format_info in formats.values())


def test_red_membership_error_reaches_caller(extractor, monkeypatch):
    message = "You need to be a RED member to access this feature"
    _install(
        monkeypatch, extractor,
        desktop=_player_page(encoded_id="omibfea46ac"),
        mobile=_player_page(encoded_id="omibfea46ac"),
        rpc={"result": False, "code": 403, "message": message},
    )

    with pytest.raises(ExtractorError, match=message):
        extractor._real_extract(RED_URL)


def test_embed_page_uses_existing_player_urls(extractor, monkeypatch):
    requests, json_calls, hls_calls = _install(
        monkeypatch, extractor, desktop=EMBED_HTML, mobile=EMBED_HTML)

    info = extractor._real_extract(EMBED_URL)

    # Embed pages still expose setVideoUrlLow/High/HLS, so no XHR is needed.
    assert json_calls == []
    assert hls_calls
    assert info["id"] == "ahltct2658"
    assert info["title"] == (
        "Ass Traffic Gaping asshole for this anal loving nympho")
    format_ids = {format_info["format_id"] for format_info in info["formats"]}
    assert {"hls", "mp4-high", "mp4-low"} <= format_ids
    assert not any(
        "video_sfw.mp4" in format_info["url"]
        for format_info in info["formats"])


def test_mobile_fallback_for_gated_desktop_page(extractor, monkeypatch):
    requests, json_calls, _ = _install(
        monkeypatch, extractor, desktop=GATED_HTML, mobile=VIDEO_HTML,
        rpc=RPC)

    info = extractor._real_extract(VIDEO_URL)

    assert requests == [
        (VIDEO_URL, xvideos.DESKTOP_UA),
        (VIDEO_URL, xvideos.MOBILE_UA),
    ]
    assert json_calls == [RPC_URL]
    assert info["id"] == "ahltct2658"
    assert info["duration"] == 909
    assert info["formats"]


def test_numeric_url_uses_canonical_encoded_id(extractor, monkeypatch):
    _install(monkeypatch, extractor, rpc=RPC)

    info = extractor._real_extract("https://www.xvideos.com/video47258683/_")

    assert info["id"] == "ahltct2658"
    assert info["display_id"] == "47258683"


def test_rpc_without_cdn_id(extractor, monkeypatch):
    page = _player_page(encoded_id="abc123")
    requests, json_calls, _ = _install(
        monkeypatch, extractor, desktop=page, mobile=page, rpc=RPC)

    info = extractor._real_extract(
        "https://www.xvideos.com/video.abc123/_")

    page_url = "https://www.xvideos.com/video.abc123/_"
    assert json_calls == [
        "https://www.xvideos.com/html5player/getvideo/abc123"]
    assert requests == [(page_url, xvideos.DESKTOP_UA)]
    assert info["formats"]


def test_hls_failure_keeps_direct_mp4_formats(extractor, monkeypatch):
    _install(monkeypatch, extractor, rpc=RPC, hls_formats=[])

    info = extractor._real_extract(VIDEO_URL)

    assert info["formats"]
    assert {format_info["format_id"] for format_info in info["formats"]} == {
        "mp4-high", "mp4-low"}


def test_no_formats_raises(extractor, monkeypatch):
    page = _player_page(encoded_id="abc123")
    _install(monkeypatch, extractor, desktop=page, mobile=page,
             rpc={"exist": False})

    with pytest.raises(ExtractorError, match="No video formats found"):
        extractor._real_extract("https://www.xvideos.com/video.abc123/_")


def test_inline_error_raises(extractor, monkeypatch):
    page = (
        '<html><body><h1 class="inlineError">Video not found</h1>'
        "</body></html>"
    )
    _install(monkeypatch, extractor, desktop=page, mobile=page)

    with pytest.raises(ExtractorError, match="Video not found"):
        extractor._real_extract(VIDEO_URL)


def test_swf_url_is_rewritten(extractor, monkeypatch):
    requests, _, _ = _install(monkeypatch, extractor, rpc=RPC)

    info = extractor._real_extract(
        "http://static-hw.xvideos.com/swf/xv-player.swf?id_video=ahltct2658")

    assert requests[0][0] == "https://www.xvideos.com/video.ahltct2658/_"
    assert info["id"] == "ahltct2658"
