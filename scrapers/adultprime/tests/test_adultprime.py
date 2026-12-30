import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "adultprime_scraper", ROOT / "adultprime_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_new_scene_layout():
    url = "https://adult-prime.com/de/video/peace_vs_pleasure_part_55"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Peace VS Pleasure - Part 5/5"
    assert scene["date"] == "2025-01-02"
    assert scene["duration"] == 1889
    assert scene["code"] == "137442"
    assert scene["details"].startswith("In Peace VS Pleasure")
    assert scene["image"] == (
        "https://cdnstatic.imctransfer.com/static_01/137000/137442/image_midi_50.jpg")
    assert scene["studio"]["name"] == "Club Sweethearts"
    assert scene["studio"]["urls"] == [
        "https://adult-prime.com/studio/clubsweethearts"]
    assert scene["performers"] == [
        {"name": "Amelia Ost", "urls": ["https://adult-prime.com/model/amelia_ost"]},
        {"name": "Litith Liber", "urls": ["https://adult-prime.com/model/litith_liber"]},
    ]
    assert "https://adult-prime.com/video/peace_vs_pleasure_part_55" in scene["urls"]
    assert url in scene["urls"]


def test_parse_old_scene_layout():
    url = "https://adultprime.com/studios/video/12345"
    scene = module.parse_scene(
        (FIXTURES / "old_scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Old Scene"
    assert scene["code"] == "12345"
    assert scene["date"] == "2006-01-02"
    assert scene["details"] == "An older layout description."
    assert scene["image"] == "https://cdn.adultprime.com/old-scene.jpg"
    assert scene["performers"] == [
        {"name": "Jane Doe", "urls": ["https://adultprime.com/model/jane_doe"]}]
    assert scene["studio"] == {"name": "Test Studio"}
    assert [tag["name"] for tag in scene["tags"]] == ["Anal", "HD"]
    assert scene["urls"] == [url]


def test_language_handling_and_fetch_request(monkeypatch):
    assert module.request_url(
        "https://adult-prime.com/de/video/peace_vs_pleasure_part_55") == (
        "https://adult-prime.com/video/peace_vs_pleasure_part_55")
    assert module.request_url(
        "https://adult-prime.com/nl/video/peace_vs_pleasure_part_55") == (
        "https://adult-prime.com/video/peace_vs_pleasure_part_55")
    assert module.request_url(
        "https://adultprime.com/studios/video/12345") == (
        "https://adultprime.com/studios/video/12345")
    assert module.language_for_url(
        "https://adult-prime.com/nl/video/x") == "nl"

    captured = {}
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(
        "https://adult-prime.com/de/video/peace_vs_pleasure_part_55")
    assert captured["url"] == "https://adult-prime.com/video/peace_vs_pleasure_part_55"
    assert captured["headers"] == {"Cookie": "ap_lang=en"}
    assert scene["title"] == "Peace VS Pleasure - Part 5/5"


def test_search_fixture(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    results = module.search_scenes("peace")
    assert results == [{
        "title": "Peace VS Pleasure - Part 5/5",
        "urls": ["https://adult-prime.com/video/peace_vs_pleasure_part_55"],
        "image": "https://cdnstatic.imctransfer.com/static_01/137000/137442/image_midi_50.jpg",
        "date": "2025-01-02",
    }]


def test_routing_and_fragment_miss():
    assert module.is_scene_url("https://adultprime.com/studios/video/12345")
    assert module.is_scene_url(
        "https://adult-prime.com/video/peace_vs_pleasure_part_55")
    assert module.is_scene_url(
        "https://adult-prime.com/de/video/peace_vs_pleasure_part_55")
    assert module.is_scene_url("https://adult-prime.com/video.php?id=1")
    assert not module.is_scene_url("https://adult-prime.com/")
    assert not module.is_scene_url("https://adult-prime.com/videos/")
    assert not module.is_scene_url("https://example.com/video/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"title": "x", "url": "https://adult-prime.com/video/x"})["urls"] == [
        "https://adult-prime.com/video/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()
