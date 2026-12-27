import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "alohatube_scraper.py"
SPEC = importlib.util.spec_from_file_location("alohatube_scraper", SCRAPER)
alohatube = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(alohatube)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene_list.html").read_text(encoding="utf-8")

TARGET_URL = (
    "https://www.3movs.com/videos/469730/"
    "skinny-big-tits-hot-cute-teen-stepsister-fucked-in-the-shower/"
    "?site_id=002319"
)
OUT_URL = (
    "https://www.alohatube.com/ktm/view.cgi?gid=240255123"
    "&u=" + TARGET_URL
)
TARGET_PAGE = """
<html><head>
<meta property="og:title" content="Target Page Title">
<meta property="og:image" content="https://cdn.example/preview.jpg">
<meta property="video:duration" content="569">
</head></html>
"""


def test_parse_scene_list():
    scenes = alohatube.parse_scene_list(SCENE_HTML)
    assert len(scenes) == 3

    first = scenes[0]
    assert first["title"] == (
        "Skinny Big Tits Hot Cute Teen Stepsister Fucked In The Shower")
    assert first["url"] == OUT_URL
    assert first["code"] == "240255123"
    assert first["image"] == "https://a1tb.com/g/40/25/51/23/2402551231.jpg"
    assert first["duration"] == 569
    assert first["studio"] == {"name": "3Movs"}


def test_parse_scene_list_limit():
    assert len(alohatube.parse_scene_list(SCENE_HTML, limit=2)) == 2


def test_decode_redirect():
    assert alohatube.decode_redirect(OUT_URL) == TARGET_URL
    assert alohatube.decode_redirect(
        "https://www.alohatube.com/top/") is None
    assert alohatube.decode_redirect(
        "https://www.alohatube.com/ktm/view.cgi?gid=1&u=javascript:alert(1)"
    ) is None


def test_target_key_ignores_tracking():
    left = alohatube._target_key(TARGET_URL)
    right = alohatube._target_key(
        "https://3movs.com/videos/469730/"
        "skinny-big-tits-hot-cute-teen-stepsister-fucked-in-the-shower/")
    assert left == right


def test_fetch_scene_returns_matching_card(monkeypatch):
    def fake_http(url, proxy=None):
        if "alohatube.com/new/" in url:
            return SCENE_HTML
        return TARGET_PAGE

    monkeypatch.setattr(alohatube, "http_text", fake_http)
    scene = alohatube.fetch_scene(OUT_URL)

    assert scene["title"] == (
        "Skinny Big Tits Hot Cute Teen Stepsister Fucked In The Shower")
    assert scene["url"] == OUT_URL
    assert scene["image"] == "https://a1tb.com/g/40/25/51/23/2402551231.jpg"


def test_fetch_scene_falls_back_to_target_page(monkeypatch):
    def fake_http(url, proxy=None):
        if "alohatube.com/new/" in url:
            return "<html><body>no cards</body></html>"
        return TARGET_PAGE

    monkeypatch.setattr(alohatube, "http_text", fake_http)
    scene = alohatube.fetch_scene(OUT_URL)

    assert scene["title"] == "Target Page Title"
    assert scene["url"] == OUT_URL
    assert scene["image"] == "https://cdn.example/preview.jpg"
    assert scene["duration"] == 569


def test_scene_for_title(monkeypatch):
    monkeypatch.setattr(alohatube, "http_text", lambda url, proxy=None: SCENE_HTML)
    scene = alohatube.scene_for_title(
        "Skinny Big Tits Hot Cute Teen Stepsister Fucked In The Shower")
    assert scene["code"] == "240255123"


def test_stash_scene_by_fragment_uses_filename(monkeypatch):
    monkeypatch.setattr(alohatube, "http_text", lambda url, proxy=None: SCENE_HTML)
    result = alohatube.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Skinny Big Tits Hot Cute Teen "
                           "Stepsister Fucked In The Shower.mp4"}],
    })
    assert result["code"] == "240255123"


def test_fetch_scene_resolves_gid_only_redirect(monkeypatch):
    gid_only = "https://www.alohatube.com/ktm/view.cgi?gid=240255123"
    requests = []

    def fake_final(url, proxy=None):
        requests.append(url)
        return TARGET_URL

    monkeypatch.setattr(alohatube, "_urllib_final_url", fake_final)
    monkeypatch.setattr(alohatube, "_proxy", lambda: None)
    monkeypatch.setattr(alohatube, "http_text", lambda url, proxy=None: SCENE_HTML)

    scene = alohatube.fetch_scene(gid_only)
    assert requests == [gid_only]
    assert scene["code"] == "240255123"
    assert scene["title"] == (
        "Skinny Big Tits Hot Cute Teen Stepsister Fucked In The Shower")
