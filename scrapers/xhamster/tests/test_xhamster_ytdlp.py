import importlib.util
import json
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xhamster.py"
SPEC = importlib.util.spec_from_file_location("xhamster_plugin", PLUGIN)
xhamster = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xhamster)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_DESKTOP = (FIXTURES / "video_desktop.html").read_text(encoding="utf-8")
VIDEO_MOBILE = (FIXTURES / "video_mobile.html").read_text(encoding="utf-8")
VIDEO_URL = "https://xhamster.com/videos/femaleagent-shy-beauty-takes-the-bait-1509445"
MOBILE_VIDEO_URL = "https://xhamster.com/videos/xhBcJis"

NEW_CIPHER_AV1 = (
    "5f8Lw-rN6wu-4pF2--fd4zI1QdgCC4TBWr2bwn1CRmtJeEWBEl_QAyxQIZqc8E4"
    "LlYfsX2H7Q8YTFVLKUxHD1CETDuvtzjIyyCPyeXJgHfYWzEDImGsmsRuA5x1BRl0"
    "i2sV7oWm3qBdHC4SuxPSLDUyTLW43c7vVwTSTu7p6G98TwCv0hwo_KKmEWxM9YmdK"
    "jE6X0PeypwuG1nJHKQVX_AQOWJs0VZWH9b-OZVDolL"
)
NEW_CIPHER_AV1_URL = (
    "https://video-nss-h.xhcdn.com/WjMSGRsN4nAkeT0QuwBEEA==,1796734800/"
    "media=hls4/multi=256x144:144p:,426x240:240p:,854x480:480p:,"
    "1280x720:720p:/006/504/399/_TPL_.av1.mp4.m3u8"
)
NEW_CIPHER_H264 = (
    "b_2h4H0D3mErf-kjOYNESEcSQkf_3cyrY75aFQpjQIOuV71hqU_EUBSerNBB0up3"
    "QL58hNa9olmEmx-m8RtWMxS7kIX7ASRIPSXCDOqfFoj0vjM7ECBOEjf3rKPH2Rw9"
    "lo-u7O2vK5MqxQOVlKeN2Ak7nMvYaJnUOzXqglwgF13T5AkubhXJDoqGFaWy5AfLp"
    "FLGa27r2RvR-yhvSsK9YI8wf0Bo3rU9Iw9a6NwTWJ7ziQf4e3JdT8x3MVZ6bKABvE"
    "AG2rP"
)
NEW_CIPHER_H264_URL = (
    "https://video-h.xhcdn.com/key=Wpo+ConhNXznRr2MWLYToQ,"
    "end=1796734800/data=193.7.203.105-dvp/media=hls4/multi=256x144:144p,"
    "426x240:240p,854x480:480p,1280x720:720p/006/504/399/"
    "_TPL_.h264.mp4.m3u8"
)
ENCODED_CIPHER_KEY = (
    "EYjPzci6msWIA2v5iJOXmJm3ndG5mde5lcj0ywjSzsi6iM1lnwTfD29htwv2BLrry3f"
    "mzfL6lwP0mZK0sJz4Ev8XmgHtsvbbuK9cvZHSq1vYwMLivKrWmMDoDwzZyLG3yuyI"
    "lcjVCMrLCIi6wZqSnsWXldaSmIWZxx0"
)


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


def _initials(markup):
    match = re.search(r"window\.initials\s*=\s*", markup)
    text = markup[match.end():]
    depth = 0
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(text[:index + 1])
    raise AssertionError("no initials JSON")


@pytest.fixture
def extractor(monkeypatch):
    ydl = YoutubeDL({"quiet": True, "no_warnings": True})
    ie = xhamster.XHamsterIE(ydl)
    requests = []
    m3u8_calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        ua = kwargs.get("headers", {}).get("User-Agent")
        requests.append(ua)
        if ua == xhamster.MOBILE_UA:
            return VIDEO_MOBILE, FakeURLHandle(url)
        return VIDEO_DESKTOP, FakeURLHandle(url)

    def fake_m3u8(url, video_id, *args, **kwargs):
        m3u8_calls.append(url)
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id"),
            "ext": "mp4",
            "height": 720,
            "vcodec": "h264",
            "acodec": "aac",
        }]

    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    return ie, requests, m3u8_calls


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    MOBILE_VIDEO_URL,
    "https://m.xhamster.com/videos/cute-teen-jacqueline-solo-masturbation-8559111",
    "https://xhamster19.com/videos/some-title-1509445",
    "https://xhaccess.com/videos/some-title-1509445",
    "https://xhamster.com/movies/2272726/amber_slayed_by_the_knight.html",
])
def test_suitable_urls(url):
    assert xhamster.XHamsterIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://example.com/videos/1509445",
    "https://xhamster.com/pornstars/demi-hawks",
    "https://xhamster.com/",
])
def test_unsuitable_urls(url):
    assert not xhamster.XHamsterIE.suitable(url)


