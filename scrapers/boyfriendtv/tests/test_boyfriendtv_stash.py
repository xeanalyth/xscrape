import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "boyfriendtv_scraper.py"
SPEC = importlib.util.spec_from_file_location("boyfriendtv_scraper", SCRAPER)
bf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bftv.tv/videos/1001247/"
    "stripped-and-fucked-raw-by-a-muscle-cop/"
)
PERFORMER_URL = "https://www.bftv.tv/pornstars/sean-duran-2045/"
MIRROR_DOMAINS = (
    "boyfriend.tv",
    "boyfriendtv.in",
    "boyfriendtv.com",
    "boyfriendtv3.com",
    "bftv.tv",
    "bftv.gay",
    "boyfriendtv.net",
    "boyfriendtv.org",
    "boyfriendtv.fun",
    "boyfriendtv.im",
    "boyfriendtv.xyz",
    "boyfriendtv.xxx",
    "boyfriendtv.info",
    "boyfriendtv.me",
    "boyfriendtv.ws",
    "boyfriendfans.com",
    "boyfriendstar.com",
    "boyfriendfan.com",
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_mirror_domains_are_routed():
    package = SCRAPER.parent
    yml = (package / "boyfriendtv.yml").read_text(encoding="utf-8")
    manifest = (package / "manifest").read_text(encoding="utf-8")
    for domain in MIRROR_DOMAINS:
        for path in ("videos/", "embed/"):
            assert f"{domain}/{path}" in yml, (domain, path)
            assert f"{domain}/{path}" in manifest, (domain, path)
        for path in ("pornstars/", "creators/"):
            assert f"{domain}/{path}" in yml, (domain, path)
            assert f"{domain}/{path}" in manifest, (domain, path)


def test_image_hosts_are_normalised():
    assert bf.normalise_image_url(
        "https://cc.boyfriendtv.in/bftv/models/1/photo.jpg"
    ) == "https://cc.boyfriendtv.com/bftv/models/1/photo.jpg"
    assert bf.normalise_image_url(
        "https://cc.bftv.tv/bftv/models/1/photo.jpg?x=1"
    ) == "https://cc.boyfriendtv.com/bftv/models/1/photo.jpg?x=1"
    assert bf.normalise_image_url(
        "https://cc.boyfriendtv.com/bftv/models/1/photo.jpg"
    ) == "https://cc.boyfriendtv.com/bftv/models/1/photo.jpg"
    assert bf.normalise_image_url(
        "https://cdn77-t.boyfriendtv.com/a.jpg"
    ) == "https://cdn77-t.boyfriendtv.com/a.jpg"


def test_parse_scene():
    scene = bf.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert scene["date"] == "2023-08-04"
    assert scene["duration"] == 486
    assert scene["image"].endswith(".mp4-full-5.jpg")
    assert scene["performers"] == [{
        "name": "Sean Duran",
        "url": "https://www.bftv.tv/pornstars/sean-duran-2045/",
    }]
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:4] == ["Anal", "Big Cock", "Domination", "Fetish"]
    assert "Tags" not in tags


def test_parse_performer():
    performer = bf.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer["name"] == "Sean Duran"
    assert performer["height"] == 178
    assert performer["eye_color"] == "Blue"
    assert performer["hair_color"] == "Shaved/Bald"
    assert performer["circumcised"] is True
    assert performer["image"].endswith("36945_200x300-320x480.jpg")
    tags = [tag["name"] for tag in performer["tags"]]
    assert "Bareback" in tags
    assert "Tags" not in tags


def test_parse_scene_list():
    scenes = bf.parse_scene_list(fixture("search.html"), "https://www.bftv.tv")
    assert scenes[0]["title"] == "Black dildo stretches white bussy"
    assert scenes[0]["url"] == (
        "https://www.bftv.tv/videos/1528169/black-dildo-stretches-white-bussy/")
    assert scenes[0]["duration"] == 553


def test_parse_scene_list_mtile_markup():
    html = (
        '<ul class="media-listing-grid"><li class="js-pop mtile-x7 ">'
        '<div data-video-id="1128817" class="mtile-x7__inner-wrapper">'
        '<a href="/videos/1128817/onlyflans/">'
        '<img src="https://cdn.example/poster.jpg" alt="Onlyflans">'
        '<span class="mtile-x7__info-item mtile-x7__info-item-length">'
        "24:32</span></a>"
        '<p class="titlevideospot"><a href="/videos/1128817/onlyflans/" '
        'title="Onlyflans">Onlyflans</a></p>'
        '<a href="/videos/1128817/onlyflans/" class="mtile-x7__title" '
        'title="Onlyflans">Onlyflans</a></li></ul>'
    )
    scenes = bf.parse_scene_list(html, "https://www.bftv.tv")
    assert scenes == [{
        "title": "Onlyflans",
        "url": "https://www.bftv.tv/videos/1128817/onlyflans/",
        "image": "https://cdn.example/poster.jpg",
        "duration": 1472,
    }]


