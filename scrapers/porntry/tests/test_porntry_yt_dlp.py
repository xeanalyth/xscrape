import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "porntry.py"
)
SPEC = importlib.util.spec_from_file_location("porntry_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

PAGE_URL = (
    "https://www.porntry.com/videos/12345678/"
    "0123456789abcdef0123456789abcdef/"
)
PAGE_HTML = """
<html><head>
<title>Test Scene - PornTry.com</title>
<meta property="og:title" content="Test Scene" />
<meta property="og:image" content="https://img.porntry.com/1/preview.jpg" />
<link rel="canonical" href="{url}" />
</head><body>
<h1 class="headline__title">Test Scene</h1>
<video poster="https://img.porntry.com/1/medium.jpg">
  <source src='https://www.porntry.com/get_file/0/sd.mp4?token=1'
          type='video/mp4' label="480p">
  <source src='https://www.porntry.com/get_file/0/hd.mp4?token=1'
          type='video/mp4' label="720p">
</video>
<div class="video-links">
  <div class="video-links__row">
    <span class="video-links__title">Pornstars:</span>
    <div class="video-links__list">
      <a class="video-links__link"
         href="https://www.porntry.com/models/alice/">Alice</a>
      <a class="video-links__link"
         href="https://www.porntry.com/models/bob/">Bob</a>
    </div>
  </div>
  <div class="video-links__row">
    <span class="video-links__title">Categories:</span>
    <div class="video-links__list">
      <a class="video-links__link"
         href="https://www.porntry.com/categories/anal/">Anal</a>
    </div>
  </div>
  <div class="video-links__row">
    <span class="video-links__title">Added by:</span>
    <div class="video-links__list"><span>Uploader123</span></div>
  </div>
</div>
</body></html>
""".format(url=PAGE_URL)


@pytest.mark.parametrize("url", [
    PAGE_URL,
    "https://www.porntry.com/videos/12345678/",
    "https://www.porntry.com/embed/12345678",
])
def test_valid_url(url):
    assert re.match(plugin.PorntryIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.PorntryIE._VALID_URL,
        "https://example.com/videos/12345678/test/",
    )


def test_extract(monkeypatch):
    ie = plugin.PorntryIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE_HTML)
    monkeypatch.setattr(ie, "_check_formats", lambda *a, **k: None)

    info = ie._real_extract(PAGE_URL)

    assert info["id"] == "12345678"
    assert info["title"] == "Test Scene"
    assert info["cast"] == ["Alice", "Bob"]
    assert info["tags"] == ["Anal"]
    assert info["uploader"] == "Uploader123"
    assert info["thumbnail"] == "https://img.porntry.com/1/preview.jpg"
    assert info["webpage_url"] == PAGE_URL
    assert {fmt["height"] for fmt in info["formats"]} == {480, 720}
    assert {fmt["format_id"] for fmt in info["formats"]} == {"480p", "720p"}


def test_download_labels_win_over_source_labels(monkeypatch):
    """A repeated <source> URL must not hide the real 480p download link."""
    html = """
    <html><head><title>Test Scene - PornTry.com</title>
    <link rel="canonical" href="{url}" /></head><body>
    <h1 class="headline__title">Test Scene</h1>
    <video>
      <source src='https://www.porntry.com/get_file/0/sd.mp4?token=1'
              type='video/mp4' label="720p">
      <source src='https://www.porntry.com/get_file/0/sd.mp4?token=1'
              type='video/mp4' label="480p">
    </video>
    <a class="video-links__link"
       href="https://www.porntry.com/get_file/0/sd.mp4?token=1">480p (1 Mb)</a>
    <a class="video-links__link"
       href="https://www.porntry.com/get_file/0/hd.mp4?token=1">720p (2 Mb)</a>
    </body></html>
    """.format(url=PAGE_URL)
    ie = plugin.PorntryIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)
    monkeypatch.setattr(ie, "_check_formats", lambda *a, **k: None)

    info = ie._real_extract(PAGE_URL)

    by_url = {fmt["url"]: fmt for fmt in info["formats"]}
    assert by_url["https://www.porntry.com/get_file/0/sd.mp4?token=1"][
        "height"] == 480
    assert by_url["https://www.porntry.com/get_file/0/hd.mp4?token=1"][
        "height"] == 720


def test_unreachable_format_is_dropped(monkeypatch):
    """A 404 logo/rendition must not be chosen as the best format."""
    from yt_dlp.utils import ExtractorError

    ie = plugin.PorntryIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE_HTML)

    def request_webpage(url, *args, **kwargs):
        if "/hd.mp4" in url:
            raise ExtractorError("HTTP Error 404: Not Found", expected=True)
        return object()

    monkeypatch.setattr(ie, "_request_webpage", request_webpage)
    info = ie._real_extract(PAGE_URL)

    assert [fmt["height"] for fmt in info["formats"]] == [480]


def test_all_unreachable_formats_fail(monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie = plugin.PorntryIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE_HTML)

    def request_webpage(*args, **kwargs):
        raise ExtractorError("HTTP Error 404: Not Found", expected=True)

    monkeypatch.setattr(ie, "_request_webpage", request_webpage)
    with pytest.raises(ExtractorError, match="No reachable video file"):
        ie._real_extract(PAGE_URL)
