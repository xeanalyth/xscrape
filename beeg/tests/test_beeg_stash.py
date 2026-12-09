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


def test_fetch_scene_strips_leading_zero(monkeypatch):
    requested = []

    def fake_http_json(url):
        requested.append(url)
        return facts()

    monkeypatch.setattr(bg, "http_json", fake_http_json)
    bg.fetch_scene("https://beeg.com/-1277207756")
    assert requested == [
        "https://store.externulls.com/facts/file/1277207756"]


def test_tag_groups_dedupes_performers():
    data = {"tags": [
        {"tg_name": "Piper Perri", "is_person": True},
        {"tg_name": "piper perri", "is_person": True},
        {"tg_name": "Naomi Woods", "is_person": True},
    ]}
    _, performers, _ = bg._tag_groups(data)
    assert performers == [
        {"name": "Piper Perri"}, {"name": "Naomi Woods"}]


def test_scene_url_from_variants():
    assert bg._scene_url_from("https://beeg.com/-1277207756") == SCENE_URL
    assert bg._scene_url_from("https://www.beeg.com/1277207756?t=1-2") == SCENE_URL
    assert bg._scene_url_from("https://beeg.com/video/1277207756") == SCENE_URL


def test_clean_title_removes_site_noise():
    assert bg.clean_title("Some Scene - Beeg.com.mp4") == "Some Scene"


def test_search_scenes_uses_tag_videos(monkeypatch):
    async def fake_search(query, limit):
        assert query == "Mila Pie"
        return [{"tg_slug": "MilaPie", "tg_name": "Mila Pie"}]

    monkeypatch.setattr(bg, "_ws_search_async", fake_search)
    monkeypatch.setattr(bg, "http_json", lambda url: [facts()])

    scenes = bg.search_scenes("Mila Pie")

    assert len(scenes) == 1
    assert scenes[0]["title"] == "Czech teens licking each other"
    assert scenes[0]["url"] == SCENE_URL


def test_search_performers_filters_people(monkeypatch):
    monkeypatch.setattr(bg, "_search_tags", lambda query: [
        {"Tg_type": "people", "tg_name": "Mila Pie", "tg_slug": "MilaPie"},
        {"Tg_type": "other", "tg_name": "Teens", "tg_slug": "Teens"},
    ])
    assert bg.search_performers("Mila Pie") == [{
        "name": "Mila Pie",
        "urls": ["https://beeg.com/MilaPie"],
    }]


def test_fetch_performer_uses_tag_api(monkeypatch):
    monkeypatch.setattr(bg, "http_json", lambda url: {
        "tg_name": "Mila Pie", "tg_slug": "MilaPie"})
    assert bg.fetch_performer("https://beeg.com/MilaPie") == {
        "name": "Mila Pie",
        "urls": ["https://beeg.com/MilaPie"],
    }


def test_scene_from_fragment_falls_back_to_search(monkeypatch):
    monkeypatch.setattr(bg, "search_scenes",
                        lambda title, limit=1: [{"title": title,
                                                 "url": SCENE_URL}])
    scene = bg._scene_from_fragment({"title": "Czech teens licking each other"})
    assert scene["url"] == SCENE_URL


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
