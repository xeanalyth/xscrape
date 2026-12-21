import importlib.util
import json
import re
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "niceporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("niceporn_scraper", SCRAPER)
np = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(np)

FIXTURES = Path(__file__).parent / "fixtures"
MOV_URL = (
    "https://niceporn.tv/mov/107678303/"
    "bisexual-anal-sex-threesome-with-skinny-blode-girls/"
)
XID_URL = "https://niceporn.tv/xid/4061929/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_mov_scene():
    scene = np.parse_scene(fixture("scene_mov.html"), MOV_URL)

    assert scene["title"] == (
        "Bisexual anal sex threesome with skinny blode girls")
    assert scene["code"] == "107678303"
    assert scene["url"] == MOV_URL
    assert scene["date"] == "2026-02-05"
    assert scene["duration"] == 591
    assert scene["image"] == (
        "https://evocdn.net/hw/niceporn.tv/15/files/0c13/43c1/73bd/"
        "838e/c013/cf4c/5f13/1c34/1.jpg")
    assert scene["studio"] == {"name": "RatXxx"}
    assert scene["tags"] == [{"name": "Shaving"}]
    assert "details" not in scene
    assert "performers" not in scene


def test_parse_xid_scene():
    scene = np.parse_scene(fixture("scene_xid.html"), XID_URL)

    assert scene["title"] == "Naughty bisexual hardcore sex"
    assert scene["code"] == "4061929"
    assert scene["url"] == XID_URL
    assert scene["date"] == "2021-04-19"
    assert scene["duration"] == 739
    assert scene["studio"] == {"name": "Xvideos"}
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:3] == ["MMF", "Bisexual", "Bisex"]
    assert "Groupsexporn" in tags


def test_parse_search_results():
    scenes = np.parse_scene_list(fixture("search.html"))

    assert len(scenes) == 1
    scene = scenes[0]
    assert scene["title"] == (
        "Bisexual anal sex threesome with skinny blode girls")
    assert scene["url"] == MOV_URL
    assert scene["duration"] == 591
    assert scene["studio"] == {"name": "RatXxx"}
    assert scene["tags"] == [{"name": "Shaving"}]
    assert scene["image"].endswith("/1.jpg")


def test_scene_url_helpers():
    assert np.is_scene_url(MOV_URL)
    assert np.is_scene_url(XID_URL)
    assert np.is_scene_url("https://niceporn.tv/embed/107678303/")
    assert np.is_scene_url("https://niceporn.tv/embedx/4061929/")
    assert not np.is_scene_url("https://niceporn.tv/tube/ratxxx/")
    assert not np.is_scene_url("https://example.com/mov/1/slug/")
    assert np.scene_url_from(XID_URL + "?e=kdfaev28e9") == XID_URL
    assert np.scene_url_from("https://niceporn.tv/mov/107678303/x/") == (
        "https://niceporn.tv/mov/107678303/x/")


def test_fetch_embed_resolves_route(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if "/mov/4061929/" in url:
            raise np.ScraperError("HTTP 404", status=404)
        return fixture("scene_xid.html")

    monkeypatch.setattr(np, "http_text", fake_http)
    scene = np.fetch_scene("https://niceporn.tv/embed/4061929/")
    assert scene["code"] == "4061929"
    assert calls == [
        "https://niceporn.tv/mov/4061929/x/",
        "https://niceporn.tv/xid/4061929/",
    ]


def test_scene_for_title_fetches_best_match(monkeypatch):
    monkeypatch.setattr(
        np, "http_text",
        lambda url, proxy=None: fixture("search.html")
        if "/cache/find/" in url else fixture("scene_mov.html"))
    scene = np.scene_for_title(
        "Bisexual anal sex threesome with skinny blode girls - NicePorn.Tv")
    assert scene["code"] == "107678303"


def test_duration_and_date_helpers():
    assert np._parse_duration("PT9M51S") == 591
    assert np._parse_duration("1 h 2 min") == 3720
    assert np._parse_duration("09:51") == 591
    assert np._parse_date("2026-02-05T05:52:29+00:00") == "2026-02-05"


def test_clean_title_strips_site_and_resolution():
    assert np.clean_title(
        "Bisexual Anal Sex Threesome - NicePorn.Tv - 1080p.mp4") == (
        "Bisexual Anal Sex Threesome")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(np, "_proxy_override", None)
    monkeypatch.setenv("NICEPORN_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert np._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("NICEPORN_PROXY")
    assert np._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(np, "_proxy_override", None)
    monkeypatch.delenv("NICEPORN_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(np.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(np, "_curl_text", fake_curl)
    assert np.http_text(MOV_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


def test_stash_action_scene_by_fragment_uses_url(monkeypatch):
    monkeypatch.setattr(
        np, "http_text", lambda url, proxy=None: fixture("scene_mov.html"))
    result = np.stash_action("sceneByFragment", {"url": MOV_URL})
    assert result["code"] == "107678303"

    wrapped = np._stash_result(result)
    assert wrapped["urls"] == [MOV_URL]
    assert "url" not in wrapped
    assert wrapped["tags"] == [{"name": "Shaving"}]


def test_stash_action_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        np, "http_text", lambda url, proxy=None: fixture("search.html"))
    result = np.stash_action("sceneByName", {"name": MOV_URL.rsplit("/", 2)[1]})
    assert isinstance(result, list)
    assert result and result[0]["url"] == MOV_URL


def test_stash_action_unknown_raises():
    try:
        np.stash_action("bogus", {})
    except np.ScraperError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected ScraperError")


def test_main_returns_empty_on_scene_by_name_error(monkeypatch, capsys):
    monkeypatch.setattr(
        np, "http_text", lambda *a, **k: (_ for _ in ()).throw(
            np.ScraperError("boom")))
    monkeypatch.setattr(
        np.sys, "stdin",
        type("In", (), {"read": staticmethod(lambda: json.dumps(
            {"name": "anything"}))})())
    assert np.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_manifest_controls_site_noise_regex():
    assert not re.search(r"niceporn", np.clean_title("Normal Scene"), re.I)
