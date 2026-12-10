import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "yousex.py"
)
SPEC = importlib.util.spec_from_file_location("yousex_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SCENE_URL = (
    "https://yousex.me/id-92804131/"
    "real-cheating-friends-fuck-my-wife-in-the-ass/"
)
SCENE_HTML = """
<html><head>
<title>Test Scene - YouSexMe</title>
<meta property="og:title" content="Test Scene" />
<meta property="og:image"
      content="https://evocdn.net/i/yousex.me/poster/92804131.jpg" />
<meta name="video:tags" content="hardcore, amateur, swingers" />
<link rel="canonical" href="{url}" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"Article",
  "datePublished":"2026-12-10T07:15:35+07:00"}}
</script>
</head><body>
<script type="text/javascript">
var video_embed = 'https://e.xv-cdn.net/?id=92804131&amp;e=ollhuika796';
var video_data = '{{"video_id":"92804131","title":"Test Scene","thumb":"https://evocdn.net/i/yousex.me/poster/92804131.jpg","duration":540,"source":"xvideos"}}';
</script>
</body></html>
""".format(url=SCENE_URL)

RESOLVER_HTML = """
<html><body><script>
setVideoUrlLow('https://mp4-cdn.example/sd.mp4?token=1');
setVideoUrlHigh('https://mp4-cdn.example/sd.mp4?token=1');
setVideoHLS('https://hls-cdn.example/master.m3u8');
</script></body></html>
"""


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://yousex.me/id-92804131/",
    "https://yousex.me/embed/92804131",
    "https://www.yousex.me/id-92804131/test/?e=abc",
])
def test_valid_url(url):
    assert re.match(plugin.YouSexIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.YouSexIE._VALID_URL, "https://example.com/id-92804131/test/")


def test_extract_resolved_formats(monkeypatch):
    ie = plugin.YouSexIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_download(url, *args, **kwargs):
        calls.append(url)
        if "xv-cdn.net" in url or "webproxy" in url:
            return RESOLVER_HTML
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda *a, **k: [{
            "url": "https://hls-cdn.example/720p.m3u8",
            "ext": "mp4",
            "format_id": "hls-720p",
            "height": 720,
        }])

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "92804131"
    assert info["title"] == "Test Scene"
    assert info["duration"] == 540
    assert info["upload_date"] == "20261210"
    assert info["uploader"] == "xvideos"
    assert info["tags"] == ["hardcore", "amateur", "swingers"]
    assert info["thumbnail"] == (
        "https://evocdn.net/i/yousex.me/poster/92804131.jpg")
    assert {fmt["format_id"] for fmt in info["formats"]} == {"hls-720p", "sd"}
    assert any("video.ollhuika796" in url for url in calls)


def test_falls_back_to_xvideos_extractor(monkeypatch):
    ie = plugin.YouSexIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, *a, **k: SCENE_HTML if "yousex.me" in url else "")

    result = ie._real_extract(SCENE_URL)

    assert result["_type"] == "url"
    assert result["url"] == (
        "https://www.xvideos.com/video.ollhuika796/video")
    assert result["ie_key"] == "XVideos"
