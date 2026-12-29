import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "peekvids_scraper.py"
SPEC = importlib.util.spec_from_file_location("peekvids_scraper", SCRAPER)
pv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pv)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.peekvids.com/v/"
    "xxxteenworld-free-teen-porn-video/JWj945Lg8uA"
)
RICH_SCENE_URL = (
    "https://www.peekvids.com/v/"
    "angela-white-brazzers-gangbang-www-porn/KKb1y7nAZ79"
)
PERFORMER_URL = "https://www.peekvids.com/pornstar/Angela-White"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene_minimal():
    scene = pv.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "xxxteenworld - free teen porn video 28"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://cdn-img1.peekvids.com/thumbs/489/4897944/248.jpg"
    assert scene["date"] == "2023-11-05"
    assert scene["duration"] == 497
    assert "performers" not in scene
    assert {"name": "Teen"} in scene["tags"]


def test_parse_scene_performers_and_studio():
    scene = pv.parse_scene(fixture("scene_performers.html"), RICH_SCENE_URL)

    assert scene["title"] == "angela white brazzers gangbang www.porn"
    assert scene["duration"] == 3086
    assert scene["performers"] == [
        {"name": "Angela White", "urls": [PERFORMER_URL]}]
    assert scene["studio"]["name"] == "Brazzers"
    assert scene["studio"]["url"] == "https://www.peekvids.com/Brazzers/free"
    names = [tag["name"] for tag in scene["tags"]]
    assert "Gangbang" in names
    assert "MILF" in names
    assert names.count("Brazzers") == 1


def test_scene_urls():
    assert pv.is_scene_url(SCENE_URL)
    assert pv.is_scene_url("https://peekvids.com/v/slug/abc123")
    assert pv.is_scene_url("https://www.peekvids.com/embed?v=JWj945Lg8uA")
    assert pv.is_scene_url("https://www.peekvids.com/pc/slug/JWj945Lg8uA")
    assert not pv.is_scene_url("https://www.peekvids.com/videos?qry=teen")
    assert not pv.is_scene_url("https://example.com/v/slug/abc123")


def test_performer_urls():
    assert pv.is_performer_url(PERFORMER_URL)
    assert not pv.is_performer_url(SCENE_URL)


def test_parse_scene_list():
    scenes = pv.parse_scene_list(fixture("search.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == "angela white brazzers gangbang www.porn"
    assert scenes[0]["url"] == RICH_SCENE_URL
    assert scenes[0]["image"].endswith("518_m.jpg")
    assert scenes[0]["duration"] == 3086


def test_build_search_url_cleans_title():
    url = pv.build_search_url("Scene Title - peekvids.com.mp4")

    assert url == "https://www.peekvids.com/videos?qry=Scene+Title"


def test_search_scenes_uses_listing(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)

    scenes = pv.search_scenes("Brazzers", limit=2)

    assert requested == ["https://www.peekvids.com/videos?qry=Brazzers"]
    assert len(scenes) == 2


def test_parse_performer():
    performer = pv.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Angela White"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"].startswith("https://cdn-img1.peekvids.com/star/")


def test_search_performers_reads_suggests_stars(monkeypatch):
    monkeypatch.setattr(
        pv, "http_json",
        lambda url, proxy=None: __import__("json").loads(fixture("suggests.json")))

    results = pv.search_performers("angela")

    assert results[0] == {
        "name": "Angela White",
        "urls": [PERFORMER_URL],
    }


def test_performer_from_fragment_searches_by_name(monkeypatch):
    def fake_http_json(url, proxy=None):
        return __import__("json").loads(fixture("suggests.json"))

    monkeypatch.setattr(pv, "http_json", fake_http_json)
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None: fixture("performer.html"))

    performer = pv.stash_action(
        "performerByFragment", {"name": "Angela White"})

    assert performer["name"] == "Angela White"


