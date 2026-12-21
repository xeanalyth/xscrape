import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "niceporn.py"
)
SPEC = importlib.util.spec_from_file_location("niceporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

MOV_URL = (
    "https://niceporn.tv/mov/107678303/"
    "bisexual-anal-sex-threesome-with-skinny-blode-girls/"
)
XID_URL = "https://niceporn.tv/xid/4061929/"
MOV_HTML = """
<html><head>
<link rel="canonical" href="{url}" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"VideoObject",
  "name":"Bisexual anal sex threesome",
  "description":"Bisexual anal sex threesome - 9 min video. Categories: Shaving. Quality porn on Niceporn.tv.",
  "thumbnailUrl":"https://evocdn.net/thumb.jpg",
  "uploadDate":"2026-02-05T05:52:29+00:00",
  "duration":"PT9M51S"}}
</script></head><body>
<script>
var play_u = "https://www.rat.xxx/videos/45385/bisexual-anal-sex-threesome/";
var video_data = '{{"video_id":"107678303","url":"https://www.rat.xxx/videos/45385/bisexual-anal-sex-threesome/?promo=2330","title":"T","duration":591}}';
</script></body></html>
""".format(url=MOV_URL)

XID_HTML = """
<html><head>
<link rel="canonical" href="{url}" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"VideoObject",
  "name":"Naughty bisexual hardcore sex","thumbnailUrl":"https://evocdn.net/x.jpg",
  "uploadDate":"2021-04-19","duration":"PT12M19S"}}
</script></head><body>
<script>
var video_data = '{{"video_id":"4061929","title":"Naughty bisexual hardcore sex","duration":739,"source":"xvideos"}}';
var download_url_check = 'https://i.privatez.link/vp/download/check/?u=https%3A%2F%2Fwww.xvideos.com%2Fvideo4061929%2Fplay';
</script></body></html>
""".format(url=XID_URL)


@pytest.mark.parametrize("url", [
    MOV_URL,
    "https://www.niceporn.tv/mov/107678303/slug/",
    XID_URL,
    "https://niceporn.tv/xid/4061929/?e=kdfaev28e9",
    "https://niceporn.tv/embed/107678303/",
    "https://niceporn.tv/embedx/4061929/",
])
def test_valid_url(url):
    assert re.match(plugin.NicePornIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.NicePornIE._VALID_URL,
        "https://example.com/mov/107678303/slug/")


def test_playback_data_source_url_and_fallbacks():
    assert plugin._playback_data(MOV_HTML)["duration"] == 591
    assert plugin._source_url(MOV_HTML, "107678303") == (
        "https://www.rat.xxx/videos/45385/bisexual-anal-sex-threesome/")
    assert plugin._source_url(XID_HTML, "4061929", is_xid=True) == (
        "https://www.xvideos.com/video4061929/play")
    embed = (
        '<iframe src="https://vp.privatez.link/?u=https%3A%2F%2Fwww.rat.xxx'
        '%2Fvideos%2F45385%2Fslug%2F&t=x"></iframe>')
    assert plugin._source_url(embed, "107678303") == (
        "https://www.rat.xxx/videos/45385/slug/")


def test_embed_xid_falls_back_to_xvideos():
    embed = (
        '<iframe src="https://vp.privatez.link/?u=&t=https%3A%2F%2Fevocdn.net'
        '%2Fthumb.jpg"></iframe>')
    assert plugin._source_url(embed, "4061929") == (
        "https://www.xvideos.com/video4061929/play")


def test_extract_delegates_to_source_extractor(monkeypatch):
    ie = plugin.NicePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, *a, **k: MOV_HTML if "niceporn.tv" in url else "")

    result = ie._real_extract(MOV_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == (
        "https://www.rat.xxx/videos/45385/bisexual-anal-sex-threesome/")
    assert result["title"] == "Bisexual anal sex threesome"
    assert result["duration"] == 591
    assert result["upload_date"] == "20260205"
    assert result["age_limit"] == 18
    assert result["thumbnail"] == "https://evocdn.net/thumb.jpg"


def test_extract_xid_delegates_to_xvideos(monkeypatch):
    ie = plugin.NicePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, *a, **k: XID_HTML if "niceporn.tv" in url else "")

    result = ie._real_extract(XID_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == "https://www.xvideos.com/video4061929/play"
