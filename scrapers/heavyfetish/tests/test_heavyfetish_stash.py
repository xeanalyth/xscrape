import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "heavyfetish_scraper.py"
SPEC = importlib.util.spec_from_file_location("heavyfetish_scraper", SCRAPER)
heavyfetish = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(heavyfetish)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_MODEL_HTML = (FIXTURES / "scene_model.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
CHALLENGE_HTML = (FIXTURES / "challenge.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://heavyfetish.com/videos/91280/"
    "sex-and-submission-katrina-colt/"
)
MODEL_SCENE_URL = (
    "https://heavyfetish.com/videos/26493/"
    "fetish-nation-ashley-bound-part-3/"
)
PERFORMER_URL = "https://heavyfetish.com/fetish-models/ashley-graham/"
THUMB = (
    "https://heavyfetish.com/contents/videos_screenshots/"
    "91000/91280/preview.jpg"
)
MODEL_IMAGE = (
    "https://heavyfetish.com/contents/models/3082/s1_Ashley Graham.jpg"
)


@pytest.fixture(autouse=True)
def _no_image_fetch(monkeypatch):
    # Keep the parser tests offline; embed_image then returns the original URL.
    monkeypatch.setattr(heavyfetish, "_curl_cffi_available", lambda: False)


def test_parse_scene():
    scene = heavyfetish.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Sex and Submission - Katrina Colt"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2025-03-07"
    assert scene["duration"] == 3675
    assert scene["image"] == THUMB
    assert scene["studio"] == {"name": "HeavyFetish"}
    assert "performers" not in scene
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names[:6] == [
        "Bondage", "Humiliation", "Masochism", "Pain", "Sadism",
        "Slave",
    ]
    assert "BDSM" in tag_names
    assert tag_names.count("Sex and Submission") == 1
    # The live page's meta description is generic category copy, not scene
    # details, so details must be omitted.
    assert "details" not in scene


def test_parse_scene_with_model():
    scene = heavyfetish.parse_scene(SCENE_MODEL_HTML, MODEL_SCENE_URL)

    assert scene["title"] == "Fetish Nation Ashley Bound Part 3"
    assert scene["date"] == "2021-12-01"
    assert scene["duration"] == 537
    assert scene["performers"] == [{
        "name": "Ashley Graham",
        "url": PERFORMER_URL,
    }]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Bondage", "Sadism", "Pain", "Fetish Nation"]


def test_parse_embed_scene():
    scene = heavyfetish.parse_scene(
        EMBED_HTML, "https://heavyfetish.com/embed/91280/")

    assert scene["title"] == "Sex and Submission - Katrina Colt"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == THUMB
    assert "date" not in scene
    assert "duration" not in scene
    assert [tag["name"] for tag in scene["tags"]][:2] == [
        "Bondage", "Humiliation"]


def test_embed_image_drops_without_curl_cffi():
    assert heavyfetish.embed_image(THUMB) is None
    assert heavyfetish.embed_image("data:image/jpeg;base64,abc") == (
        "data:image/jpeg;base64,abc")


def test_fetch_scene_embeds_and_drops_image(monkeypatch):
    monkeypatch.setattr(
        heavyfetish, "http_text", lambda url, **kwargs: SCENE_HTML)
    monkeypatch.setattr(
        heavyfetish, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(
        heavyfetish, "_image_client",
        lambda url, headers=None, timeout=30: (
            b"\xff\xd8\xffjpeg", "image/jpeg"))
    scene = heavyfetish.fetch_scene(SCENE_URL)
    assert scene["image"].startswith("data:image/jpeg;base64,")

    monkeypatch.setattr(
        heavyfetish, "_image_client",
        lambda url, headers=None, timeout=30: (b"", ""))
    scene = heavyfetish.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_parse_scene_list():
    scenes = heavyfetish.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "Sex and Submission - Katrina Colt"
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 3675
    assert scenes[0]["image"] == (
        "https://heavyfetish.com/contents/videos_screenshots/"
        "91000/91280/800x450/3.jpg")
    assert scenes[1]["title"] == "Sensually Training Charlotte"
    assert scenes[1]["url"] == (
        "https://heavyfetish.com/videos/sensually-training-charlotte/")
    assert scenes[1]["duration"] == 3914


def test_clean_title():
    assert heavyfetish.clean_title(
        "Sex and Submission - Katrina Colt.mp4") == (
            "Sex and Submission - Katrina Colt")
    assert heavyfetish.clean_title(
        "Title | HeavyFetish") == "Title"
    assert heavyfetish.clean_title(
        "Title - HeavyFetish.com") == "Title"


@pytest.mark.parametrize("value,expected", [
    ("3675", 3675),
    ("1:01:15", 3675),
    ("8:57", 537),
    ("PT1H2M3S", 3723),
    ("1h 2m 3s", 3723),
    ("", None),
    ("n/a", None),
])
def test_parse_duration(value, expected):
    assert heavyfetish._parse_duration(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("2025-03-07T23:57:34Z", "2025-03-07"),
    ("2021-12-01", "2021-12-01"),
    ("", None),
])
def test_parse_date(value, expected):
    assert heavyfetish._parse_date(value) == expected


def test_pick_best_scene():
    scenes = heavyfetish.parse_scene_list(SEARCH_HTML)
    assert heavyfetish.pick_best_scene(
        scenes, "Sex and Submission - Katrina Colt") is scenes[0]
    assert heavyfetish.pick_best_scene(
        scenes, "Sensually Training Charlotte.mp4") is scenes[1]
    assert heavyfetish.pick_best_scene(
        scenes, "Katrina Colt") is scenes[0]
    assert heavyfetish.pick_best_scene(
        scenes, "Completely Unrelated Title") is None
    assert heavyfetish.pick_best_scene([], "anything") is None


def test_scene_url_helpers():
    assert heavyfetish.is_scene_url(SCENE_URL)
    assert heavyfetish.is_scene_url(SCENE_URL.rstrip("/"))
    assert heavyfetish.is_scene_url(
        "https://heavyfetish.com/videos/sensually-training-charlotte/")
    assert heavyfetish.is_scene_url("https://heavyfetish.com/embed/91280/")
    assert not heavyfetish.is_scene_url(PERFORMER_URL)
    assert not heavyfetish.is_scene_url("https://example.com/videos/1/a/")
    assert heavyfetish.scene_url_from(SCENE_URL + "?foo=bar") == SCENE_URL
    assert heavyfetish.scene_url_from(
        "sensually-training-charlotte") == (
            "https://heavyfetish.com/videos/sensually-training-charlotte/")


def test_performer_url_helpers():
    assert heavyfetish.is_performer_url(PERFORMER_URL)
    assert heavyfetish.is_performer_url(PERFORMER_URL.rstrip("/"))
    assert not heavyfetish.is_performer_url(SCENE_URL)
    assert heavyfetish.performer_url_from(PERFORMER_URL + "?x=1") == (
        PERFORMER_URL)
    assert heavyfetish.performer_url_from("ashley-graham") == PERFORMER_URL
    assert heavyfetish.performer_url_from("Ashley Graham") == PERFORMER_URL

    with pytest.raises(heavyfetish.ScraperError):
        heavyfetish.performer_url_from("https://example.com/fetish-models/x/")


def test_scene_for_title_prefers_direct_slug(monkeypatch):
    calls = []

    def fake_fetch(url):
        calls.append(url)
        assert url == (
            "https://heavyfetish.com/videos/"
            "sex-and-submission-katrina-colt/")
        return heavyfetish.parse_scene(SCENE_HTML, SCENE_URL)

    monkeypatch.setattr(heavyfetish, "fetch_scene", fake_fetch)
    fragment = heavyfetish.scene_for_title(
        "Sex and Submission - Katrina Colt")
    assert fragment["title"] == "Sex and Submission - Katrina Colt"
    assert calls == [
        "https://heavyfetish.com/videos/sex-and-submission-katrina-colt/"]


def test_scene_for_title_falls_back_to_search(monkeypatch):
    scenes = heavyfetish.parse_scene_list(SEARCH_HTML)

    def fake_fetch(url):
        if url.endswith("sex-and-submission-katrina-colt/") and (
                url.count("/videos/") == 1):
            raise heavyfetish.ScraperError("HTTP 404", status=404)
        assert url == SCENE_URL
        return heavyfetish.parse_scene(SCENE_HTML, SCENE_URL)

    monkeypatch.setattr(heavyfetish, "fetch_scene", fake_fetch)
    monkeypatch.setattr(
        heavyfetish, "search_scenes", lambda title, limit=20: scenes)
    fragment = heavyfetish.scene_for_title(
        "Sex and Submission - Katrina Colt")
    assert fragment["url"] == SCENE_URL


def test_parse_performer():
    performer = heavyfetish.parse_performer(MODEL_HTML, PERFORMER_URL)

    assert performer["name"] == "Ashley Graham"
    assert performer["url"] == PERFORMER_URL
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["image"] == MODEL_IMAGE
    assert "details" not in performer


def test_parse_performer_details_and_official_site():
    html = MODEL_HTML.replace(
        '<div class="desc" title="">No description</div>',
        '<div class="desc" title="">Ashley is a fetish performer.</div>')
    html = html.replace(
        "<span>N/A</span>",
        '<a href="https://example.test/ashley">https://example.test/ashley</a>')
    performer = heavyfetish.parse_performer(html, PERFORMER_URL)

    assert performer["details"] == "Ashley is a fetish performer."
    assert performer["urls"] == [PERFORMER_URL, "https://example.test/ashley"]


def test_performer_for_name_uses_direct_page(monkeypatch):
    monkeypatch.setattr(
        heavyfetish, "http_text",
        lambda url, proxy=None: MODEL_HTML)
    performer = heavyfetish.performer_for_name("Ashley Graham")
    assert performer["name"] == "Ashley Graham"


def test_performer_for_name_falls_back_to_scene_cast(monkeypatch):
    model_calls = []

    def fake_http(url, proxy=None):
        if url == PERFORMER_URL:
            model_calls.append(url)
            if len(model_calls) == 1:
                raise heavyfetish.ScraperError("HTTP 404", status=404)
            return MODEL_HTML
        if url.startswith("https://heavyfetish.com/search/"):
            return SEARCH_HTML
        if url == SCENE_URL:
            return SCENE_MODEL_HTML
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(heavyfetish, "http_text", fake_http)
    performer = heavyfetish.performer_for_name("Ashley Graham")
    assert performer["name"] == "Ashley Graham"
    assert len(model_calls) == 2


def test_proxy_normalization():
    assert heavyfetish._normalize_proxy(
        "socks5://user:pass@host:1080") == (
            "socks5h://user:pass@host:1080")
    assert heavyfetish._normalize_proxy(
        "socks4://host:1080") == "socks4a://host:1080"
    assert heavyfetish._normalize_proxy("http://host:8080") == (
        "http://host:8080")


def test_challenge_detection():
    assert heavyfetish._looks_like_challenge(CHALLENGE_HTML)
    assert not heavyfetish._looks_like_challenge(SCENE_HTML)
    # Real pages include the bunnyprint script but are not challenges.
    assert not heavyfetish._looks_like_challenge(
        '<html><head><script src="/.bunny-shield/bd/bunnyprint.js">'
        "</script></head><body>ok</body></html>")


def test_http_text_retries_direct_when_proxy_is_challenged(monkeypatch):
    calls = []

    def fake_curl_cffi(url, proxy):
        calls.append(proxy)
        if proxy:
            raise heavyfetish.ScraperError(
                heavyfetish.CHALLENGE_ERROR, status=403)
        return "direct page"

    monkeypatch.setattr(heavyfetish, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(heavyfetish, "_curl_cffi_text", fake_curl_cffi)
    monkeypatch.setattr(heavyfetish, "_proxy", lambda: "http://proxy:8080")

    assert heavyfetish.http_text(SCENE_URL) == "direct page"
    assert calls == ["http://proxy:8080", None]


def test_http_text_does_not_retry_direct_on_404(monkeypatch):
    calls = []

    def fake_curl_cffi(url, proxy):
        calls.append(proxy)
        raise heavyfetish.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(heavyfetish, "_curl_cffi_available", lambda: True)
    monkeypatch.setattr(heavyfetish, "_curl_cffi_text", fake_curl_cffi)
    monkeypatch.setattr(heavyfetish, "_proxy", lambda: "http://proxy:8080")

    with pytest.raises(heavyfetish.ScraperError, match="HTTP 404"):
        heavyfetish.http_text(SCENE_URL)
    assert calls == ["http://proxy:8080"]


def test_http_text_without_curl_cffi_uses_urllib(monkeypatch):
    monkeypatch.setattr(
        heavyfetish, "_urllib_text", lambda url, proxy: "plain")
    monkeypatch.setattr(heavyfetish, "_proxy", lambda: None)

    assert heavyfetish.http_text(SCENE_URL) == "plain"


def test_stash_actions(monkeypatch):
    def fake_http(url, proxy=None):
        if url == SCENE_URL:
            return SCENE_HTML
        if url == MODEL_SCENE_URL:
            return SCENE_MODEL_HTML
        if url == PERFORMER_URL:
            return MODEL_HTML
        if url.startswith("https://heavyfetish.com/search/"):
            return SEARCH_HTML
        if url.startswith("https://heavyfetish.com/videos/"):
            raise heavyfetish.ScraperError("HTTP 404", status=404)
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(heavyfetish, "http_text", fake_http)

    scene = heavyfetish.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "Sex and Submission - Katrina Colt"
    assert scene["duration"] == 3675

    results = heavyfetish.stash_action(
        "sceneByName", {"name": "Sex and Submission - Katrina Colt"})
    assert [item["url"] for item in results] == [
        SCENE_URL,
        "https://heavyfetish.com/videos/sensually-training-charlotte/",
    ]

    fragment = heavyfetish.stash_action(
        "sceneByFragment",
        {"title": "Sex and Submission - Katrina Colt"})
    assert fragment["url"] == SCENE_URL

    query_fragment = heavyfetish.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})
    assert query_fragment["title"] == "Sex and Submission - Katrina Colt"

    performer = heavyfetish.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Ashley Graham"

    performer_results = heavyfetish.stash_action(
        "performerByName", {"name": "Ashley Graham"})
    assert performer_results[0]["name"] == "Ashley Graham"

    performer_fragment = heavyfetish.stash_action(
        "performerByFragment", {"name": "Ashley Graham"})
    assert performer_fragment["name"] == "Ashley Graham"


