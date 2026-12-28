import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_4kporn", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://4kporn.xxx/videos/654704/riley-reid-into-do-or-die-situation/"
)
MODEL_URL = "https://4kporn.xxx/models/cory-chase/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_site_registration_and_url_matching():
    assert kvs.SITES["4kporn"]["base"] == "https://4kporn.xxx"
    assert kvs.SITES["4kporn"].get("impersonate") is True
    assert kvs.SITES["4kporn"].get("solver") is None
    assert kvs.site_from_url(SCENE_URL) == "4kporn"
    assert kvs.site_from_url(
        SCENE_URL + "?utm_medium=organic&utm_source=yasmartcamera"
    ) == "4kporn"
    assert kvs.site_from_url(MODEL_URL) == "4kporn"
    assert kvs.is_scene_url("4kporn", SCENE_URL)
    assert kvs.is_scene_url("4kporn", "https://4kporn.xxx/embed/654704")
    assert kvs.is_model_url("4kporn", MODEL_URL)
    assert not kvs.is_model_url("4kporn", "https://4kporn.xxx/models/2/")
    assert not kvs.is_model_url("4kporn", "https://4kporn.xxx/models/10/")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("4kporn_scene.html"), SCENE_URL)

    assert scene["title"] == "Riley Reid Into Do Or Die Situation"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-04-01"
    assert scene["duration"] == 425
    assert scene["image"] == (
        "https://st.4kporn.xxx/contents/videos_screenshots/"
        "654000/654704/preview.jpg"
    )
    # The generic site tagline in meta description is not scene details.
    assert "details" not in scene
    assert scene["performers"] == [{
        "name": "Riley Reid",
        "url": "https://4kporn.xxx/models/riley-reid/",
    }]
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:4] == [
        "Blowjob & Cum", "DoggyStyle", "Amateur", "Fingering"]
    assert "Cumshot" in tags
    assert "riley reid" in tags
    assert "studio" not in scene


def test_parse_scene_without_cast_uses_flashvars_fallback():
    markup = fixture("4kporn_scene.html")
    markup = markup.replace(
        '<a name="info-buttons" href="https://4kporn.xxx/models/riley-reid/">'
        "Riley Reid</a>", "")
    markup = markup.replace("video_models: 'Riley Reid',", "video_models: '',")

    scene = kvs.parse_scene(markup, SCENE_URL)

    assert "performers" not in scene
    assert scene["duration"] == 425


def test_parse_scene_without_model_links_reads_flashvars_cast():
    markup = fixture("4kporn_scene.html")
    markup = markup.replace(
        '<a name="info-buttons" href="https://4kporn.xxx/models/riley-reid/">'
        "Riley Reid</a>", "")

    scene = kvs.parse_scene(markup, SCENE_URL)

    assert scene["performers"] == [{"name": "Riley Reid"}]


def test_parse_performer():
    performer = kvs.parse_performer(
        fixture("4kporn_model.html"), MODEL_URL)

    assert performer["name"] == "Cory Chase"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://st.4kporn.xxx/contents/models/305/s2_Screenshot_185.png")
    assert performer["country"] == "US"
    assert performer["height"] == "165"
    assert performer["weight"] == "50"
    assert performer["hair_color"] == "Blond"
    assert performer["eye_color"] == "Brown"
    assert "details" not in performer
    assert "measurements" not in performer


def test_model_index_skips_pagination_links():
    entries = kvs._parse_model_index(
        fixture("4kporn_models.html"), "4kporn")

    assert entries == [
        {
            "name": "Cory Chase",
            "url": "https://4kporn.xxx/models/cory-chase/",
        },
        {
            "name": "Abella Danger",
            "url": "https://4kporn.xxx/models/abella-danger/",
        },
    ]


