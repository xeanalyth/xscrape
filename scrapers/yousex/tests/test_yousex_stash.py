import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "yousex_scraper.py"
SPEC = importlib.util.spec_from_file_location("yousex_scraper", SCRAPER)
yx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(yx)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://yousex.me/id-26432613/"
    "amateur-couples-swinging-at-home-party/"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = yx.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Amateur Couples Swinging at Home Party"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2021-04-19"
    assert scene["duration"] == 660
    assert scene["code"] == "26432613"
    assert scene["image"] == (
        "https://evocdn.net/i/yousex.me/poster/26432613.jpg")
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:5] == [
        "hardcore", "amateur", "homemade", "threesome", "foursome"]
    assert "czechav" in tags


def test_parse_search_results():
    scenes = yx.parse_scene_list(fixture("search.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"].startswith("Pareja swinger madurita")
    assert scenes[0]["url"] == (
        "https://yousex.me/id-56610931/"
        "pareja-swinger-madurita-se-lo-monta-primero-con-una-amiga-en-casa-"
        "y-al-dia-siguiente-con-una-pareja-joven-en-la-playa./")
    assert scenes[0]["duration"] == 1260
    assert scenes[0]["image"].endswith("/1.jpg")


def test_scene_url_strips_embed_token():
    url = SCENE_URL + "?e=kofdtmk44f6"
    assert yx._scene_url_from(url) == SCENE_URL


def test_duration_parser():
    assert yx._parse_duration("11 min") == 660
    assert yx._parse_duration("60 sec") == 60
    assert yx._parse_duration("1 h 2 min") == 3720


def test_clean_title_removes_site_noise():
    assert yx.clean_title("Some Scene - YouSexMe.mp4") == "Some Scene"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(yx, "_proxy_override", None)
    monkeypatch.setenv("YOUSEX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert yx._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("YOUSEX_PROXY")
    assert yx._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(yx, "_proxy_override", None)
    monkeypatch.delenv("YOUSEX_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(yx.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(yx, "_curl_text", fake_curl)
    assert yx.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


class _SolverResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


def _capture_solver_payload(monkeypatch, module, proxy):
    captured = {}

    class _Opener:
        def open(self, request, timeout=None):
            captured.update(json.loads(request.data.decode("utf-8")))
            return _SolverResponse(
                b'{"status": "ok", "solution": {"response": "<html/>"}}')

    monkeypatch.setattr(module, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(module, "_proxy", lambda: proxy)
    monkeypatch.setattr(module, "_bypass_proxy", lambda url: False)
    monkeypatch.setattr(
        module.urllib.request, "build_opener", lambda *a, **k: _Opener())
    return captured


def test_flaresolverr_payload_forwards_proxy(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, yx, "http://user:p%40ss@proxy.example:3128")

    assert yx._flaresolverr_text(SCENE_URL) == "<html/>"
    assert captured["proxy"] == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["session"] == yx.FLARESOLVERR_SESSION


def test_flaresolverr_payload_skips_bypassed_hosts(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, yx, "http://proxy.example:3128")
    monkeypatch.setattr(yx, "_bypass_proxy", lambda url: True)

    assert yx._flaresolverr_text(SCENE_URL) == "<html/>"
    assert "proxy" not in captured
    assert captured["session"] == yx.FLARESOLVERR_SESSION


def test_search_queries_shorten_long_titles():
    queries = yx.search_queries(
        "Insane guy anal fucks three slaves")
    assert queries == [
        "Insane guy anal fucks three",
        "Insane guy anal fucks",
        "Insane guy anal",
        "Insane guy",
    ]


def test_search_scenes_falls_back_to_shorter_query(monkeypatch):
    calls = []

    def fake_search_once(query, limit=20, allow_solver=True):
        calls.append((query, allow_solver))
        if query == "Insane guy anal fucks three":
            return yx.parse_scene_list(fixture("search.html"), limit=1)
        return []

    monkeypatch.setattr(yx, "_search_once", fake_search_once)
    results = yx.search_scenes("Insane guy anal fucks three slaves")
    assert len(results) == 1
    assert calls[0] == ("Insane guy anal fucks three", True)


def test_trigger_words_function_and_cli(tmp_path):
    import subprocess
    import sys

    assert yx.trigger_words() == ["YouSexMe", "YouSex"]
    result = subprocess.run(
        [sys.executable, str(SCRAPER), "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == ["YouSexMe", "YouSex"]