def test_mirror_extractor():
    url = "https://xhaccess.com/videos/some-title-1509445"
    assert xhamster.XHamsterMirrorIE.suitable(url)
    assert not xhamster.XHamsterMirrorIE.suitable(VIDEO_URL)
    assert xhamster.XHamsterMirrorIE.ie_key() == "XHamsterMirror"


def test_short_url_extractor():
    assert xhamster.XHamsterShortIE.suitable(MOBILE_VIDEO_URL)
    assert not xhamster.XHamsterShortIE.suitable(VIDEO_URL)
    assert xhamster.XHamsterShortIE.ie_key() == "XHamsterShort"


def test_best_image_prefers_larger_variant():
    assert xhamster._best_image(
        "https://cdn/a/s(w:16,h:9)/1.jpg",
        "https://cdn/a/s(w:640,h:360)/2.jpg",
    ).endswith("2.jpg")
    assert xhamster._best_image(
        "https://cdn/a/s(w:16,h:9)/1.jpg",
        "https://cdn/a/webp/2.jpg",
    ).endswith("2.jpg")
    assert xhamster._best_image(
        "https://cdn/a/16x9.8.jpg",
        "https://cdn/a/1280x720.8.jpg",
    ).endswith("1280x720.8.jpg")
    assert xhamster._best_image(None, {}) is None


def test_image_width_reads_legacy_sizes():
    assert xhamster._image_width(
        "https://cdn/a/s(w:16,h:9),webp/001/509/445/16x9.8.jpg") == 16
    assert xhamster._image_width(
        "https://thumb-nss.xhcdn.com/a/tok/001/509/445/1280x720.8.jpg") == 1280
    assert xhamster._image_width(
        "https://thumb-v4.xhcdn.com/a/tok/024/010/964/sfw/320x240.s.jpg") == 320


def _search_markup(video_id, image_url):
    data = {
        "searchResult": {
            "videoThumbProps": [{
                "id": video_id,
                "pageURL": (
                    "https://xhamster.com/videos/"
                    f"femaleagent-shy-beauty-takes-the-bait-{video_id}"
                ),
                "imageURL": image_url,
            }],
        },
    }
    return (
        "<html><script>window.initials = "
        + json.dumps(data) + ";</script></html>"
    )


def test_upgrades_small_thumbnail_from_search(extractor, monkeypatch):
    ie, _, _ = extractor
    search_url = (
        "https://ic-vt-nss.xhcdn.com/a/tok/s(w:1280,h:720),webp/1.jpg")
    calls = []

    def fake_download(url, *args, **kwargs):
        calls.append(url)
        return _search_markup("1509445", search_url)

    monkeypatch.setattr(xhamster, "_thumbnail_from_initials", lambda _: (
        "https://ic-vt-nss.xhcdn.com/a/tok/b(2),s(w:16,h:9),webp/1.jpg"))
    monkeypatch.setattr(ie, "_download_webpage", fake_download)

    info = ie._real_extract(VIDEO_URL)

    assert info["thumbnail"] == search_url
    assert calls and "femaleagent+shy+beauty+takes+the+bait" in calls[0].casefold()


def test_search_upgrade_ignores_other_videos(extractor, monkeypatch):
    ie, _, _ = extractor

    def fake_download(url, *args, **kwargs):
        return _search_markup(
            "9999999", "https://cdn/a/s(w:1280,h:720),webp/other.jpg")

    tiny = "https://ic-vt-nss.xhcdn.com/a/tok/b(2),s(w:16,h:9),webp/1.jpg"
    monkeypatch.setattr(xhamster, "_thumbnail_from_initials", lambda _: tiny)
    monkeypatch.setattr(ie, "_download_webpage", fake_download)

    info = ie._real_extract(VIDEO_URL)

    assert info["thumbnail"] == tiny


def test_large_thumbnail_skips_search(extractor, monkeypatch):
    ie, _, _ = extractor

    def fail(*args, **kwargs):
        raise AssertionError("search should not run for a 640px thumbnail")

    monkeypatch.setattr(ie, "_download_webpage", fail)

    info = ie._real_extract(VIDEO_URL)

    assert "s(w:640,h:360)" in info["thumbnail"]


