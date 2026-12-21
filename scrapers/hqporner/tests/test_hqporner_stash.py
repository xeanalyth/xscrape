import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "hqporner_scraper.py"
SPEC = importlib.util.spec_from_file_location("hqporner_scraper", SCRAPER)
hqporner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hqporner)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "stash_scene.html").read_text(encoding="utf-8")
PLAYER_HTML = (FIXTURES / "stash_player.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "stash_search.html").read_text(encoding="utf-8")
ACTRESS_HTML = (FIXTURES / "stash_actress.html").read_text(encoding="utf-8")
GIRLS_HTML = (FIXTURES / "stash_girls.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://hqporner.com/hdporn/"
    "128837-entrance_to_her_ass_approved.html"
)
SEARCH_URL = "https://hqporner.com/?q=entrance+to+her+ass+approved"
PLAYER_URL = "https://mydaddy.cc/video/6602aa0b985afb40bb/"
ACTRESS_URL = "https://hqporner.com/actress/anissa-kate"
POSTER = "https://s33.bigcdn.cc/pubs/6b103ffd081f99.31352904/main.jpg"


def test_headers_use_solver_clearance(monkeypatch):
    monkeypatch.setattr(
        hqporner, "_clearance_headers",
        lambda url, proxy: {
            "Cookie": "cf_clearance=abc", "User-Agent": "SolverUA/1.0"})

    headers = hqporner._headers(VIDEO_URL)

    assert headers["User-Agent"] == "SolverUA/1.0"
    assert headers["Cookie"] == "cf_clearance=abc"


def test_parse_scene():
    scene = hqporner.parse_scene(SCENE_HTML, VIDEO_URL, PLAYER_HTML)

    assert scene["title"] == "entrance to her ass approved"
    assert scene["url"] == VIDEO_URL
    assert scene["image"] == POSTER
    assert scene["duration"] == 1308
    assert scene["studio"] == {
        "name": "HQPorner",
        "url": "https://hqporner.com/",
    }
    assert scene["performers"] == [{"name": "Anissa Kate"}]
    assert scene["tags"] == [
        {"name": "60fps"},
        {"name": "anal"},
        {"name": "big ass"},
        {"name": "big tits"},
        {"name": "brunette"},
        {"name": "cumshot"},
        {"name": "hairy"},
    ]
    assert "date" not in scene


def test_parse_scene_without_player_omits_image():
    scene = hqporner.parse_scene(SCENE_HTML, VIDEO_URL)

    assert "image" not in scene
    assert scene["duration"] == 1308


def test_parse_player_poster_handles_escaped_javascript():
    assert hqporner.parse_player_poster(PLAYER_HTML) == POSTER
    assert hqporner.parse_player_poster(
        '<video poster="//cdn.example/poster.jpg"></video>'
    ) == "https://cdn.example/poster.jpg"


def test_find_embed_url_skips_ads():
    markup = """
        <iframe src="https://a.adtng.com/get/10016931"></iframe>
        <iframe src="//mydaddy.cc/video/6602aa0b985afb40bb/"></iframe>
    """
    assert hqporner.find_embed_url(markup) == PLAYER_URL


def test_parse_scene_list():
    scenes = hqporner.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "entrance to her ass approved"
    assert scenes[0]["url"] == VIDEO_URL
    assert scenes[0]["image"] == (
        "https://fastporndelivery.hqporner.com/imgs/91/78/"
        "c316943106ad605_main.jpg"
    )
    assert scenes[0]["duration"] == 1308
    assert scenes[1]["title"] == "entrance to her ass approved extended"
    assert scenes[1]["duration"] == 1502


@pytest.mark.parametrize("value,expected", [
    ("Scene - HQporner.com - XXX Videos", "Scene"),
    ("Scene [HQPorner]", "Scene"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
])
def test_clean_title(value, expected):
    assert hqporner.clean_title(value) == expected


def test_pick_best_scene():
    scenes = hqporner.parse_scene_list(SEARCH_HTML)

    assert hqporner.pick_best_scene(
        scenes, "entrance to her ass approved") is scenes[0]
    assert hqporner.pick_best_scene(
        scenes, "entrance to her ass approved extended cut") is scenes[0]
    assert hqporner.pick_best_scene([], "anything") is None


def test_parse_performer():
    performer = hqporner.parse_performer(ACTRESS_HTML, ACTRESS_URL)

    assert performer == {
        "name": "Anissa Kate",
        "url": ACTRESS_URL,
    }


def test_performer_index_and_search(monkeypatch):
    monkeypatch.setattr(
        hqporner, "http_text", lambda *args, **kwargs: GIRLS_HTML)

    entries = hqporner.performer_index()
    assert len(entries) == 4
    assert {
        "name": "anissa kate",
        "url": "https://hqporner.com/actress/anissa-kate",
    } in entries

    results = hqporner.search_performers("anissa")
    assert results[0] == {
        "name": "anissa kate",
        "url": "https://hqporner.com/actress/anissa-kate",
    }


def test_search_performers_falls_back_to_direct_slug(monkeypatch):
    performer_html = """
        <html><head>
        <link rel="canonical" href="https://hqporner.com/actress/nina-hartley" />
        </head><body>
        <h1 class="main-h1"><span class="pink">Nina Hartley</span>
        porn HD videos</h1>
        </body></html>
    """

    def fake_http(url, *args, **kwargs):
        return GIRLS_HTML if url.endswith("/girls") else performer_html

    monkeypatch.setattr(hqporner, "http_text", fake_http)

    assert hqporner.search_performers("Nina Hartley") == [{
        "name": "Nina Hartley",
        "url": "https://hqporner.com/actress/nina-hartley",
    }]


def test_scene_url_helpers():
    assert hqporner.video_id_from(VIDEO_URL) == "128837"
    assert hqporner.video_id_from("128837") == "128837"
    assert hqporner.scene_url_from("128837") == (
        "https://hqporner.com/hdporn/128837.html"
    )
    assert hqporner.scene_url_from(
        "https://m.hqporner.com/hdporn/128837-entrance.html?x=1"
    ) == VIDEO_URL.replace("entrance_to_her_ass_approved", "entrance")

    with pytest.raises(hqporner.ScraperError):
        hqporner.scene_url_from("https://example.com/hdporn/1-x.html")


def test_stash_scene_by_url(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return PLAYER_HTML if "mydaddy.cc" in url else SCENE_HTML

    monkeypatch.setattr(hqporner, "http_text", fake_http)

    scene = hqporner.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"] == "entrance to her ass approved"
    assert scene["image"] == POSTER
    assert scene["performers"] == [{"name": "Anissa Kate"}]


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        hqporner, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = hqporner.stash_action("sceneByName", {"name": "entrance"})

    assert len(scenes) == 2
    assert scenes[0]["url"] == VIDEO_URL
    assert scenes[0]["duration"] == 1308


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "mydaddy.cc" in url:
            return PLAYER_HTML
        if "/?q=" in url:
            return SEARCH_HTML
        return SCENE_HTML

    monkeypatch.setattr(hqporner, "http_text", fake_http)

    scene = hqporner.stash_action("sceneByFragment", {
        "files": [{
            "path": "/data/media/"
                    "Entrance To Her Ass Approved - HQporner.com - XXX Videos.mp4",
        }],
    })

    assert scene["title"] == "entrance to her ass approved"
    assert scene["url"] == VIDEO_URL
    assert scene["image"] == POSTER


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        hqporner, "http_text", lambda *args, **kwargs: "<html></html>")

    assert hqporner.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        hqporner, "http_text", lambda *args, **kwargs: ACTRESS_HTML)

    performer = hqporner.stash_action(
        "performerByURL", {"url": ACTRESS_URL})

    assert performer["name"] == "Anissa Kate"


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        hqporner, "http_text", lambda *args, **kwargs: GIRLS_HTML)

    performers = hqporner.stash_action(
        "performerByName", {"name": "anissa"})

    assert performers[0]["name"] == "anissa kate"


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return GIRLS_HTML if url.endswith("/girls") else ACTRESS_HTML

    monkeypatch.setattr(hqporner, "http_text", fake_http)

    performer = hqporner.stash_action(
        "performerByFragment", {"name": "Anissa Kate"})

    assert performer["name"] == "Anissa Kate"
    assert performer["url"] == ACTRESS_URL


