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
    / "xfeed.py"
)
SPEC = importlib.util.spec_from_file_location("xfeed_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

VIDEO_URL = "https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc"

PAGE = """
<html><head>
<meta property="og:url" content="https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc">
<meta property="og:title" content="Sauna prg 4P foursome">
<meta property="og:image" content="https://cdn.example/poster.jpg">
<script>
window.EMBED_URL = "https://cdn.example/main.m3u8"
window.EMBED_ADDED = parseInt("1769960050")
window.EMBED_DURATION = parseInt("2773")
window.VIDEO_ID = 618323
window.EMBED_TITLES = ["Sauna prg 4P foursome", "", "", ""]
window.VIDEO_INFO = {embed_url: "https://cdn.example/main.m3u8",
 duration: parseInt("2773"), video_id: 618323, title: "Sauna prg 4P foursome",
 description: "A sauna foursome", tags: ["amateur blowjob", "cumshot", "sauna"],
 user_nickname: "henrylaforge90",
 d_url: "https://cdn.example/video.mp4"}
window.USER_INFO = {nickname: "henrylaforge90"}
</script></head><body></body></html>
"""


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    VIDEO_URL + "?utm_source=tt",
    "https://www.xfeed.com/video/Sauna-prg-4P-foursome-XQAc",
])
def test_valid_url(url):
    assert re.match(plugin.XfeedIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.XfeedIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE)
    requested = []

    def fake_m3u8(url, video_id, *args, **kwargs):
        requested.append(url)
        return [{"url": "https://cdn.example/720p.m3u8",
                 "format_id": "hls-720", "ext": "mp4", "height": 720}]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "618323"
    assert info["display_id"] == "Sauna-prg-4P-foursome-XQAc"
    assert info["title"] == "Sauna prg 4P foursome"
    assert info["duration"] == 2773
    assert info["upload_date"] == "20260201"
    assert info["description"] == "A sauna foursome"
    assert info["uploader"] == "henrylaforge90"
    assert info["tags"] == ["amateur blowjob", "cumshot", "sauna"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["hls-720"]
    assert requested == ["https://cdn.example/main.m3u8"]
