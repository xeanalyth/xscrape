import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "sexyporn.py"
)
SPEC = importlib.util.spec_from_file_location("sexyporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
POST_HTML = (FIXTURES / "post.html").read_text(encoding="utf-8")

POST_URL = "https://sxyprn.com/post/6b2d069bca5d2.html"
POST_URL_QUERY = (
    "https://sxyprn.com/post/6b2d069bca5d2.html"
    "?sk=Alice-XO&so=30&ss=latest"
)
POSTER = (
    "https://b2.trafficdeposit.com/pivi/0/10/img/"
    "BPNebGzpawm0hB4lJyQWDw/1798138800/5f3950a938042/"
    "6b2d069bca5d2/0.webp"
)
VIDEO_PATH = (
    "/cdn8/NjYtc3h5cHJuLmNvbS00Nw../"
    "c9/la6605zt2q4011zf157v7xzs151g0/"
    "dZho8sGlyPli4UmiiuUDmw/1798141117/"
    "3t5df83n9n5a0uaj9i378b0b4w2/"
    "86wbi2pdx046u9qbdc1aa54do2k.vid"
)


@pytest.mark.parametrize("url", [
    POST_URL,
    POST_URL_QUERY,
    "https://www.sxyprn.com/post/652ffe55f1ae2.html",
    "http://sxyprn.com/post/6B2D069BCA5D2.html#comments",
])
def test_suitable_urls(url):
    assert plugin.SexyPornIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://sxyprn.com/",
    "https://sxyprn.com/Hardcore.html",
    "https://sxyprn.com/blog/5f3950a938042/0.html",
    "https://sxyprn.com/post/",
    "https://example.com/post/6b2d069bca5d2.html",
])
def test_unsuitable_urls(url):
    assert not plugin.SexyPornIE.suitable(url)


def test_helpers():
    assert plugin._clean_title(
        "New Scene (2026) #Hardcore #Milf  ") == "New Scene (2026)"
    assert plugin._upload_date("2026-12-24T11:48:43+00:00") == "20261224"
    assert plugin._upload_date(None) is None
    attrs = plugin._parse_attrs(
        """<a class="ps_link tdn" data-subkey="Kali+Roses">x</a>"""
    )
    assert attrs["class"] == "ps_link tdn"
    assert attrs["data-subkey"] == "Kali+Roses"


def test_decode_video_path():
    raw = (
        r"/cdn/c9/la6605zt2q4011zf157v7xzs151g0/"
        r"dZho8sGlyPli4UmiiuUDmw/1798141230/"
        r"3t5df83n9n5a0uaj9i378b0b4w2/"
        r"86wbi2pdx046u9qbdc1aa54do2k.vid"
    )
    assert plugin._decode_video_path(raw, "sxyprn.com") == VIDEO_PATH
    old = (
        r"/cdn/s10/i1r9i3azk7xz0220e33z91a0x5b/"
        r"WylgcvZhZLiYf1tV7r1Hvw/1798141413/"
        r"26r837jbyclcva75scabd0w6m1g/"
        r"7x6uajaa3zb3aq3f571i0xbg3jf.vid"
    )
    assert plugin._decode_video_path(old, "sxyprn.com") == (
        "/cdn8/NDUtc3h5cHJuLmNvbS0zOA../s10/"
        "i1r9i3azk7xz0220e33z91a0x5b/"
        "WylgcvZhZLiYf1tV7r1Hvw/1798141330/"
        "26r837jbyclcva75scabd0w6m1g/"
        "7x6uajaa3zb3aq3f571i0xbg3jf.vid"
    )
    assert plugin._decode_video_path("", "sxyprn.com") is None
    assert plugin._decode_video_path("/cdn/c9/x", "sxyprn.com") is None


def test_extract(monkeypatch):
    ie = plugin.SexyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        return POST_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    info = ie._real_extract(POST_URL_QUERY)

    assert requested == [POST_URL_QUERY]
    assert info["id"] == "6b2d069bca5d2"
    assert info["title"] == (
        "New JacquieEtMichelTV Kataliina 24 Years Old A Scorching "
        "Christmas (24-12-2026)"
    )
    assert info["duration"] == 1920
    assert info["upload_date"] == "20261224"
    assert info["thumbnail"] == POSTER
    assert info["age_limit"] == 18
    assert info["webpage_url"] == POST_URL
    assert info["tags"] == [
        "Hradcore", "Blonde", "Bigtits", "Reality", "French", "ILUVY",
    ]
    assert info["cast"] is None
    assert info["uploader"] == "Jacquie Et Michel TV"
    assert info["description"] is None

    fmt = info["formats"][0]
    assert fmt["url"] == f"https://sxyprn.com{VIDEO_PATH}"
    assert fmt["format_id"] == "source"
    assert fmt["ext"] == "mp4"
    assert fmt["height"] == 720
    assert fmt["tbr"] == 2094
    assert fmt["filesize"] == 502638720
    assert fmt["format_note"] == "HD 720p"
    assert fmt["http_headers"]["Referer"] == "https://sxyprn.com/"


def test_extract_cast_and_uploader_fallback(monkeypatch):
    html = POST_HTML.replace(
        "<b class='sub_cat_s' data-subkey='Jacquie+Et+Michel+TV'>"
        "JacquieEtMichelTV </b>",
        "<a class='ps_link tdn transition' data-subkey='Kali+Roses' "
        "href='/Kali-Roses.html'>Kali Roses</a>",
    ).replace(
        "data-postid='6b2d069bca5d2' data-aid='5f3950a938042'",
        "data-postid='6b2d069bca5d2' data-aid='5f3950a938042'",
    )
    ie = plugin.SexyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)

    info = ie._real_extract(POST_URL)

    assert info["cast"] == ["Kali Roses"]
    assert info["uploader"] == "ILUVY"


def test_extract_resolves_relative_video_src_fallback(monkeypatch):
    html = POST_HTML.replace(
        "data-vnfo='{\"6b2d069bca5d2\":"
        "\"\\/cdn\\/c9\\/la6605zt2q4011zf157v7xzs151g0\\/"
        "dZho8sGlyPli4UmiiuUDmw\\/1798141230\\/"
        "3t5df83n9n5a0uaj9i378b0b4w2\\/"
        "86wbi2pdx046u9qbdc1aa54do2k.vid\"}'",
        "data-vnfo='{}'",
    ).replace(
        "src='' poster=",
        "src='//cdn.example/video.mp4' poster=",
    )
    ie = plugin.SexyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)

    info = ie._real_extract(POST_URL)

    assert info["formats"][0]["url"] == "https://cdn.example/video.mp4"


def test_missing_video_source_raises(monkeypatch):
    html = POST_HTML.replace(
        "data-vnfo='{\"6b2d069bca5d2\":"
        "\"\\/cdn\\/c9\\/la6605zt2q4011zf157v7xzs151g0\\/"
        "dZho8sGlyPli4UmiiuUDmw\\/1798141230\\/"
        "3t5df83n9n5a0uaj9i378b0b4w2\\/"
        "86wbi2pdx046u9qbdc1aa54do2k.vid\"}'",
        "data-vnfo='{}'",
    )
    ie = plugin.SexyPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)

    with pytest.raises(
            ExtractorError, match="No downloadable video source"):
        ie._real_extract(POST_URL)