def test_fragment_misses_return_empty(monkeypatch):
    monkeypatch.setattr(
        heavyfetish, "fetch_scene",
        lambda url: (_ for _ in ()).throw(
            heavyfetish.ScraperError("HTTP 404", status=404)))
    monkeypatch.setattr(heavyfetish, "search_scenes", lambda *a, **k: [])
    monkeypatch.setattr(
        heavyfetish, "fetch_performer",
        lambda url: (_ for _ in ()).throw(
            heavyfetish.ScraperError("HTTP 404", status=404)))
    monkeypatch.setattr(heavyfetish, "performer_for_name", lambda name: None)

    assert heavyfetish.stash_action(
        "sceneByFragment", {"title": "unknown"}) == {}
    assert heavyfetish.stash_action(
        "performerByFragment", {"name": "unknown"}) == {}


def test_stash_result_converts_url_and_normalises_tags():
    result = heavyfetish._stash_result({
        "url": SCENE_URL,
        "tags": [
            {"name": "bdsm-bondage"},
            {"name": "sex-and-submission"},
            {"name": "BDSM Bondage"},
        ],
        "studio": {"name": "HeavyFetish", "url": "https://heavyfetish.com/"},
        "performers": [{"name": "Ashley Graham", "url": PERFORMER_URL}],
    })
    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert [tag["name"] for tag in result["tags"]] == [
        "BDSM Bondage", "Sex And Submission"]
    assert result["studio"]["urls"] == ["https://heavyfetish.com/"]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]


def test_cli_scene(monkeypatch, capsys):
    monkeypatch.setattr(
        heavyfetish, "fetch_scene", lambda url: {"title": "Scene"})
    assert heavyfetish.main(["scene", SCENE_URL]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Scene"