def test_http_text_uses_flaresolverr_after_cloudflare_403(monkeypatch):
    monkeypatch.setattr(hqporner, "_proxy", lambda: None)

    def blocked(url, proxy):
        raise hqporner.ScraperError(f"HTTP 403 for {url}", status=403)

    monkeypatch.setattr(hqporner, "_urllib_text", blocked)
    monkeypatch.setattr(
        hqporner, "_flaresolverr_text", lambda url: "<html>solved</html>")

    assert hqporner.http_text("https://hqporner.com/hdporn/1.html") == (
        "<html>solved</html>")


def test_http_text_uses_flaresolverr_for_challenge_page(monkeypatch):
    monkeypatch.setattr(hqporner, "_proxy", lambda: None)
    monkeypatch.setattr(
        hqporner, "_urllib_text",
        lambda url, proxy: "<title>Just a moment...</title>")
    monkeypatch.setattr(
        hqporner, "_flaresolverr_text", lambda url: "<html>solved</html>")

    assert hqporner.http_text("https://hqporner.com/hdporn/1.html") == (
        "<html>solved</html>")


def test_http_text_raises_blocked_error_when_solver_is_unavailable(monkeypatch):
    monkeypatch.setattr(hqporner, "_proxy", lambda: None)

    def blocked(url, proxy):
        raise hqporner.ScraperError(f"HTTP 403 for {url}", status=403)

    monkeypatch.setattr(hqporner, "_urllib_text", blocked)
    monkeypatch.setattr(hqporner, "_flaresolverr_text", lambda url: None)

    with pytest.raises(hqporner.BlockedError):
        hqporner.http_text(VIDEO_URL)


