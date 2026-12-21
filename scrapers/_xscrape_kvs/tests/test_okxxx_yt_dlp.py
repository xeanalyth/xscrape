import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
)
SPEC = importlib.util.spec_from_file_location("kvs_yt_dlp_okxxx", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SCENE_URL = "https://ok.xxx/video/123456/"
EMBED_URL = "https://ok.xxx/embed/123456"

SCENE_HTML = """
<html><head>
<title>Video 🌶️ Test Model Scene Title - OK.XXX</title>
<link rel="canonical" href="https://ok.xxx/video/123456/"/>
<meta property="og:image" content="https://static.ok.xxx/contents/videos_screenshots/123000/123456/640x360/1.jpg"/>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "VideoObject",
  "name": "Test Model Scene Title",
  "description": "A longer scene description used for details.",
  "actor": ["Test Model", "Second Model"],
  "author": "Test Studio",
  "keywords": ["hd", "blowjob", "anal"],
  "duration": "PT00H06M26S",
  "thumbnailUrl": "https://static.ok.xxx/contents/videos_screenshots/123000/123456/640x360/1.jpg",
  "embedUrl": "https://ok.xxx/embed/123456",
  "uploadDate": "2025-08-16T02:37:11+00:00"
}
</script>
</head><body>
<video>
  <source src="https://ok.xxx/get_file/13/hash-a/123000/123456/123456_360p.mp4/" type="video/mp4" title="Auto" label="Auto" class="video_Auto">
  <source src="https://ok.xxx/get_file/13/hash-a/123000/123456/123456_360p.mp4/" type="video/mp4" title="360p" label="360p" class="video_360p">
  <source src="https://ok.xxx/get_file/13/hash-b/123000/123456/123456.mp4/" type="video/mp4" title="480p" label="480p" class="video_480p">
  <source src="https://ok.xxx/get_file/13/hash-c/123000/123456/123456_720p.mp4/" type="video/mp4" title="720p" label="720p" class="video_720p">
</video>
</body></html>
"""


def make_ie():
    return plugin.OkXxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_okxxx_valid_urls():
    for url in (
        SCENE_URL,
        "https://ok.xxx/video/123456/?ad_sub=1&utm_source=test",
        "https://www.ok.xxx/video/123456/",
        "https://de.ok.xxx/video/123456/",
        EMBED_URL,
    ):
        assert re.match(plugin.OkXxxIE._VALID_URL, url)


def test_okxxx_extract(monkeypatch):
    ie = make_ie()
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(SCENE_URL)

    assert requested == [SCENE_URL]
    assert info["id"] == "123456"
    assert info["title"] == "Test Model Scene Title"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 386
    assert info["upload_date"] == "20250816"
    assert info["thumbnail"] == (
        "https://static.ok.xxx/contents/videos_screenshots/"
        "123000/123456/640x360/1.jpg"
    )
    assert info["cast"] == ["Test Model", "Second Model"]
    assert info["tags"] == ["hd", "blowjob", "anal"]
    assert info["uploader"] == "Test Studio"
    assert info["description"] == "A longer scene description used for details."

    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "360p", "480p", "720p"]
    assert [fmt["height"] for fmt in info["formats"]] == [360, 480, 720]
    assert {fmt["ext"] for fmt in info["formats"]} == {"mp4"}
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": SCENE_URL}
        assert fmt["url"].startswith("https://ok.xxx/get_file/")


def test_okxxx_embed_uses_canonical_page(monkeypatch):
    ie = make_ie()
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(EMBED_URL)

    assert requested == [SCENE_URL]
    assert info["webpage_url"] == SCENE_URL


def test_okxxx_title_only_description_is_dropped(monkeypatch):
    ie = make_ie()
    page = SCENE_HTML.replace(
        '"description": "A longer scene description used for details."',
        '"description": "Test Model Scene Title"',
    )
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *a, **k: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert "description" not in info
