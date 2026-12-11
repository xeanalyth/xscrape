import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_query_fragment_uses_title_search():
    text = (ROOT / "pornhub.yml").read_text(encoding="utf-8")
    block = text.split("sceneByQueryFragment:", 1)[1].split("performerByName:", 1)[0]
    assert "pornhub_scraper.py" in block
    assert "sceneByQueryFragment" in block
    assert 'queryURL: "{url}"' not in block


def test_scene_name_cleanup_strips_ids_resolution_and_studio():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    assert ph.clean_search_query(
        "5184404 PornPros - Two teens play with each other 720p"
    ) == "Two teens play with each other"
    assert ph.clean_search_query("7267835 TEENFIDELITY Lily Adams 1080p") == (
        "Lily Adams"
    )
    assert ph.clean_search_query("1172400") == "1172400"


def test_query_variants_try_helpful_tokens_first():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    variants = ph.search_query_variants(
        "5184404 PornPros - Two teens play 720p")
    assert variants[0] == "5184404 PornPros Two teens play 720p"
    assert "PornPros Two teens play" in variants
    assert variants[-1] == "Two teens play"


SCENE_PAGE = """
<html><head>
<meta property="og:title" content="Scene Title">
<meta property="og:url" content="https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d">
<meta property="og:image" content="https://ei.phncdn.com/thumb.jpg">
</head><body>
<script>window.dataLayer.push({'videodata': {'video_date_published' : '20171006'}});</script>
<script type="application/ld+json">{"@type": "VideoObject", "duration": "PT00H05M40S"}</script>
<div class="video-actions-tabs"></div>
<div class="video-detailed-info">
  <a href="/channels/nubiles-unscripted" data-label="channel">Nubiles Unscripted</a>
  <a href="/pornstar/sydney-cole" data-label="pornstar">Sydney Cole</a>
  <a href="/pornstar/anya-olsen" data-label="pornstar">Anya Olsen</a>
  <a href="/categories/teen" data-label="category">18-25</a>
  <a href="/video/search?search=college" data-label="tag"><span>college</span></a>
</div>
</body></html>
"""


def test_parse_scene_page_returns_performers_and_tags():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    scene = ph.parse_scene_page(
        SCENE_PAGE,
        "https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d",
    )
    assert scene["title"] == "Scene Title"
    assert scene["code"] == "ph59d707fd62c1d"
    assert scene["date"] == "2017-10-06"
    assert scene["duration"] == 340
    assert scene["studio"] == {
        "name": "Nubiles Unscripted",
        "url": "https://www.pornhub.com/channels/nubiles-unscripted",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Sydney Cole", "Anya Olsen"]
    assert [t["name"] for t in scene["tags"]] == ["18-25", "College"]


def test_query_fragment_fetches_scene_page_for_details(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    url = "https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d"
    monkeypatch.setattr(
        ph, "scene_by_name",
        lambda name: [{"title": "Search hit", "urls": [url]}])
    monkeypatch.setattr(
        ph, "scene_by_url",
        lambda target: {
            "title": "Full scene",
            "urls": [target],
            "performers": [{"name": "Sydney Cole"}],
            "tags": [{"name": "college"}],
        })

    scene = ph.fragment_scene({"title": "Search hit"})
    assert scene["title"] == "Full scene"
    assert [p["name"] for p in scene["performers"]] == ["Sydney Cole"]
    assert [t["name"] for t in scene["tags"]] == ["college"]


def test_scene_by_url_rejects_homepage_redirect(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    class RedirectedResponse:
        status_code = 200
        url = "https://www.pornhub.com/"
        text = "<html><head><title>Pornhub</title></head></html>"

    monkeypatch.setattr(
        ph.session, "get", lambda *args, **kwargs: RedirectedResponse())
    monkeypatch.setattr(ph, "_curl_cffi_requests", None)
    assert ph.scene_by_url(
        "https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d") == {}


def test_scene_by_url_retries_with_impersonation(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    url = "https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d"

    class RedirectedResponse:
        status_code = 200
        url = "https://www.pornhub.com/"
        text = "<html></html>"

    class GoodResponse:
        status_code = 200
        text = SCENE_PAGE

    GoodResponse.url = url

    class FakeCurl:
        @staticmethod
        def get(*args, **kwargs):
            return GoodResponse()

    monkeypatch.setattr(
        ph.session, "get", lambda *args, **kwargs: RedirectedResponse())
    monkeypatch.setattr(ph, "_curl_cffi_requests", FakeCurl)
    scene = ph.scene_by_url(url)
    assert [p["name"] for p in scene["performers"]] == [
        "Sydney Cole", "Anya Olsen"]
    assert [t["name"] for t in scene["tags"]] == ["18-25", "College"]


def test_get_token_retries_blocked_request_with_impersonation(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    class BlockedResponse:
        status_code = 403
        text = ""
        url = "https://www.pornhub.com/"

    class GoodResponse:
        status_code = 200
        text = '<html data-token="abc123"></html>'
        url = "https://www.pornhub.com/"

    class FakeCurl:
        called = False

        @classmethod
        def get(cls, *args, **kwargs):
            cls.called = True
            assert kwargs["impersonate"]
            return GoodResponse()

    monkeypatch.setattr(
        ph.session, "get", lambda *args, **kwargs: BlockedResponse())
    monkeypatch.setattr(ph, "_curl_cffi_requests", FakeCurl)

    assert ph.get_token() == "abc123"
    assert FakeCurl.called


def test_search_retries_blocked_request_with_impersonation(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    class BlockedResponse:
        status_code = 403
        text = ""
        url = "https://www.pornhub.com/video/search"

    class GoodResponse:
        status_code = 200
        text = "<html></html>"
        url = "https://www.pornhub.com/video/search?search=test"

    class FakeCurl:
        called = False

        @classmethod
        def get(cls, *args, **kwargs):
            cls.called = True
            assert kwargs["impersonate"]
            return GoodResponse()

    monkeypatch.setattr(
        ph.session, "get", lambda *args, **kwargs: BlockedResponse())
    monkeypatch.setattr(ph, "_curl_cffi_requests", FakeCurl)
    monkeypatch.setattr(
        ph, "parse_scene_search_results", lambda text: [{"title": "Hit"}])

    assert ph._search_once("test") == [{"title": "Hit"}]
    assert FakeCurl.called


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_scene_by_url_normalises_shorties_links(monkeypatch):
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    captured = {}

    def fake_fetch(url):
        captured["url"] = url
        return SCENE_PAGE, url

    monkeypatch.setattr(ph, "_fetch_scene_page", fake_fetch)
    scene = ph.scene_by_url(
        "https://www.pornhub.com/shorties/ph59d707fd62c1d")
    assert captured["url"] == (
        "https://www.pornhub.com/view_video.php?viewkey=ph59d707fd62c1d")
    assert scene["performers"]


def test_normalise_tag_name_title_caps_and_acronyms():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    assert ph.normalise_tag_name("ass fuck") == "Ass Fuck"
    assert ph.normalise_tag_name("big_ass") == "Big Ass"
    assert ph.normalise_tag_name("blow-job") == "Blow Job"
    assert ph.normalise_tag_name("18-25") == "18-25"
    assert ph.normalise_tag_name("hd porn") == "HD Porn"
    assert ph.normalise_tag_name("pov") == "POV"
    assert ph.normalise_tag_name("  Teen   ") == "Teen"
