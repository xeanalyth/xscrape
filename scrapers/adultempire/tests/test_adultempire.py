import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "adultempire_scraper", ROOT / "adultempire_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_movie_fixture():
    url = "https://www.adultempire.com/5154400/busty-arab-client-test-the-house-by-fucking-her-real-estate-agent-porn-videos.html"
    scene = module.parse_movie_scene(
        (FIXTURES / "movie.html").read_text(encoding="utf-8"), url)
    assert scene["title"].startswith("Busty Arab Client")
    assert scene["date"] == "2026-11-16"
    assert scene["production_date"] == "2026"
    assert scene["studio"] == {"name": "Yasmina & Brady"}
    assert scene["image"].startswith("https://imgs4cdn.adultempire.com/movie/")
    assert [p["name"] for p in scene["performers"]] == [
        "Yasmina Khan", "Brady"]
    assert {t["name"] for t in scene["tags"]} >= {"Asian", "Big Tits"}
    assert scene["groups"][0]["name"] == scene["title"]


def test_parse_group_fixture():
    url = "https://www.adultempire.com/5154400/busty-arab-client-test-the-house-by-fucking-her-real-estate-agent-porn-videos.html"
    group = module.parse_group(
        (FIXTURES / "movie.html").read_text(encoding="utf-8"), url)
    assert group["name"].startswith("Busty Arab Client")
    assert group["front_image"].startswith("https://imgs4cdn.adultempire.com/")
    assert group["studio"] == {"name": "Yasmina & Brady"}


def test_parse_clip_fixture():
    url = "https://www.adultempire.com/clip/1808666/busty-arab-client-test-the-house-by-fucking-her-real-estate-agent-streaming-scene.html"
    scene = module.parse_clip(
        (FIXTURES / "clip.html").read_text(encoding="utf-8"), url)
    assert scene["title"].startswith("Busty Arab Client")
    assert scene["code"] == "1808666"
    assert scene["date"] == "2026-11-16"
    assert scene["studio"] == {"name": "Yasmina & Brady"}
    assert [p["name"] for p in scene["performers"]] == [
        "Yasmina Khan", "Brady"]
    assert scene["image"].startswith("https://imgs4cdn.adultempire.com/")


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"),
        "https://www.adultempire.com/318493/angela-white-pornstars.html")
    assert performer["name"] == "Angela White"
    assert performer["height"] == "157"
    assert performer["weight"] == "59"
    assert performer["eye_color"] == "Blue"
    assert performer["country"] == "Australia"
    assert performer["measurements"] == "32GG-28-38"
    assert performer["aliases"] == "Angie"
    assert performer["images"][0].startswith("https://imgs")
    assert "Angela White is" in performer["details"]


def test_search_and_routing(monkeypatch):
    movie_markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    perf_markup = (FIXTURES / "performer_search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text",
                        lambda url, **k: perf_markup if "performer/search" in url else movie_markup)
    scenes = module.search_scenes("test")
    assert scenes and scenes[0]["urls"][0].startswith("https://www.adultempire.com/")
    performers = module.search_performers("angela")
    assert performers and performers[0]["name"] == "Angela White"
    assert module.is_scene_url(
        "https://www.adultempire.com/5154400/busty-arab-client-test-the-house-by-fucking-her-real-estate-agent-porn-videos.html")
    assert module.is_clip_url(
        "https://www.adultempire.com/clip/1808666/busty-arab-client-test-the-house-by-fucking-her-real-estate-agent-streaming-scene.html")
    assert module.is_performer_url(
        "https://www.adultempire.com/318493/angela-white-pornstars.html")
