import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "beeg_scraper.py"
SPEC = importlib.util.spec_from_file_location("beeg_scraper", SCRAPER)
bg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bg)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://beeg.com/1277207756"


def facts():
    return json.loads((FIXTURES / "facts.json").read_text(encoding="utf-8"))


def test_parse_scene():
    scene = bg.parse_scene(facts(), SCENE_URL)

    assert scene["title"] == "Czech teens licking each other"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2024-03-01"
    assert scene["duration"] == 1114
    assert scene["code"] == "1277207756"
    assert scene["image"] == (
        "https://thumbs.externulls.com/videos/1277207756/101.jpg"
        "?size=1280x720")
    assert scene["studio"] == {
        "name": "Sapphic Erotica",
        "url": "https://beeg.com/tag/SapphicErotica",
    }
    tags = [tag["name"] for tag in scene.get("tags", [])]
    assert "720p" not in tags
    assert "4-20 Min" not in tags


def test_scene_url_from_variants():
    assert bg._scene_url_from("https://beeg.com/-1277207756") == SCENE_URL
    assert bg._scene_url_from("https://www.beeg.com/1277207756?t=1-2") == SCENE_URL
    assert bg._scene_url_from("https://beeg.com/video/1277207756") == SCENE_URL


def test_clean_title_removes_site_noise():
    assert bg.clean_title("Some Scene - Beeg.com.mp4") == "Some Scene"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(bg, "_proxy_override", None)
    monkeypatch.setenv("BEEG_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert bg._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("BEEG_PROXY")
    assert bg._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(bg, "_proxy_override", None)
    monkeypatch.delenv("BEEG_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(bg.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "{}"

    monkeypatch.setattr(bg, "_curl_text", fake_curl)
    assert bg.http_text(SCENE_URL) == "{}"
    assert captured["proxy"] == "http://standard-proxy:3128"