def test_search_list_and_search_url(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return fixture("4kporn_search.html")

    monkeypatch.setattr(kvs, "http_text", fake_http)

    results = kvs.search_scenes("4kporn", "College", limit=2)

    assert requested == ["https://4kporn.xxx/search/College/"]
    assert [scene["title"] for scene in results] == [
        "Two pretty party girls share one big cock",
        "College Women Mocks You",
    ]
    assert results[0]["url"] == (
        "https://4kporn.xxx/videos/1019716/"
        "two-pretty-party-girls-share-one-big-cock/"
    )
    assert results[0]["duration"] == 443
    assert results[1]["duration"] == 560


def test_performer_helpers():
    assert kvs.performer_url_from(
        "4kporn", "Cory Chase") == "https://4kporn.xxx/models/cory-chase/"
    assert kvs.performer_url_from("4kporn", MODEL_URL) == MODEL_URL


def test_clean_title_strips_site_branding():
    assert kvs._clean_title(
        "Riley Reid Scene - 4kPorn.XXX.mp4") == "Riley Reid Scene"
    assert kvs._strip_site_suffix(
        "College Scene 4kPorn.XXX", "4kporn") == "College Scene"


def test_impersonated_site_tries_curl_cffi_before_plain(monkeypatch):
    calls = []

    monkeypatch.setattr(kvs, "_proxy", lambda: None)
    monkeypatch.setattr(
        kvs, "_curl_cffi_text",
        lambda url, proxy: calls.append(("cffi", proxy)) or "<title>ok</title>")

    def fail_plain(url, proxy):
        raise AssertionError("plain request must not run after impersonation")

    monkeypatch.setattr(kvs, "_plain_text", fail_plain)

    assert kvs.http_text(SCENE_URL) == "<title>ok</title>"
    assert calls == [("cffi", None)]


def test_request_headers_include_stored_clearance(monkeypatch):
    monkeypatch.setattr(
        kvs, "_clearance_headers",
        lambda url, proxy: {
            "Cookie": "cf_clearance=token",
            "User-Agent": "Solver UA",
        })

    headers = kvs._request_headers(SCENE_URL, "http://proxy:3128")

    assert headers["Cookie"] == "cf_clearance=token"
    assert headers["User-Agent"] == "Solver UA"


def test_solver_timeout_override_applies_to_site(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, timeout=timeout, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(kvs, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(kvs, "request_with_session", fake_request)

    assert kvs.solver_text(SCENE_URL, "http://proxy:3128") == "<html/>"
    assert calls["payload"]["maxTimeout"] == 60000
    assert calls["timeout"] == 70


def test_solver_clearance_is_replayed_on_matching_proxy(
        tmp_path, monkeypatch):
    monkeypatch.setenv("XSCRAPE_COOKIE_DIR", str(tmp_path))
    monkeypatch.setattr(kvs, "FLARESOLVERR_URL", "http://solver/v1")

    def fake_request(endpoint, payload, timeout, **kwargs):
        return {
            "status": "ok",
            "solution": {
                "response": "<html/>",
                "userAgent": "Solver UA",
                "cookies": [{
                    "name": "cf_clearance",
                    "value": "token",
                    "domain": ".4kporn.xxx",
                    "path": "/",
                    "secure": True,
                    "expires": 9999999999,
                }],
            },
        }

    monkeypatch.setattr(kvs, "request_with_session", fake_request)
    proxy = "http://user:pass@proxy.example:3128"

    assert kvs.solver_text(SCENE_URL, proxy) == "<html/>"
    headers = kvs._request_headers(SCENE_URL, proxy)
    assert "cf_clearance=token" in headers["Cookie"]
    assert headers["User-Agent"] == "Solver UA"
    assert "Cookie" not in kvs._request_headers(
        SCENE_URL, "http://other:3128")


def test_ytdlp_reads_stored_solver_clearance(tmp_path, monkeypatch):
    yt_dlp = pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
    spec = importlib.util.spec_from_file_location(
        "kvs_4kporn_ytdlp_clearance", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    store = tmp_path / "cookies"
    store.mkdir()
    proxy = "http://user:pass@proxy.example:3128"
    (store / "cookies.json").write_text(
        '{"cookies": [{"name": "cf_clearance", "value": "abc", '
        '"domain": "4kporn.xxx", "path": "/", "secure": true, '
        '"expires": 9999999999, "binding": {'
        '"egress": "http://user@proxy.example:3128", '
        '"user_agent": "Solver UA"}}]}',
        encoding="utf-8",
    )
    monkeypatch.setenv("XSCRAPE_COOKIE_DIR", str(store))

    headers = plugin._bound_clearance_headers(SCENE_URL, proxy)

    assert headers == {
        "Cookie": "cf_clearance=abc",
        "User-Agent": "Solver UA",
    }
    assert plugin._solver_page is not None
    assert plugin.FourKPornIE(
        YoutubeDL({"quiet": True, "no_warnings": True})
    )._SOLVER_TIMEOUT_MS >= 60000


def test_ytdlp_valid_urls_and_extract(monkeypatch):
    yt_dlp = pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
    spec = importlib.util.spec_from_file_location(
        "kvs_4kporn_ytdlp", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    assert plugin.FourKPornIE.suitable(SCENE_URL)
    assert plugin.FourKPornIE.suitable("https://4kporn.xxx/embed/654704")
    assert not getattr(plugin.FourKPornIE, "_SOLVER", False)

    ie = plugin.FourKPornIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._fetch_page = lambda url, video_id: fixture("4kporn_scene.html")
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "654704"
    assert info["title"] == "Riley Reid Into Do Or Die Situation"
    assert info["duration"] == 425
    assert info["upload_date"] == "20220401"
    assert info["age_limit"] == 18
    assert info["cast"] == ["Riley Reid"]
    assert info["thumbnail"] == (
        "https://st.4kporn.xxx/contents/videos_screenshots/"
        "654000/654704/preview.jpg"
    )
    assert "description" not in info
    assert info["categories"][:3] == [
        "Blowjob & Cum", "DoggyStyle", "Amateur"]
    assert "cumshot" in info["tags"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["LQ", "HQ"]
    assert info["formats"][0]["height"] == 360
    assert info["formats"][1]["height"] == 720
    assert all(fmt["ext"] == "mp4" for fmt in info["formats"])
    assert all(
        fmt["http_headers"] == {"Referer": SCENE_URL}
        for fmt in info["formats"]
    )
