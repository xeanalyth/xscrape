import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_cloudflare_sites", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
LOVE4PORN_SCENE = (
    "https://love4porn.com/videos/1056100/"
    "charming-teens-pink-drippy-pussy-gets/"
)
CRAZYPORN_SCENE = (
    "https://crazyporn.xxx/videos/59108/"
    "skinny-18-yo-year-older-meets-up-with-bro-from-the-internet/"
)
CRAZYPORN_MODEL = "https://crazyporn.xxx/models/lilly-ford/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_site_detection_and_solver_flags():
    assert kvs.site_from_url(LOVE4PORN_SCENE) == "love4porn"
    assert kvs.site_from_url(CRAZYPORN_SCENE) == "crazyporn"
    assert kvs.site_from_url(CRAZYPORN_MODEL) == "crazyporn"
    assert kvs.is_scene_url("love4porn", LOVE4PORN_SCENE)
    assert kvs.is_scene_url(
        "crazyporn", "https://crazyporn.xxx/embed/59108")
    assert kvs.is_model_url("crazyporn", CRAZYPORN_MODEL)
    assert kvs.SITES["love4porn"]["solver"] is True
    assert kvs.SITES["crazyporn"]["solver"] is True
    assert kvs.SITES["porntrex"].get("solver") is None


def test_parse_love4porn_scene():
    scene = kvs.parse_scene(fixture("love4porn_scene.html"), LOVE4PORN_SCENE)

    assert scene["title"] == (
        "Charming teens pink drippy pussy gets trimmed and penetrated")
    assert scene["date"] == "2025-05-26"
    assert scene["duration"] == 430
    assert scene["image"] == (
        "https://st.love4porn.com/contents/videos_screenshots/"
        "1056000/1056100/preview.jpg")
    assert scene["details"].startswith(
        "The charming teens pink drippy pussy was neatly trimmed")
    # The site's "models" are keyword spam; nothing real is left after the
    # category/tag duplicate filter.
    assert "performers" not in scene
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:4] == ["18 Year Old Asian", "Japanese", "asian babe", "Pussy"]


def test_parse_crazyporn_scene():
    scene = kvs.parse_scene(fixture("crazyporn_scene.html"), CRAZYPORN_SCENE)

    assert scene["title"] == (
        "Skinny 18 yo Year Older Meets Up With Bro From The Internet")
    assert scene["date"] == "2021-01-02"
    assert scene["duration"] == 786
    assert scene["image"] == (
        "https://st.crazyporn.xxx/contents/videos_screenshots/"
        "59000/59108/preview.jpg")
    # The page's meta description is site boilerplate.
    assert "details" not in scene
    assert scene["performers"] == [{
        "name": "Lilly Ford",
        "url": "https://crazyporn.xxx/models/lilly-ford/",
    }]
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:5] == [
        "18 Year Old", "Teens (18+)", "Hardcore", "Rough", "Skinny"]


def test_parse_love4porn_search_results():
    scenes = kvs.parse_scene_list(
        fixture("love4porn_search.html"), "love4porn", limit=2)

    assert scenes
    assert scenes[0]["title"] == (
        "Pink Vaginal Bliss - Close-up Pussy Worship with Female Orgasm")
    assert scenes[0]["url"].startswith("https://love4porn.com/videos/")
    assert scenes[0]["duration"] == 575


def test_parse_crazyporn_performer():
    performer = kvs.parse_performer(
        fixture("crazyporn_model.html"), CRAZYPORN_MODEL)

    assert performer["name"] == "Lilly Ford"
    assert performer["url"] == CRAZYPORN_MODEL


def test_crazyporn_model_index():
    entries = kvs._parse_model_index(
        fixture("crazyporn_models.html"), "crazyporn")

    assert entries[0] == {
        "name": "Gerald Saunders",
        "url": "https://crazyporn.xxx/models/gerald-saunders/",
    }


def test_solver_sites_fetch_through_the_solver(monkeypatch):
    calls = []

    def fake_solver(url, proxy=None):
        calls.append(url)
        return "<html><body>solved</body></html>"

    def fake_plain(url, proxy):
        raise AssertionError("direct request must not run for solver sites")

    monkeypatch.setattr(kvs, "solver_text", fake_solver)
    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    assert kvs.http_text(LOVE4PORN_SCENE) == "<html><body>solved</body></html>"
    assert calls == [LOVE4PORN_SCENE]


def test_non_solver_site_falls_back_to_the_solver(monkeypatch):
    calls = []

    def fake_plain(url, proxy):
        raise kvs.ScraperError("blocked", status=403)

    def fake_solver(url, proxy=None):
        calls.append(url)
        return "<html><body>solved</body></html>"

    monkeypatch.setattr(kvs, "solver_text", fake_solver)
    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    url = "https://www.porntrex.com/video/1/x"
    assert kvs.http_text(url) == "<html><body>solved</body></html>"
    assert calls == [url]