def test_http_text_raises_blocked_error_for_uncleared_challenge(monkeypatch):
    monkeypatch.setattr(hqporner, "_proxy", lambda: None)
    monkeypatch.setattr(
        hqporner, "_urllib_text",
        lambda url, proxy: "<title>Just a moment...</title>")
    monkeypatch.setattr(hqporner, "_flaresolverr_text", lambda url: None)

    with pytest.raises(hqporner.BlockedError):
        hqporner.http_text(VIDEO_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    import io

    def blocked(action, payload):
        raise hqporner.BlockedError("challenge did not clear")

    monkeypatch.setattr(hqporner, "stash_action", blocked)
    monkeypatch.setattr(hqporner, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert hqporner.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"
    assert captured.err == ""


def _capture_solver_payload(monkeypatch, module, proxy):
    captured = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status": "ok", "solution": {"response": "<html/>"}}'

    class _Opener:
        def open(self, request, timeout=None):
            captured.update(json.loads(request.data.decode("utf-8")))
            return _Response()

    monkeypatch.setattr(module, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(module, "_proxy", lambda: proxy)
    monkeypatch.setattr(module, "_bypass_proxy", lambda url: False)
    monkeypatch.setattr(
        module.urllib.request, "build_opener", lambda *a, **k: _Opener())
    return captured


def test_flaresolverr_payload_forwards_proxy(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, hqporner, "http://user:p%40ss@proxy.example:3128")

    assert hqporner._flaresolverr_text(VIDEO_URL) == "<html/>"
    assert captured["proxy"] == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["session"] == hqporner.FLARESOLVERR_SESSION


def test_flaresolverr_payload_skips_bypassed_hosts(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, hqporner, "http://proxy.example:3128")
    monkeypatch.setattr(hqporner, "_bypass_proxy", lambda url: True)

    assert hqporner._flaresolverr_text(VIDEO_URL) == "<html/>"
    assert "proxy" not in captured
    assert captured["session"] == hqporner.FLARESOLVERR_SESSION
