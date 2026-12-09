import importlib.util
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "qorno.py"
)
SPEC = importlib.util.spec_from_file_location("qorno_plugin", PLUGIN)
qorno = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qorno)

FIXTURES = Path(__file__).parent / "fixtures"
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "scene_search.html").read_text(encoding="utf-8")


def _first_out_url(html_text):
    import html
    return html.unescape(
        re.search(r'href="(/out/\?l=[^"]+)"', html_text).group(1))


OUT_URL = "https://www.qorno.com" + _first_out_url(PERFORMER_HTML)
TARGET_URL = (
    "https://around.xxx/videos/1156482/"
    "brandi-love-interracial-porn?aff=10"
)


@pytest.fixture
def extractor():
    return qorno.QornoIE(YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    "https://www.qorno.com/out/?l=abc",
    "https://qorno.com/out/?l=abc&c=1",
    "http://www.qorno.com/out/?l=abc",
])
def test_suitable_urls(url):
    assert qorno.QornoIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.qorno.com/",
    "https://www.qorno.com/new",
    "https://www.qorno.com/pornstar/brandi-love",
    "https://www.qorno.com/category/interracial",
    "https://example.com/out/?l=abc",
])
def test_unsuitable_urls(url):
    assert not qorno.QornoIE.suitable(url)


def test_decode_out_target():
    assert qorno.decode_out_target(OUT_URL) == TARGET_URL
    assert qorno.decode_out_target("https://www.qorno.com/new") is None
    assert qorno.decode_out_target(
        "https://www.qorno.com/out/?l=!!!") is None


def test_extract_returns_url_result(extractor):
    info = extractor._real_extract(OUT_URL)

    assert info["_type"] == "url"
    assert info["url"] == TARGET_URL


def test_extract_rejects_invalid_payload(extractor):
    with pytest.raises(ExtractorError):
        extractor._real_extract("https://www.qorno.com/out/?l=abc")


def test_extractor_does_not_download(extractor):
    # _real_extract must only decode the payload; any network access here
    # would be a bug.  Replace the downloader method with a tripwire.
    def fail(*args, **kwargs):
        raise AssertionError("Qorno extractor must not perform network I/O")

    extractor._download_webpage = fail
    extractor._download_json = fail
    info = extractor._real_extract(OUT_URL)
    assert info["url"] == TARGET_URL


def test_second_fixture_out_url():
    url = "https://www.qorno.com" + _first_out_url(SEARCH_HTML)
    target = qorno.decode_out_target(url)
    assert target.startswith("https://xh.partners/")


@pytest.mark.parametrize("url", [
    "https://around.xxx/videos/1156482/brandi-love-interracial-porn",
    "https://www.around.xxx/videos/1156482/",
    "https://around.xxx/embed/1156482",
])
def test_around_xxx_suitable_urls(url):
    assert qorno.AroundXxxIE.suitable(url)


def test_around_xxx_extract_formats(monkeypatch):
    extractor = qorno.AroundXxxIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = """
    <html><head>
      <title>Brandi Love interracial porn | Around.xxx</title>
      <meta property="og:description" content="A test scene.">
      <meta property="og:image" content="https://cdn.example/poster.jpg">
      <script type="application/ld+json">
        {"@type": "VideoObject", "duration": "PT12M34S"}
      </script>
    </head><body>
      <video>
        <source src="https://kvs.around.xxx/get_file/5/hash/64000/64539/64539.mp4/">
        <source src="https://kvs.around.xxx/get_file/5/hash/64000/64539/64539_720p.mp4/">
      </video>
    </body></html>
    """
    monkeypatch.setattr(
        extractor, "_download_webpage", lambda *args, **kwargs: page)
    info = extractor._real_extract(TARGET_URL)

    assert info["id"] == "1156482"
    assert info["title"] == "Brandi Love interracial porn"
    assert info["duration"] == 754
    assert info["formats"][0]["height"] == 720
    assert len(info["formats"]) == 2
