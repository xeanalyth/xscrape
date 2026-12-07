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
    / "iporntv.py"
)
SPEC = importlib.util.spec_from_file_location("iporntv_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

VIDEO_URL = (
    "https://iporntv.net/video/486906/"
    "pov-trans-girl-takes-a-facial-after-her-ass-gets-stuffed/"
)

PAGE = """
<html><head>
<title>POV trans girl takes a facial - iPornTV</title>
<meta property="og:title"
      content="POV trans girl takes a facial after her ass gets stuffed">
<meta property="og:url" content="https://iporntv.net/video/486906/slug/">
<meta property="og:image"
      content="https://static.iporntv.net/contents/videos_screenshots/486000/486906/preview.jpg">
<meta property="video:duration" content="511">
<meta property="video:release_date" content="2022-04-30T12:30:55Z">
<script type="application/ld+json">
{"@type": "VideoObject",
 "name": "POV trans girl takes a facial after her ass gets stuffed",
 "description": "Free amateur porn video.",
 "thumbnailUrl": "https://static.iporntv.net/contents/videos_screenshots/486000/486906/preview.jpg",
 "uploadDate": "2022-04-30T12:30:55Z",
 "duration": "PT0H8M31S",
 "keywords": "blowjob, anal, transgender, facial"}
</script></head><body>
<script>
var pcfg = {
  sources: [{
    file: "https://iporntv.net/get_file/3/hash/486000/486906/486906.mp4/?v-acctoken=abc",
    type: "hls"
  }]
};
</script>
</body></html>
"""


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://iporntv.net/embed/486906",
    "https://www.iporntv.net/video/486906/x/",
    "https://iporntv2.net/video/486906/x/",
])
def test_valid_url(url):
    assert re.match(plugin.IPornTVIE._VALID_URL, url)


def test_extract_hls_source(monkeypatch):
    ie = plugin.IPornTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE)
    requested = []

    def fake_m3u8(url, video_id, *args, **kwargs):
        requested.append(url)
        return [{"url": "https://media.example/720p.m3u8",
                 "format_id": "hls-720", "ext": "mp4", "height": 720}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "486906"
    assert info["title"] == (
        "POV trans girl takes a facial after her ass gets stuffed")
    assert info["duration"] == 511
    assert info["upload_date"] == "20220430"
    assert info["thumbnail"].endswith("/preview.jpg")
    assert info["tags"] == ["blowjob", "anal", "transgender", "facial"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["hls-720"]
    assert requested == [
        "https://iporntv.net/get_file/3/hash/486000/486906/"
        "486906.mp4/?v-acctoken=abc"]
