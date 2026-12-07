import json
import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "tubebdsm_scraper.py"
SPEC = importlib.util.spec_from_file_location("tubebdsm_scraper", SCRAPER)
tb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tb)

FIXTURES = Path(__file__).parent / "fixtures"
OUT_URL = (
    "https://www.tubebdsm.com/out/?l=3AASJ84ZzI0rq1RtMk5xRXZEWkR4"
    "AtluaHR0cHM6Ly9maGd0ZS5jb20vdmlkZW9zL05TRFQ2Sj91dG1fY2FtcGFp"
    "Z249cGJ3X2ZyZWUmdXRtX21lZGl1bT1yZWZlcnJhbCZ1dG1fc291cmNl"
    "PXBid2VizQMPonRjAc0Hiadwb3B1bGFyAdkweyJhbGwiOiIiLCJvcmllbnRh"
    "dGlvbiI6InN0cmFpZ2h0IiwicHJpY2luZyI6IiJ9wM5rFXfpwM4ABBy%2B"
    "qHN0ZXAgZGFk2T1beyIxIjoibUdpMXp6YjNwbngifSx7IjIiOiJtN1NoaENP"
    "ZUh1TiJ9LHsiMyI6IllRMkFNaG1YY2ZDIn1d&c=fcdf538e7ce1bd53&v=3&"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_decode_out_url():
    assert tb.decode_out_url(OUT_URL) == (
        "https://fhgte.com/videos/NSDT6J?utm_campaign=pbw_free"
        "&utm_medium=referral&utm_source=pbweb")


def test_parse_scene_list():
    scenes = tb.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 3
    first = scenes[0]
    assert first["title"] == (
        "Stepdad Gets Rewarded for Hiding Easter Eggs for Skinny Stepdaughter")
    assert first["url"].startswith("https://www.tubebdsm.com/out/?l=")
    assert first["image"] == (
        "https://c1.ttcache.com/thumbnail/Tm2NqEvDZDx/288x162/1-T1M.jpg")
    assert first["duration"] == 1390
    assert [p["name"] for p in first["performers"]] == [
        "Tanner Mayes", "Will Steiger"]
    assert first["studio"] == {"name": "FapHouse"}
    assert scenes[2]["title"] == "Bound and Fucked"
    assert "performers" not in scenes[2]


def test_parse_performer():
    performer = tb.parse_performer(
        fixture("pornstar.html"),
        "https://www.tubebdsm.com/pornstar/tanner-mayes")
    assert performer["name"] == "Tanner Mayes"
    assert performer["url"] == (
        "https://www.tubebdsm.com/pornstar/tanner-mayes")
    assert performer["details"].startswith("Free streaming Tanner Mayes")


def test_fetch_scene_matches_decoded_target(monkeypatch):
    cards = tb.parse_scene_list(fixture("search.html"))
    monkeypatch.setattr(tb, "_target_title", lambda target: "ignored")
    monkeypatch.setattr(tb, "search_scenes", lambda title, limit=30: cards)
    scene = tb.fetch_scene(OUT_URL)
    assert scene["title"].startswith("Stepdad Gets Rewarded")
    assert scene["url"].startswith("https://www.tubebdsm.com/out/?l=")
    assert tb.decode_out_url(scene["url"]).startswith("https://fhgte.com/videos/NSDT6J")


def test_clean_title_removes_downloader_noise():
    assert tb.clean_title(
        "Bound and Fucked - TubeBDSM.com - XXX Videos.mp4"
    ) == "Bound and Fucked"


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Bound and Fucked 2"},
        {"title": "Bound and Fucked"},
    ]
    assert tb.pick_best(items, "Bound and Fucked") is items[1]