def test_deciphers_mobile_hls_url(extractor):
    ie, _, _ = extractor
    data = _initials(VIDEO_MOBILE)
    ciphertext = data["xplayerSettings"]["sources"]["hls"]["h264"]["url"]

    decoded = ie._decipher_format_url(ciphertext, "hls-h264")

    assert decoded.startswith("https://video-nss-h.xhcdn.com/")
    assert ".m3u8" in decoded


@pytest.mark.parametrize("ciphertext,expected", [
    (NEW_CIPHER_AV1, NEW_CIPHER_AV1_URL),
    (NEW_CIPHER_H264, NEW_CIPHER_H264_URL),
])
def test_deciphers_base64_sources(extractor, ciphertext, expected):
    ie, _, _ = extractor
    assert ie._decipher_format_url(ciphertext, "source") == expected


def test_discovers_cipher_key_from_player_bundle():
    source = f'var key="{ENCODED_CIPHER_KEY}";'

    assert (xhamster._cipher_key_from_player_js(source)
            == xhamster._DEFAULT_CIPHER_KEY)


def test_cipher_rejects_wrong_key():
    wrong_key = dict(xhamster._DEFAULT_CIPHER_KEY, key=123)

    assert xhamster._decipher_ciphertext(NEW_CIPHER_AV1, wrong_key) is None


def test_legacy_hex_ciphertext_decrypts():
    """Hex sources are decrypted locally since yt-dlp 2026.12.09 dropped them."""
    data = _initials(VIDEO_MOBILE)
    ciphertext = data["xplayerSettings"]["sources"]["hls"]["h264"]["url"]

    decoded = xhamster._decipher_legacy_hex(ciphertext)

    assert decoded.startswith("https://video-nss-h.xhcdn.com/")
    assert ".m3u8" in decoded


def test_legacy_hex_rejects_unknown_algorithm():
    assert xhamster._decipher_legacy_hex("ed" + "00" * 16) is None
    assert xhamster._decipher_legacy_hex("zz") is None


def test_extracts_scene_from_mobile_fallback(extractor):
    ie, requests, m3u8_calls = extractor

    info = ie._real_extract(VIDEO_URL)

    assert requests == [xhamster.DESKTOP_UA, xhamster.MOBILE_UA]
    assert m3u8_calls
    assert info["id"] == "1509445"
    assert info["title"] == "FemaleAgent Shy beauty takes the bait"
    assert info["timestamp"] == 1350194821
    assert info["duration"] == 893
    assert info["age_limit"] == 18
    assert info["uploader"] == "Ruseful2011"
    assert info["channel"] == "Fake Hub"
    assert "s(w:640,h:360)" in info["thumbnail"]
    assert info["formats"]


def test_extracts_mobile_metadata_when_desktop_has_none(extractor):
    ie, _, _ = extractor

    def fake_handle(url, video_id, *args, **kwargs):
        ua = kwargs.get("headers", {}).get("User-Agent")
        body = "<html></html>" if ua == xhamster.DESKTOP_UA else VIDEO_MOBILE
        return body, FakeURLHandle(url)

    ie._download_webpage_handle = fake_handle

    info = ie._real_extract(MOBILE_VIDEO_URL)

    assert info["id"] == "xhBcJis"
    assert info["title"].startswith("Sexy teen Demi Hawks")
    assert info["cast"] == ["Demi Hawks", "Dorian Del Isla"]
    assert "Teen" in info["tags"]
    assert info["channel"] == "OopsFamily"
    assert info["formats"]


def test_no_formats_raises(extractor):
    ie, _, _ = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        "<html></html>", FakeURLHandle(url))

    with pytest.raises(ExtractorError, match="No video formats found"):
        ie._real_extract(VIDEO_URL)


def test_no_formats_with_sources_mentions_cipher(extractor):
    ie, _, _ = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        VIDEO_MOBILE, FakeURLHandle(url))
    ie._extract_formats = lambda *args, **kwargs: []

    with pytest.raises(ExtractorError, match="could not be decrypted"):
        ie._real_extract(VIDEO_URL)


def test_http_formats_are_used_only_without_hls(extractor):
    ie, _, _ = extractor
    ie._extract_m3u8_formats = lambda *args, **kwargs: []

    info = ie._real_extract(VIDEO_URL)

    assert info["formats"]
    assert all(fmt.get("protocol") != "m3u8" for fmt in info["formats"])
    assert all(fmt.get("__needs_testing") for fmt in info["formats"])
