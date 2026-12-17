import importlib.util
import json
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "xhamster_scraper.py"
SPEC = importlib.util.spec_from_file_location("xhamster_scraper", SCRAPER)
xhamster = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xhamster)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_DESKTOP = (FIXTURES / "video_desktop.html").read_text(encoding="utf-8")
VIDEO_MOBILE = (FIXTURES / "video_mobile.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

VIDEO_URL = "https://xhamster.com/videos/femaleagent-shy-beauty-takes-the-bait-1509445"
MOBILE_VIDEO_URL = "https://xhamster.com/videos/xhBcJis"
PERFORMER_URL = "https://xhamster.com/pornstars/demi-hawks"


def test_parse_desktop_scene():
    scene = xhamster.parse_scene(VIDEO_DESKTOP, VIDEO_URL)

    assert scene["title"] == "FemaleAgent Shy beauty takes the bait"
    assert scene["urls"][0] == "https://xhamster.com/videos/1509445"
    assert scene["date"] == "2012-10-14"
    assert scene["duration"] == 893
    assert scene["studio"] == {
        "name": "Fake Hub",
        "urls": ["https://xhamster.com/channels/fake-hub"],
    }
    assert {"name": "Amateur"} in scene["tags"]
    assert {"name": "Milfed"} in scene["tags"]
    assert "performers" not in scene


def test_parse_mobile_scene():
    scene = xhamster.parse_scene(VIDEO_MOBILE, MOBILE_VIDEO_URL)

    assert scene["title"].startswith("Sexy teen Demi Hawks")
    assert scene["urls"][0] == "https://xhamster.com/videos/xhBcJis"
    assert scene["details"].startswith("Romantic evening")
    assert scene["duration"] == 910
    assert "s(w:640,h:360)" in scene["image"]
    assert scene["studio"] == {
        "name": "OopsFamily",
        "urls": ["https://xhamster.com/channels/oops-family"],
    }
    assert scene["performers"] == [
        {"name": "Demi Hawks"},
        {"name": "Dorian Del Isla"},
    ]
    assert {"name": "Teen"} in scene["tags"]
    assert {"name": "Bareback"} not in scene["tags"]


def test_parse_search():
    results = xhamster.parse_search(SEARCH_HTML, limit=5)

    assert len(results) == 5
    assert results[0]["title"].startswith("Sexy teen Demi Hawks")
    assert results[0]["urls"][0] == "https://xhamster.com/videos/xhBcJis"
    assert results[0]["date"] == "2024-11-27"
    assert results[0]["duration"] == 910
    assert results[0]["image"].startswith("https://ic-vt-nss.xhcdn.com/")


def test_performer_slug_from_creators_url():
    assert xhamster.performer_slug_from(
        "https://xhamster.com/creators/marie-hardon") == "marie-hardon"
    assert xhamster.performer_slug_from(
        "https://xhamster.com/pornstars/demi-hawks/") == "demi-hawks"


def test_fetch_performer_keeps_creators_path(monkeypatch):
    requested = []

    def fake_http_text(url, *args, **kwargs):
        requested.append(url)
        return PERFORMER_HTML

    monkeypatch.setattr(xhamster, "http_text", fake_http_text)
    monkeypatch.setattr(xhamster, "fetch_performer_avatar", lambda *a: None)
    xhamster.fetch_performer("https://xhamster.com/creators/marie-hardon")
    assert requested[0] == "https://xhamster.com/creators/marie-hardon"


def test_parse_performer():
    performer = xhamster.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Demi Hawks"
    assert performer["urls"][0] == PERFORMER_URL
    assert performer["gender"] == "Female"
    assert performer["country"] == "US"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Blonde"
    assert performer["eye_color"] == "Brown"
    assert performer["height"] == "149"
    assert performer["weight"] == "40"
    assert performer["measurements"] == "30B-22-34"
    assert performer["tattoos"] == "Yes"
    assert performer["piercings"] == "Yes"


def _assert_no_deprecated_url(value):
    if isinstance(value, dict):
        assert "url" not in value, value
        for item in value.values():
            _assert_no_deprecated_url(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_deprecated_url(item)


def test_stash_output_uses_urls():
    # Stash logs `unknown field "url"` for the deprecated singular key. Keep
    # every scene/performer/studio response on the `urls` schema, including
    # nested objects.
    _assert_no_deprecated_url(xhamster.parse_scene(VIDEO_DESKTOP, VIDEO_URL))
    _assert_no_deprecated_url(xhamster.parse_scene(VIDEO_MOBILE, MOBILE_VIDEO_URL))
    _assert_no_deprecated_url(xhamster.parse_search(SEARCH_HTML, limit=5))
    _assert_no_deprecated_url(
        xhamster.parse_performer(PERFORMER_HTML, PERFORMER_URL))


@pytest.mark.parametrize("value,expected", [
    ("FemaleAgent Shy beauty takes the bait - xHamster.com - XXX Videos",
     "FemaleAgent Shy beauty takes the bait"),
    ("Scene [xhBcJis].mp4", "Scene"),
    ("Scene - XHamster.com.mp4", "Scene"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
    ("5200970 Painful anal sex for gothic ass slut",
     "Painful anal sex for gothic ass slut"),
    ("5200970_Painful anal sex for gothic ass slut_720p.mp4",
     "Painful anal sex for gothic ass slut 720p"),
])
def test_clean_title(value, expected):
    assert xhamster.clean_title(value) == expected


def test_pick_best_scene():
    scenes = xhamster.parse_search(SEARCH_HTML, limit=5)

    exact = xhamster.pick_best(scenes, scenes[0]["title"])
    assert exact is scenes[0]

    prefix = xhamster.pick_best(scenes, scenes[0]["title"] + " extended cut")
    assert prefix is scenes[0]

    assert xhamster.pick_best([], "anything") is None


@pytest.mark.parametrize("value,expected", [
    ("Scene [xhBcJis].mp4", "xhBcJis"),
    ("Scene [1509445].mp4", "1509445"),
    ("xhBcJis_Some Title.mp4", "xhBcJis"),
    ("Some Title xhBcJis.mp4", "xhBcJis"),
    ("Just A Title.mp4", None),
])
def test_filename_video_id(value, expected):
    assert xhamster.filename_video_id(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("1509445", "https://xhamster.com/videos/1509445"),
    (VIDEO_URL, "https://xhamster.com/videos/1509445"),
    ("https://xhamster.com/videos/xhBcJis", "https://xhamster.com/videos/xhBcJis"),
    ("https://xhamster19.com/videos/some-title-1509445",
     "https://xhamster.com/videos/1509445"),
    ("https://xhaccess.com/videos/some-title-1509445",
     "https://xhamster.com/videos/1509445"),
    ("https://xhamster.com/movies/2272726/amber.html",
     "https://xhamster.com/videos/2272726"),
])
def test_video_id_and_url_helpers(value, expected):
    assert xhamster.video_url_from(value) == expected


def test_non_xhamster_url_raises():
    with pytest.raises(xhamster.ScraperError):
        xhamster.video_id_from("https://example.com/videos/1509445")


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        xhamster, "http_text", lambda *args, **kwargs: VIDEO_DESKTOP)

    scene = xhamster.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"] == "FemaleAgent Shy beauty takes the bait"
    assert scene["date"] == "2012-10-14"


def test_stash_scene_by_name_enriches_best_match(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            return SEARCH_HTML
        if "xhBcJis" in url:
            return VIDEO_MOBILE
        return VIDEO_DESKTOP

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    results = xhamster.stash_action("sceneByName", {
        "name": "Sexy teen Demi Hawks seduces and fucks stepdad's monster "
                "cock in rough fuck",
    })

    assert len(results) == 5
    best = results[0]
    assert best["urls"][0] == "https://xhamster.com/videos/xhBcJis"
    assert best["details"].startswith("Romantic evening")
    assert {"name": "Teen"} in best["tags"]
    assert best["performers"]
    assert "details" not in results[1]


def test_stash_scene_by_name_strips_leading_video_id(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            seen.append(url)
            return SEARCH_HTML
        if "xhBcJis" in url:
            return VIDEO_MOBILE
        return VIDEO_DESKTOP

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    results = xhamster.stash_action("sceneByName", {
        "name": "1509445 Sexy teen Demi Hawks seduces and fucks stepdad's "
                "monster cock in rough fuck",
    })

    assert seen and "1509445" not in seen[0]
    assert results[0]["urls"][0] == "https://xhamster.com/videos/xhBcJis"
    assert results[0]["details"].startswith("Romantic evening")


def test_fetch_video_loads_missing_details_from_mobile(monkeypatch):
    desktop = {
        "title": "FemaleAgent Shy beauty takes the bait",
        "urls": [VIDEO_URL],
        "image": "https://ic-vt-nss.xhcdn.com/a/abc/s(w:1280,h:720),webp/1.jpg",
        "duration": 893,
    }

    def fake_http(url, *args, **kwargs):
        return "mobile" if kwargs.get("mobile") else "desktop"

    original_parse = xhamster.parse_scene

    def fake_parse(markup, url=None):
        if markup == "desktop":
            return dict(desktop)
        return original_parse(VIDEO_MOBILE, url)

    monkeypatch.setattr(xhamster, "http_text", fake_http)
    monkeypatch.setattr(xhamster, "parse_scene", fake_parse)

    scene = xhamster.fetch_video(VIDEO_URL)

    assert scene["details"].startswith("Romantic evening")
    assert "s(w:1280,h:720)" in scene["image"]


def test_stash_scene_by_fragment_id(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return VIDEO_DESKTOP

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    scene = xhamster.stash_action("sceneByFragment", {
        "files": [{"path": "/media/FemaleAgent [1509445].mp4"}],
    })

    assert scene["title"] == "FemaleAgent Shy beauty takes the bait"
    assert "https://xhamster.com/videos/1509445" in calls


def test_stash_scene_by_fragment_title(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "/search/" in url else VIDEO_MOBILE

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    scene = xhamster.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Sexy teen Demi Hawks.mp4"}],
    })

    assert scene["title"].startswith("Sexy teen Demi Hawks")
    assert scene["urls"][0] == "https://xhamster.com/videos/xhBcJis"


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        xhamster, "http_text", lambda *args, **kwargs: "<html></html>")

    assert xhamster.stash_action("sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        xhamster, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = xhamster.stash_action("performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Demi Hawks"
    assert performer["gender"] == "Female"


def test_best_image_prefers_larger_variant():
    small = "https://cdn/a/x/b(2),s(w:16,h:9),webp/1.jpg"
    medium = "https://cdn/a/y/s(w:320,h:180),webp/2.jpg"
    large = "https://cdn/a/z/s(w:640,h:360),webp/3.jpg"
    original = "https://cdn/a/q/webp/4.jpg"

    assert xhamster._best_image(small, medium, large) == large
    assert xhamster._best_image(small, original, medium) == original
    assert xhamster._best_image(None, {}) is None


def test_fetch_video_merges_larger_mobile_image(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return VIDEO_MOBILE if kwargs.get("mobile") else VIDEO_DESKTOP

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    scene = xhamster.fetch_video(VIDEO_URL)

    assert scene["date"] == "2012-10-14"
    assert "s(w:640,h:360)" in scene["image"]


def test_fetch_performer_avatar_from_search_suggestions(monkeypatch):
    search = (
        '<script>window.initials = {"entity": {"suggestionCreators": ['
        '{"name": "Demi Hawks", "type": "pornstar", '
        '"link": "https://xhamster.com/pornstars/demi-hawks", '
        '"logo": "https://ic-tt-nss.xhcdn.com/a/full/webp/000/147/021/avatar1.jpg"'
        '}]}};</script>'
    )
    monkeypatch.setattr(
        xhamster, "http_text", lambda *args, **kwargs: search)

    assert xhamster.fetch_performer_avatar("Demi Hawks", "demi-hawks") == (
        "https://ic-tt-nss.xhcdn.com/a/full/webp/000/147/021/avatar1.jpg")


def test_fetch_performer_uses_full_avatar(monkeypatch):
    search = (
        '<script>window.initials = {"entity": {"suggestionCreators": ['
        '{"name": "Demi Hawks", "link": "https://xhamster.com/pornstars/demi-hawks", '
        '"logo": "https://ic-tt-nss.xhcdn.com/a/full/webp/000/147/021/avatar1.jpg"'
        '}]}};</script>'
    )

    def fake_http(url, *args, **kwargs):
        return search if "/search/" in url else PERFORMER_HTML

    monkeypatch.setattr(xhamster, "http_text", fake_http)

    performer = xhamster.fetch_performer(PERFORMER_URL)

    assert performer["image"] == (
        "https://ic-tt-nss.xhcdn.com/a/full/webp/000/147/021/avatar1.jpg")


def test_curl_proxy_resolves_dns_through_socks():
    assert xhamster._curl_proxy(
        "socks5://user:pass@proxy:1080") == "socks5h://user:pass@proxy:1080"
    assert xhamster._curl_proxy(
        "socks4://user:pass@proxy:1080") == "socks4a://user:pass@proxy:1080"
    assert xhamster._curl_proxy(
        "http://user:pass@proxy:3128") == "http://user:pass@proxy:3128"


def test_initials_handles_braces_in_strings():
    markup = (
        '<script>window.initials = {"title": "a } b { c", '
        '"videoModel": {"id": 1}};</script>'
    )

    assert xhamster._initials(markup)["title"] == "a } b { c"
    assert xhamster._initials(markup)["videoModel"]["id"] == 1