def test_scene_search_uses_searchgate(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        return fixture("search.html")

    monkeypatch.setattr(bf, "http_text", fake_http)

    bf.search_scenes("black dildo")

    assert seen and "/searchgate/?q=black+dildo&contenttype=1" in seen[0]


def test_gate_raises_clear_error(monkeypatch):
    gate = (
        "<html><body><h1>Age Verification is required</h1>"
        "<script>ageRequired: true</script></body></html>"
    )
    monkeypatch.setattr(bf, "http_text", lambda *a, **k: gate)

    with pytest.raises(bf.ScraperError, match="Age verification"):
        bf.fetch_scene(SCENE_URL)


def test_gate_raises_blocked_error(monkeypatch):
    gate = "<html><body><h1>Age Verification is required</h1></body></html>"
    monkeypatch.setattr(bf, "http_text", lambda *a, **k: gate)

    with pytest.raises(bf.BlockedError):
        bf.fetch_scene(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    import io

    def blocked(action, payload):
        raise bf.BlockedError("age gate")

    monkeypatch.setattr(bf, "stash_action", blocked)
    monkeypatch.setattr(bf, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"name": "anything"}'))

    assert bf.main(["--stash", "sceneByName"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "[]"
    assert captured.err == ""


def test_http_text_falls_back_to_flaresolverr(monkeypatch):
    gate = "<html><body><h1>Age Verification is required</h1></body></html>"
    seen = {}

    monkeypatch.setattr(bf, "_proxy", lambda: "http://user:pass@proxy:3128")
    monkeypatch.setattr(bf, "_bypass_proxy", lambda url: False)
    monkeypatch.setattr(bf, "_direct_text", lambda *a, **k: gate)

    def fake_solver(url, proxy=None):
        seen["url"] = url
        seen["proxy"] = proxy
        return fixture("scene.html")

    monkeypatch.setattr(bf, "_flaresolverr_text", fake_solver)

    page = bf.http_text(SCENE_URL)

    assert "VideoObject" in page
    assert seen == {"url": SCENE_URL, "proxy": "http://user:pass@proxy:3128"}


def test_http_text_reports_block_when_solver_cannot_help(monkeypatch):
    gate = "<html><body><h1>Age Verification is required</h1></body></html>"

    monkeypatch.setattr(bf, "_proxy", lambda: None)
    monkeypatch.setattr(bf, "_direct_text", lambda *a, **k: gate)
    monkeypatch.setattr(bf, "_flaresolverr_text", lambda *a, **k: gate)

    with pytest.raises(bf.ScraperError, match="Age verification"):
        bf.http_text(SCENE_URL)


def test_headers_use_solver_clearance(monkeypatch):
    monkeypatch.setattr(
        bf, "_clearance_headers",
        lambda url, proxy: {
            "Cookie": "cf_clearance=abc", "User-Agent": "SolverUA/1.0"})
    monkeypatch.setattr(bf, "_cookies", lambda url=None: "sid=1")

    headers = bf._headers(
        None, "https://www.boyfriendtv.in/videos/814614/white-bull/")

    assert headers["User-Agent"] == "SolverUA/1.0"
    assert "sid=1" in headers["Cookie"]
    assert "cf_clearance=abc" in headers["Cookie"]


def test_flaresolverr_payload_forwards_proxy_credentials():
    payload = bf._flaresolverr_payload(
        SCENE_URL, "http://user:p%40ss@proxy.example:3128")

    assert payload["proxy"] == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }


def test_flaresolverr_timeout_env_override(monkeypatch):
    monkeypatch.setenv("BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", "90000")
    assert bf._timeout_ms(
        "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000) == 90000
    monkeypatch.setenv("BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", "not-a-number")
    assert bf._timeout_ms(
        "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000) == 120000


def test_flaresolverr_text_uses_named_session(monkeypatch):
    calls = []

    def fake_post(payload, timeout):
        calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": []}
        if payload["cmd"] == "sessions.create":
            return {"status": "ok"}
        return {"status": "ok", "solution": {"response": "page"}}

    monkeypatch.setattr(bf, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(bf, "FLARESOLVERR_URL", "http://solver/v1")

    assert bf._flaresolverr_text(SCENE_URL) == "page"
    assert [call["cmd"] for call in calls] == [
        "sessions.list", "sessions.create", "request.get"]
    assert calls[2]["session"] == bf.FLARESOLVERR_SESSION


def test_flaresolverr_text_reuses_established_session(monkeypatch):
    calls = []

    def fake_post(payload, timeout):
        calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": [bf.FLARESOLVERR_SESSION]}
        if payload["cmd"] == "sessions.create":
            raise AssertionError("should reuse the existing session")
        return {"status": "ok", "solution": {"response": "page"}}

    monkeypatch.setattr(bf, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(bf, "FLARESOLVERR_URL", "http://solver/v1")

    assert bf._flaresolverr_text(SCENE_URL) == "page"
    assert [call["cmd"] for call in calls] == ["sessions.list", "request.get"]
    assert calls[1]["session"] == bf.FLARESOLVERR_SESSION


def test_flaresolverr_text_recreates_dead_session(monkeypatch):
    calls = []
    responses = [
        {"status": "ok", "sessions": []},
        {"status": "ok"},
        {"status": "error", "message": "invalid session id"},
        {"status": "ok"},
        {"status": "ok"},
        {"status": "ok", "solution": {"response": "recovered"}},
    ]

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        return responses.pop(0)

    monkeypatch.setattr(bf, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(bf, "FLARESOLVERR_URL", "http://solver/v1")

    assert bf._flaresolverr_text(SCENE_URL) == "recovered"
    assert calls == ["sessions.list", "sessions.create", "request.get",
                     "sessions.destroy", "sessions.create", "request.get"]


def test_flaresolverr_text_recreates_session_after_disconnect(monkeypatch):
    calls = []
    responses = [
        {"status": "ok", "sessions": [bf.FLARESOLVERR_SESSION]},
        {"status": "error",
         "message": "HTTPConnectionPool: Connection refused"},
        {"status": "ok"},
        {"status": "ok"},
        {"status": "ok", "solution": {"response": "recovered"}},
    ]

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        return responses.pop(0)

    monkeypatch.setattr(bf, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(bf, "FLARESOLVERR_URL", "http://solver/v1")

    assert bf._flaresolverr_text(SCENE_URL) == "recovered"
    assert calls == ["sessions.list", "request.get", "sessions.destroy",
                     "sessions.create", "request.get"]


def test_flaresolverr_session_reuses_concurrently_created_session(monkeypatch):
    calls = []
    responses = [
        {"status": "ok", "sessions": []},
        {"status": "error", "message": "session already exists"},
        {"status": "ok", "sessions": [bf.FLARESOLVERR_SESSION]},
    ]

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        return responses.pop(0)

    monkeypatch.setattr(bf, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(bf, "FLARESOLVERR_URL", "http://solver/v1")

    assert bf._flaresolverr_session(None) == bf.FLARESOLVERR_SESSION
    assert calls == ["sessions.list", "sessions.create", "sessions.list"]


def test_tags_ignore_see_more_links():
    block = (
        '<a href="/tags/anal/">Anal</a>'
        '<a href="/tags/creators/">&gt;&gt;&gt; See more &gt;&gt;&gt;</a>'
    )
    assert bf._tags(block, {}) == [{"name": "Anal"}]


def test_fragment_url_and_title(monkeypatch):
    monkeypatch.setattr(bf, "fetch_scene", lambda url: {"title": "from url"})
    assert bf._scene_from_fragment({"url": SCENE_URL}) == {"title": "from url"}

    monkeypatch.setattr(
        bf, "scene_for_title",
        lambda title: None if title == "zzzz no match" else {"title": title})
    assert bf._scene_from_fragment({"title": "Some Scene"}) == {
        "title": "Some Scene"}

    assert bf._scene_from_fragment({"title": "zzzz no match"}) == {}


def test_performer_for_name_uses_search(monkeypatch):
    monkeypatch.setattr(
        bf, "search_performers",
        lambda name, base=bf.BASE: [{"name": "Sean Duran", "url": PERFORMER_URL}])
    monkeypatch.setattr(
        bf, "fetch_performer",
        lambda url: bf.parse_performer(fixture("performer.html"), url))

    performer = bf.performer_for_name("Sean Duran")
    assert performer["name"] == "Sean Duran"


def test_stash_result_stringifies_fields():
    result = bf._stash_result({
        "duration": 486,
        "performers": [{
            "name": "Sean Duran",
            "height": 178,
            "circumcised": True,
        }],
    })
    assert result["duration"] == "486"
    assert result["performers"][0]["height"] == "178"
    assert result["performers"][0]["circumcised"] == "Cut"