def test_scene_from_fragment_searches_by_title(monkeypatch):
    def fake_http_text(url, proxy=None):
        if "qry=" in url:
            return fixture("search.html")
        return fixture("scene_performers.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)

    scene = pv.stash_action(
        "sceneByFragment",
        {"title": "angela white brazzers gangbang www.porn"})

    assert scene["title"] == "angela white brazzers gangbang www.porn"


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None: fixture("search.html"))

    scenes = pv.stash_action("sceneByName", {"name": "Brazzers"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"] == "angela white brazzers gangbang www.porn"


def test_scene_by_query_fragment_with_url(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = pv.stash_action("sceneByQueryFragment", {"url": SCENE_URL})

    assert scene["title"] == "xxxteenworld - free teen porn video 28"


def test_rate_limit_page_raises_after_retries(monkeypatch):
    monkeypatch.setattr(pv, "_proxy", lambda: None)
    monkeypatch.setattr(pv.time, "sleep", lambda seconds: None)
    calls = []

    def fake_urllib(url, proxy):
        calls.append(proxy)
        return "<title>Rate Limit Exceeded</title>"

    monkeypatch.setattr(pv, "_urllib_text", fake_urllib)

    with pytest.raises(pv.ScraperError) as excinfo:
        pv.http_text(SCENE_URL)

    assert excinfo.value.status == 429
    assert len(calls) == len(pv.RETRY_DELAYS) + 1


def test_proxy_rate_limit_falls_back_direct(monkeypatch):
    monkeypatch.setattr(pv, "_proxy", lambda: "http://proxy:3128")
    monkeypatch.setattr(pv, "_curl_text", lambda url, proxy: (
        "<title>Rate Limit Exceeded</title>"))
    direct = []

    def fake_urllib(url, proxy):
        direct.append(proxy)
        return fixture("search.html")

    monkeypatch.setattr(pv, "_urllib_text", fake_urllib)

    body = pv.http_text("https://www.peekvids.com/videos?qry=test")

    assert direct == [None]
    assert "card video-item-" in body


def test_rate_limit_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(pv, "_proxy", lambda: None)
    sleeps = []
    monkeypatch.setattr(pv.time, "sleep", sleeps.append)
    calls = []

    def fake_urllib(url, proxy):
        calls.append(url)
        if len(calls) == 1:
            return "<title>Rate Limit Exceeded</title>"
        return fixture("scene.html")

    monkeypatch.setattr(pv, "_urllib_text", fake_urllib)

    body = pv.http_text(SCENE_URL)

    assert body == fixture("scene.html")
    assert sleeps == [pv.RETRY_DELAYS[0]]


def test_http_text_sends_configured_cookie(monkeypatch, tmp_path):
    monkeypatch.setenv("XSCRAPE_COOKIE_DIR", str(tmp_path))
    monkeypatch.setattr(pv, "_proxy", lambda: None)
    monkeypatch.setenv("PEEKVIDS_COOKIE", "session=abc123")
    seen = {}

    def fake_urlopen(request, timeout=None):
        seen["cookie"] = request.get_header("Cookie")
        raise pv.urllib.error.URLError("stop")

    monkeypatch.setattr(pv.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(pv.ScraperError):
        pv.http_text(SCENE_URL)

    assert seen["cookie"] == "session=abc123"


def test_rate_limited_search_returns_empty(monkeypatch):
    def fake_http_text(url, proxy=None):
        raise pv.ScraperError("rate limited", status=429)

    monkeypatch.setattr(pv, "http_text", fake_http_text)

    assert pv.search_scenes("Brazzers") == []


def test_duration_parsing():
    assert pv._parse_duration("T8M17S") == 497
    assert pv._parse_duration("PT1H2M3S") == 3723
    assert pv._parse_duration("497") == 497
    assert pv._parse_duration(None) is None


def test_stash_result_renames_urls():
    fragment = pv._stash_result({
        "url": SCENE_URL,
        "studio": {"name": "Brazzers", "url": "https://x/Brazzers/free"},
        "tags": [{"name": "teen"}],
    })

    assert fragment["urls"] == [SCENE_URL]
    assert fragment["studio"]["urls"] == ["https://x/Brazzers/free"]
    assert fragment["tags"] == [{"name": "Teen"}]


def test_stash_result_maps_description_and_keeps_scene_duration_integer():
    fragment = pv._stash_result({
        "description": "Scene details",
        "duration": 497,
    })
    assert fragment == {"details": "Scene details", "duration": 497}


def test_proxy_env_priority(monkeypatch):
    for name in pv.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")
    monkeypatch.setenv("PEEKVIDS_PROXY", "socks5h://site:1080")

    assert pv._proxy() == "socks5h://site:1080"
