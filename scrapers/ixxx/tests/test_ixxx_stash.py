import html
import importlib.util
import json
import urllib.parse
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "ixxx_scraper.py"
SPEC = importlib.util.spec_from_file_location("ixxx_scraper", SCRAPER)
ixxx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ixxx)

FIXTURES = Path(__file__).parent / "fixtures"
CARDS_HTML = (FIXTURES / "cards.html").read_text(encoding="utf-8")
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
AGE_GATE_HTML = (FIXTURES / "age_gate.html").read_text(encoding="utf-8")
CLOUDFLARE_HTML = (FIXTURES / "cloudflare.html").read_text(encoding="utf-8")

BASE = "https://www.ixxx.com"
OUT_PATH = html.unescape(
    next(
        match.group(1)
        for match in __import__("re").finditer(
            r'href="(/out/\?[^"]+)"', CARDS_HTML)
    )
)
OUT_URL = urllib.parse.urljoin(BASE, OUT_PATH)
OUT_TARGET = (
    "https://xozilla.xxx/videos/323224/"
    "hot-milf-angela-white-crazy-office-sex/")
SCENE_URL = (
    "https://www.ixxx.com/video/323224/"
    "hot-milf-angela-white-crazy-office-sex")
PERFORMER_URL = "https://www.ixxx.com/pornstar/angela-white"


def test_normalize_proxy():
    assert ixxx._normalize_proxy("socks5://127.0.0.1:1080") == (
        "socks5h://127.0.0.1:1080")
    assert ixxx._normalize_proxy("socks4://127.0.0.1:1080") == (
        "socks4a://127.0.0.1:1080")
    assert ixxx._normalize_proxy("http://127.0.0.1:8080") == (
        "http://127.0.0.1:8080")


def test_cookie_header_from_environment(monkeypatch):
    monkeypatch.setenv("IXXX_COOKIE", "ageVerification=abc123")
    assert ixxx._headers()["Cookie"] == "ageVerification=abc123"


def test_outbound_target_decodes_payload():
    assert ixxx._outbound_target(OUT_URL) == OUT_TARGET


def test_outbound_target_rejects_missing_payload():
    assert ixxx._outbound_target(f"{BASE}/out/") is None
    assert ixxx._outbound_target(f"{BASE}/out/?l=not-a-payload") is None


