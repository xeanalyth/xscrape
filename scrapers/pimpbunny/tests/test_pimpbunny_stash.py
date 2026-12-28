import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pimpbunny_scraper.py"
SPEC = importlib.util.spec_from_file_location("pimpbunny_scraper", SCRAPER)
pimpbunny = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pimpbunny)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
PERFORMER_SEARCH_HTML = (
    FIXTURES / "performer_search.html").read_text(encoding="utf-8")
ASTRO_SEARCH_HTML = (
    FIXTURES / "astro_search.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
CHALLENGE_HTML = (FIXTURES / "challenge.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://pimpbunny.com/videos/"
    "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth/"
)
PERFORMER_URL = "https://pimpbunny.com/onlyfans-creators/aria-taylor-leaked/"
THUMB = "https://pimpbunny.com/contents/videos_screenshots/629000/629731/preview.jpg"


@pytest.fixture(autouse=True)
def _no_image_fetch(monkeypatch):
    # Keep the parser tests offline; embed_image then returns the original URL.
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: False)


def test_parse_scene():
    scene = pimpbunny.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Aria Taylor Gags While Trying To Fit A BBC Dildo In Her Mouth")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-12-02"
    assert scene["image"] == THUMB
    assert scene["duration"] == 460
    assert scene["studio"] == {"name": "PimpBunny"}
    assert scene["performers"] == [{
        "name": "Aria Taylor",
        "url": "https://pimpbunny.com/onlyfans-creators/aria-taylor-leaked/",
    }]
    assert [tag["name"] for tag in scene["tags"]][:5] == [
        "Big Boobs",
        "Masturbation",
        "Black Lingerie",
        "Black Thong",
        "Thong Tease",
    ]
    # The live page leaves the per-scene description empty; the generic
    # category meta description must not be used.
    assert "details" not in scene


def test_parse_embed_scene():
    scene = pimpbunny.parse_scene(
        EMBED_HTML, "https://pimpbunny.com/embed/629731/")

    assert scene["title"].startswith("Aria Taylor Gags")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == THUMB
    assert scene["performers"] == [{"name": "Aria Taylor"}]
    assert "date" not in scene
    assert "duration" not in scene


def test_embed_image_drops_without_curl_cffi(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: False)
    assert pimpbunny.embed_image(THUMB) is None
    assert pimpbunny.embed_image("data:image/jpeg;base64,abc") == (
        "data:image/jpeg;base64,abc")


def test_fetch_scene_embeds_and_drops_image(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda url, **kwargs: SCENE_HTML)
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(
        pimpbunny, "_image_client",
        lambda url, headers=None, timeout=30: (
            b"\xff\xd8\xffjpeg", "image/jpeg"))
    scene = pimpbunny.fetch_scene(SCENE_URL)
    assert scene["image"].startswith("data:image/jpeg;base64,")

    monkeypatch.setattr(
        pimpbunny, "_image_client",
        lambda url, headers=None, timeout=30: (b"", ""))
    scene = pimpbunny.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_parse_scene_list():
    scenes = pimpbunny.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 3
    assert scenes[0]["title"] == (
        "Aria Taylor's Ass Gets Banged During A Casting")
    assert scenes[0]["url"] == (
        "https://pimpbunny.com/videos/"
        "aria-taylor-s-ass-gets-banged-during-a-casting/")
    assert scenes[0]["duration"] == 2910
    assert "image" not in scenes[0]
    assert scenes[0]["performers"][0]["name"] == "Aria Taylor"
    assert scenes[1]["duration"] == 326


@pytest.mark.parametrize("value,expected", [
    ("Aria Taylor Gags - PimpBunny.com.mp4",
     "Aria Taylor Gags"),
    ("Aria.Taylor.Gags [PimpBunny]", "Aria Taylor Gags"),
    ("Aria Taylor Gags | PimpBunny", "Aria Taylor Gags"),
])
def test_clean_title(value, expected):
    assert pimpbunny.clean_title(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("PT0H7M40S", 460),
    ("7:40", 460),
    ("1h 2m 3s", 3723),
    ("", None),
])
def test_parse_duration(value, expected):
    assert pimpbunny._parse_duration(value) == expected