def test_proxy_challenge_retries_directly(monkeypatch):
    monkeypatch.setattr(kvs, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_plain(url, proxy):
        calls.append(proxy)
        if proxy:
            raise kvs.ScraperError("HTTP 403 for url", status=403)
        return "<html><body>direct ok</body></html>"

    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    url = "https://www.inxxx.com/v/example.xxx-video"
    assert kvs.http_text(url) == "<html><body>direct ok</body></html>"
    assert calls == ["http://proxy:3128", None]


def test_proxy_challenge_page_retries_directly(monkeypatch):
    monkeypatch.setattr(kvs, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_plain(url, proxy):
        calls.append(proxy)
        if proxy:
            return "<title>Just a moment...</title>"
        return "<title>Scene</title>"

    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    url = "https://www.inxxx.com/v/example.xxx-video"
    assert kvs.http_text(url) == "<title>Scene</title>"
    assert calls == ["http://proxy:3128", None]


def test_good_proxy_response_does_not_retry_directly(monkeypatch):
    monkeypatch.setattr(kvs, "_proxy", lambda: "http://proxy:3128")
    calls = []

    def fake_plain(url, proxy):
        calls.append(proxy)
        return "<title>Scene</title>"

    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    url = "https://www.porntrex.com/video/1/x"
    assert kvs.http_text(url) == "<title>Scene</title>"
    assert calls == ["http://proxy:3128"]


def test_blocked_error_when_the_solver_fails(monkeypatch):
    monkeypatch.setattr(kvs, "solver_text", lambda url, proxy=None: None)

    def fake_plain(url, proxy):
        raise kvs.ScraperError("blocked", status=403)

    monkeypatch.setattr(kvs, "_plain_text", fake_plain)

    with pytest.raises(kvs.BlockedError):
        kvs.http_text(LOVE4PORN_SCENE)


def test_challenge_detection():
    assert kvs._challenge_text(
        "<html><head><title>Just a moment...</title></head></html>")
    assert not kvs._challenge_text(
        "<html><head><title>Some scene</title></head></html>")


def test_yt_dlp_extractors():
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_cloudflare_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    love4porn = plugin.Love4PornIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    love4porn._fetch_page = (
        lambda url, video_id: fixture("love4porn_scene.html"))
    info = love4porn._real_extract(LOVE4PORN_SCENE)
    assert info["id"] == "1056100"
    assert info["duration"] == 430
    assert info["upload_date"] == "20250526"
    assert "cast" not in info
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "720p"]

    crazyporn = plugin.CrazyPornIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    crazyporn._fetch_page = (
        lambda url, video_id: fixture("crazyporn_scene.html"))
    plugin._solver_page = lambda url, proxy=None: fixture(
        "love4porn_embed.html")
    info = crazyporn._real_extract(CRAZYPORN_SCENE)
    assert info["id"] == "59108"
    assert info["duration"] == 786
    assert info["cast"] == ["Lilly Ford"]
    assert "309.mp4" in info["formats"][0]["url"]


def test_blocked_error_includes_solver_and_proxy_failure(monkeypatch):
    monkeypatch.setattr(kvs, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(
        kvs, "request_with_session",
        lambda *args, **kwargs: {
            "status": "error",
            "message": "net::ERR_TUNNEL_CONNECTION_FAILED",
        })

    def fake_plain(url, proxy):
        raise kvs.ScraperError("Request failed: proxy tunnel failed", status=503)

    monkeypatch.setattr(kvs, "_plain_text", fake_plain)
    with pytest.raises(kvs.BlockedError) as excinfo:
        kvs.http_text(LOVE4PORN_SCENE)
    message = str(excinfo.value)
    assert "net::ERR_TUNNEL_CONNECTION_FAILED" in message
    assert "proxy tunnel failed" in message
    assert "FlareSolverr is unavailable" not in message


def test_blocked_error_includes_solver_http_failure(monkeypatch):
    monkeypatch.setattr(kvs, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(
        kvs, "request_with_session",
        lambda *args, **kwargs: {
            "status": "error",
            "message": "Challenge not detected",
        })
    monkeypatch.setattr(
        kvs, "_plain_text",
        lambda url, proxy: "<title>Just a moment...</title>")
    with pytest.raises(kvs.BlockedError) as excinfo:
        kvs.http_text(LOVE4PORN_SCENE)
    message = str(excinfo.value)
    assert "solver status error: Challenge not detected" in message
    assert "Cloudflare challenge" in message