def test_parse_scene_list():
    scenes = ixxx.parse_scene_list(CARDS_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == "Hot MILF Angela White crazy office sex"
    assert first["url"] == OUT_URL
    assert first["image"] == (
        "https://c2.ttcache.com/thumbnail/LjIZgCqiWd4/288x162/5.jpg")
    assert first["duration"] == 45 * 60 + 19
    assert first["studio"] == {
        "name": "Xozilla",
        "url": f"{BASE}/source/xozilla",
    }
    assert first["rating"] == 73
    stripped = ixxx._stash_result(first)
    assert "rating" not in stripped
    assert stripped["duration"] == str(first["duration"])
    assert first["date"]
    assert scenes[1]["title"] == "Busty Angela White hot porn video"
    assert scenes[1]["duration"] == 39 * 60 + 7


def test_parse_scene():
    scene = ixxx.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Hot MILF Angela White crazy office sex"
    assert scene["details"] == "Angela White takes charge in the office."
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2025-05-04"
    assert scene["image"] == (
        "https://c2.ttcache.com/thumbnail/LjIZgCqiWd4/1280x720/5.jpg")
    assert scene["duration"] == 45 * 60 + 19
    assert scene["studio"] == {
        "name": "Xozilla",
        "url": "https://xozilla.xxx/",
    }
    assert [item["name"] for item in scene["performers"]] == [
        "Angela White", "Mick Blue"]
    assert {item["name"] for item in scene["tags"]} >= {
        "MILF", "Office"}


def test_parse_scene_outbound_keeps_ixxx_url():
    scene = ixxx.parse_scene(SCENE_HTML, OUT_URL, base=OUT_TARGET)

    assert scene["url"] == OUT_URL
    assert scene["title"] == "Hot MILF Angela White crazy office sex"
    assert scene["duration"] == 45 * 60 + 19


def test_parse_performer():
    performer = ixxx.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Angela White"
    assert performer["url"] == PERFORMER_URL
    assert "image" not in performer
    assert {tag["name"] for tag in performer["tags"]} >= {
        "Big Tits", "Blonde Big Tits"}


def test_parse_tags_strips_usage_counts():
    markup = """
        <a href="/c/big-ass">Big Ass
          <span class="badge badge-text badge-xsm">16.8M</span></a>
        <a href="/c/perfect-body-teen">Perfect Body Teen
          <span class="badge badge-xsm">18+</span>
          <span class="badge badge-text badge-xsm">208K</span></a>
        <a href="/c/obscure">Obscure
          <span class="badge badge-text badge-xsm">846</span></a>
        <a href="/c/4k">4K</a>
    """

    assert ixxx._parse_tags(markup, BASE) == [
        {"name": "Big Ass"},
        {"name": "Perfect Body Teen 18+"},
        {"name": "Obscure"},
        {"name": "4K"},
    ]


def test_parse_performer_list():
    performers = ixxx.parse_performer_list(PERFORMER_HTML)

    assert [item["name"] for item in performers] == [
        "Mick Blue", "Manuel Ferrara", "Ava Addams"]
    assert performers[0]["url"] == f"{BASE}/pornstar/mick-blue"


def test_parse_performer_suggestions():
    payload = {
        "results": {
            "pornstar": [
                {"name": "Angela White", "suggestion": "white"},
                {"name": "Angel Young", "suggestion": "young"},
            ]
        }
    }
    assert ixxx.parse_performer_suggestions(payload) == [
        {"name": "Angela White", "url": f"{BASE}/pornstar/angela-white"},
        {"name": "Angel Young", "url": f"{BASE}/pornstar/angel-young"},
    ]


def test_scene_url_helpers():
    assert ixxx.scene_url_from(OUT_URL) == OUT_URL
    assert ixxx.scene_url_from("/video/323224/slug") == (
        f"{BASE}/video/323224/slug")
    assert ixxx.performer_url_from("/pornstar/angela-white") == PERFORMER_URL
    assert ixxx.performer_url_from_name("Angela White") == PERFORMER_URL

    with pytest.raises(ixxx.ScraperError):
        ixxx.scene_url_from("https://example.com/video/1")
    with pytest.raises(ixxx.ScraperError):
        ixxx.performer_url_from("https://example.com/models/x")


@pytest.mark.parametrize("value,expected", [
    (
        "Hot MILF Angela White - IXXX.com.mp4",
        "Hot MILF Angela White",
    ),
    (
        "Hot.MILF.Angela.White.1080p.mp4",
        "Hot MILF Angela White 1080p",
    ),
    ("Scene [abcd1234]", "Scene"),
    ("Favorite Scene - XXX Videos", "Favorite Scene"),
])
def test_clean_title(value, expected):
    assert ixxx.clean_title(value) == expected


def test_scene_by_url_outbound(monkeypatch):
    requested = []

    def fake_fetch(url):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(ixxx, "_fetch", fake_fetch)

    scene = ixxx.scene_by_url(OUT_URL)

    assert requested == [OUT_TARGET]
    assert scene["url"] == OUT_URL
    assert scene["title"] == "Hot MILF Angela White crazy office sex"
    assert scene["duration"] == 45 * 60 + 19


def test_scene_by_url_outbound_fallback(monkeypatch):
    def fail(url):
        raise ixxx.ScraperError("source site is down")

    monkeypatch.setattr(ixxx, "_fetch", fail)

    scene = ixxx.scene_by_url(OUT_URL)

    assert scene["url"] == OUT_URL
    assert scene["title"] == "Hot Milf Angela White Crazy Office Sex"
    assert scene["studio"]["name"] == "xozilla.xxx"


def test_scene_by_url_legacy_page(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: SCENE_HTML)

    scene = ixxx.scene_by_url(SCENE_URL)

    assert scene["url"] == SCENE_URL
    assert scene["title"] == "Hot MILF Angela White crazy office sex"


def test_search_scenes(monkeypatch):
    requested = []

    def fake_fetch(url):
        requested.append(url)
        return CARDS_HTML

    monkeypatch.setattr(ixxx, "_fetch", fake_fetch)

    scenes = ixxx.search_scenes("angela white")

    assert requested == [
        f"{BASE}/searching/?queryString=angela+white"]
    assert len(scenes) == 2


def test_scene_by_name(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: CARDS_HTML)

    scenes = ixxx.scene_by_name("angela white")

    assert [scene["title"] for scene in scenes] == [
        "Hot MILF Angela White crazy office sex",
        "Busty Angela White hot porn video",
    ]


def test_scene_by_fragment(monkeypatch):
    def fake_fetch(url):
        if "/searching/" in url:
            return CARDS_HTML
        return SCENE_HTML

    monkeypatch.setattr(ixxx, "_fetch", fake_fetch)

    scene = ixxx.stash_action("sceneByFragment", {
        "files": [{
            "path": "/data/media/"
                    "Hot MILF Angela White crazy office sex - IXXX.com.mp4",
        }],
    })

    assert scene["url"] == OUT_URL
    assert scene["title"] == "Hot MILF Angela White crazy office sex"


def test_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: CARDS_HTML)

    assert ixxx.scene_by_fragment({"title": "zzzzzzzz"}) == {}


