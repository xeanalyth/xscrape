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
    / "fetishshrine.py"
)
SPEC = importlib.util.spec_from_file_location("fetishshrine_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

VIDEO_URL = (
    "https://www.fetishshrine.com/videos/4912805/"
    "watch-as-busty-housewife-gets-banged-while-husband-watches-in-awe/"
)

PAGE = """
<html><head>
<meta property="og:url" content="https://www.fetishshrine.com/videos/4912805/slug/">
<meta property="og:title" content="Watch as busty housewife">
<meta property="og:description" content="Husband watching his busty wife">
<script type="application/ld+json">
{"@type": "VideoObject",
 "name": "Watch as busty housewife gets banged while husband watches in awe",
 "description": "Husband watching his busty wife get fucked",
 "thumbnailUrl": "https://cdn.example/preview.jpg",
 "uploadDate": "2025-11-18T06:36:04Z",
 "duration": "PT0H38M07S"}
</script></head><body>
<script>
var flashvars = {
  video_id: '4912805',
  video_title: 'Watch as busty housewife gets banged while husband watches in awe',
  video_categories: 'Blowjob, Cumshot, Milf',
  video_tags: 'milf, wife, housewife, big tits, facial',
  video_models: 'Zoey Uso',
  video_url: 'https://www.fetishshrine.com/get_file/3/hash/4912000/4912805/4912805.mp4/?v-acctoken=abc',
  video_url_hd: '1',
  preview_url: 'https://cdn.example/preview.jpg'
};
</script>
</body></html>
"""


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.fetishshrine.com/embed/4912805",
    "https://fetishshrine.com/videos/4912805/x/",
])
def test_valid_url(url):
    assert re.match(plugin.FetishShrineIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.FetishShrineIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "4912805"
    assert info["title"] == (
        "Watch as busty housewife gets banged while husband watches in awe")
    assert info["duration"] == 2287
    assert info["upload_date"] == "20251118"
    assert info["cast"] == ["Zoey Uso"]
    assert info["categories"] == ["Blowjob", "Cumshot", "Milf"]
    assert info["tags"] == [
        "Blowjob", "Cumshot", "Milf", "wife", "housewife", "big tits",
        "facial"]
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "hd"
    assert fmt["preference"] == 1
    assert fmt["url"].startswith(
        "https://www.fetishshrine.com/get_file/3/hash/")