def test_pick_best_scene():
    scenes = pimpbunny.parse_scene_list(SEARCH_HTML)

    assert pimpbunny.pick_best_scene(
        scenes, "Aria Taylor Begs For A Facial After Sex") is scenes[1]
    assert pimpbunny.pick_best_scene(
        scenes, "aria taylor begs for a facial after sex extended") is scenes[1]
    assert pimpbunny.pick_best_scene([], "anything") is None


def test_parse_performer():
    performer = pimpbunny.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Aria Taylor"
    assert performer["url"] == PERFORMER_URL
    assert performer["urls"] == [
        PERFORMER_URL,
        "https://snapchat.com/add/ariataylorxoxo",
        "https://instagram.com/ariataylorxx",
        "https://x.com/ariataylorx",
        "https://pornhub.com/pornstar/aria-taylor",
    ]
    assert performer["image"].startswith(
        "https://pimpbunny.com/contents/models/1239/")
    assert performer["details"].startswith(
        "Aria Taylor was born in 2001 in Minnesota")
    assert [tag["name"] for tag in performer["tags"]][:4] == [
        "Supermodel", "Athletic", "Brunette", "American"]


def test_parse_performer_list():
    entries = pimpbunny.parse_performer_list(PERFORMER_SEARCH_HTML)

    assert entries == [{
        "name": "Aria Taylor",
        "url": PERFORMER_URL,
    }]


def test_parse_performer_list_reads_scoped_astro_models_section():
    entries = pimpbunny.parse_performer_list(ASTRO_SEARCH_HTML)

    assert entries == [
        {"name": "Aria Taylor", "url": PERFORMER_URL},
        {
            "name": "Ava Addams",
            "url": "https://pimpbunny.com/onlyfans-creators/ava-addams-leaked/",
        },
    ]


def test_scene_url_helpers():
    assert pimpbunny.scene_slug_from(SCENE_URL) == (
        "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth")
    assert pimpbunny.scene_url_from(
        "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth") == (
            SCENE_URL)

    with pytest.raises(pimpbunny.ScraperError):
        pimpbunny.scene_slug_from("https://example.com/videos/nope/")


def test_performer_url_helpers():
    assert pimpbunny.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert pimpbunny.performer_url_from("aria-taylor-leaked") == PERFORMER_URL
    assert pimpbunny.performer_url_from("Aria Taylor") == (
        "https://pimpbunny.com/onlyfans-creators/aria-taylor/")