def test_scene_by_query_fragment_url(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: SCENE_HTML)

    scene = ixxx.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})

    assert scene["url"] == SCENE_URL


def test_performer_by_url(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: PERFORMER_HTML)

    performer = ixxx.performer_by_url(PERFORMER_URL)

    assert performer["name"] == "Angela White"
    assert performer["url"] == PERFORMER_URL


def test_performer_by_name(monkeypatch):
    suggestions = json.dumps({
        "results": {
            "pornstar": [{"name": "Angela White", "suggestion": "white"}]
        }
    })

    def fake_fetch(url):
        if "/search-term/" in url:
            return suggestions
        if "/pornstar/angela-white" in url:
            return PERFORMER_HTML
        raise AssertionError(url)

    monkeypatch.setattr(ixxx, "_fetch", fake_fetch)

    performers = ixxx.performer_by_name("angela")

    assert performers[0]["name"] == "Angela White"
    assert performers[0]["url"] == PERFORMER_URL


def test_performer_by_fragment(monkeypatch):
    suggestions = json.dumps({
        "results": {
            "pornstar": [{"name": "Angela White", "suggestion": "white"}]
        }
    })

    def fake_fetch(url):
        if "/search-term/" in url:
            return suggestions
        return PERFORMER_HTML

    monkeypatch.setattr(ixxx, "_fetch", fake_fetch)

    performer = ixxx.stash_action(
        "performerByFragment", {"title": "Angela White"})

    assert performer["name"] == "Angela White"


def test_stash_action_dispatch(monkeypatch):
    monkeypatch.setattr(ixxx, "_fetch", lambda url: SCENE_HTML)

    scene = ixxx.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Hot MILF Angela White crazy office sex"


def test_age_gate_detection():
    assert ixxx._is_age_gate(
        AGE_GATE_HTML, f"{BASE}/age-verification")
    assert ixxx._is_age_gate(AGE_GATE_HTML)

    with pytest.raises(ixxx.ScraperError) as error:
        ixxx._raise_for_response(
            AGE_GATE_HTML, f"{BASE}/age-verification", 200)
    message = str(error.value)
    assert "AgeGO" in message
    assert "ageVerification" in message
    assert "IXXX_COOKIE" in message


def test_cloudflare_detection():
    assert ixxx._looks_like_cloudflare(CLOUDFLARE_HTML)
    with pytest.raises(ixxx.ScraperError, match="Cloudflare"):
        ixxx._raise_for_response(CLOUDFLARE_HTML, BASE, 200)


def test_socks_uses_curl_fallback(monkeypatch):
    calls = []
    monkeypatch.setattr(ixxx, "_curl_cffi_available", lambda: False)
    monkeypatch.setattr(ixxx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(
        ixxx, "_curl_text",
        lambda url, proxy: calls.append((url, proxy)) or "ok")

    assert ixxx.http_text(
        "https://example.com/x", proxy="socks5://127.0.0.1:1080") == "ok"
    assert calls == [
        ("https://example.com/x", "socks5h://127.0.0.1:1080")]


def test_performer_by_fragment_no_match_returns_empty(monkeypatch):
    monkeypatch.setattr(ixxx, "search_performers", lambda name: [])
    assert ixxx.stash_action(
        "performerByFragment", {"title": "Nobody Here"}) == {}