def test_trigger_words_function_and_cli(tmp_path):
    import json
    import subprocess
    import sys

    assert pimpbunny.trigger_words() == ["PimpBunny", "Pimp Bunny"]
    result = subprocess.run(
        [sys.executable, str(SCRAPER), "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == ["PimpBunny", "Pimp Bunny"]


def test_proxy_normalization():
    assert pimpbunny._normalize_proxy(
        "socks5://user:pass@host:1080") == (
            "socks5h://user:pass@host:1080")
    assert pimpbunny._normalize_proxy(
        "socks4://host:1080") == "socks4a://host:1080"
    assert pimpbunny._normalize_proxy("http://host:8080") == (
        "http://host:8080")


def test_challenge_detection():
    assert pimpbunny._looks_like_challenge(CHALLENGE_HTML)
    assert not pimpbunny._looks_like_challenge(SCENE_HTML)


def test_http_text_without_curl_cffi_uses_urllib(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: False)
    monkeypatch.setattr(
        pimpbunny, "_urllib_text", lambda url, proxy: "plain")
    monkeypatch.setattr(pimpbunny, "_proxy", lambda: None)

    assert pimpbunny.http_text(SCENE_URL) == "plain"


def test_http_text_falls_back_to_solver_on_challenge(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(pimpbunny, "_proxy", lambda: None)

    def challenged(url, proxy):
        raise pimpbunny.ScraperError(pimpbunny.CHALLENGE_ERROR, status=403)

    monkeypatch.setattr(pimpbunny, "_curl_cffi_text", challenged)
    calls = []

    def solved(url, proxy=None):
        calls.append((url, proxy))
        return SCENE_HTML

    monkeypatch.setattr(pimpbunny, "_flaresolverr_text", solved)

    assert pimpbunny.http_text(SCENE_URL) == SCENE_HTML
    assert calls == [(SCENE_URL, None)]


def test_http_text_falls_back_to_solver_on_edge_404(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(pimpbunny, "_proxy", lambda: None)

    def missing(url, proxy):
        raise pimpbunny.ScraperError("HTTP 404 for edge", status=404)

    monkeypatch.setattr(pimpbunny, "_curl_cffi_text", missing)
    monkeypatch.setattr(
        pimpbunny, "_flaresolverr_text",
        lambda url, proxy=None: PERFORMER_HTML)

    assert pimpbunny.http_text(PERFORMER_URL) == PERFORMER_HTML


def test_http_text_raises_original_error_when_solver_fails(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(pimpbunny, "_proxy", lambda: None)

    def challenged(url, proxy):
        raise pimpbunny.ScraperError(pimpbunny.CHALLENGE_ERROR, status=403)

    monkeypatch.setattr(pimpbunny, "_curl_cffi_text", challenged)
    monkeypatch.setattr(
        pimpbunny, "_flaresolverr_text", lambda url, proxy=None: None)

    with pytest.raises(pimpbunny.ScraperError, match="BunnyShield"):
        pimpbunny.http_text(SCENE_URL)


def test_flaresolverr_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls["endpoint"] = endpoint
        calls["payload"] = payload
        calls["timeout"] = timeout
        calls["kwargs"] = kwargs
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(pimpbunny, "request_with_session", fake_request)
    monkeypatch.setattr(
        pimpbunny, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(pimpbunny, "FLARESOLVERR_TIMEOUT", 25000)
    monkeypatch.setattr(pimpbunny, "_persist_solution", lambda *a, **k: 0)

    assert pimpbunny._flaresolverr_text(
        SCENE_URL, "socks5h://proxy:1080") == "<html/>"
    assert calls["payload"]["url"] == SCENE_URL
    assert calls["payload"]["maxTimeout"] == 25000
    assert calls["kwargs"]["session"] == pimpbunny.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "socks5h://proxy:1080"


def test_http_text_without_curl_cffi_or_curl_for_socks(monkeypatch):
    monkeypatch.setattr(pimpbunny, "_curl_cffi_available", lambda: False)
    monkeypatch.setattr(pimpbunny, "_proxy", lambda: "socks5h://host:1080")
    monkeypatch.setattr(pimpbunny.shutil, "which", lambda name: None)

    with pytest.raises(pimpbunny.ScraperError, match="curl_cffi or curl"):
        pimpbunny.http_text(SCENE_URL)


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda *args, **kwargs: SCENE_HTML)

    scene = pimpbunny.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"].startswith("Aria Taylor Gags")
    assert scene["date"] == "2026-12-02"
    assert scene["duration"] == 460


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = pimpbunny.stash_action(
        "sceneByName", {"name": "aria taylor begs for a facial"})

    assert len(scenes) == 3
    assert scenes[0]["url"].startswith("https://pimpbunny.com/videos/")


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "/search/" in url else SCENE_HTML

    monkeypatch.setattr(pimpbunny, "http_text", fake_http)

    scene = pimpbunny.stash_action("sceneByFragment", {
        "files": [{
            "path": (
                "/data/media/Aria Taylor Gags While Trying To Fit A BBC "
                "Dildo In Her Mouth - PimpBunny.com.mp4")
        }],
    })

    assert scene["title"].startswith("Aria Taylor Gags")
    assert scene["url"] == SCENE_URL
    assert scene["duration"] == 460


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda *args, **kwargs: "<html></html>")

    assert pimpbunny.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = pimpbunny.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Aria Taylor"
    assert performer["urls"][0] == PERFORMER_URL


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        pimpbunny, "http_text", lambda *args, **kwargs: PERFORMER_SEARCH_HTML)

    performers = pimpbunny.stash_action(
        "performerByName", {"name": "Aria Taylor"})

    assert performers == [{"name": "Aria Taylor", "url": PERFORMER_URL}]


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return (PERFORMER_SEARCH_HTML if "/search/" in url
                else PERFORMER_HTML)

    monkeypatch.setattr(pimpbunny, "http_text", fake_http)

    performer = pimpbunny.stash_action(
        "performerByFragment", {"name": "Aria Taylor"})

    assert performer["name"] == "Aria Taylor"
    assert performer["url"] == PERFORMER_URL
