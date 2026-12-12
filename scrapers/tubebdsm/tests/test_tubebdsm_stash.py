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
    monkeypatch.setattr(tb, "http_text", lambda url, proxy=None: "")
    monkeypatch.setattr(tb, "search_scenes", lambda title, limit=30: cards)
    scene = tb.fetch_scene(OUT_URL)
    assert scene["title"].startswith("Stepdad Gets Rewarded")
    assert scene["url"].startswith("https://www.tubebdsm.com/out/?l=")
    assert tb.decode_out_url(scene["url"]).startswith("https://fhgte.com/videos/NSDT6J")


TARGET = "https://www.pornwhite.com/videos/123456/example-scene/"


def test_parse_destination_page_pornwhite():
    scene = tb.parse_destination_page(
        fixture("destination_pornwhite.html"), TARGET)
    assert scene["title"] == (
        "Brooke wants Sean to teach her a lesson with his huge cock")
    assert scene["details"].startswith("Sean is getting paid")
    assert scene["date"] == "2017-11-08"
    assert scene["duration"] == 721
    assert scene["image"].endswith("/preview.jpg")
    assert scene["studio"] == {"name": "Pornwhite"}
    assert "Teen (18+)" in [tag["name"] for tag in scene["tags"]]
    assert "performers" not in scene


def test_parse_destination_page_schema_actor_and_keywords():
    scene = tb.parse_destination_page(
        fixture("destination_schema.html"), "https://example.test/videos/1/")
    assert scene["title"] == "Example Scene"
    assert scene["date"] == "2020-01-02"
    assert scene["duration"] == 600
    assert scene["studio"] == {"name": "Example Studio"}
    assert [p["name"] for p in scene["performers"]] == [
        "Ada Lovelace", "Grace Hopper"]
    assert [t["name"] for t in scene["tags"]] == [
        "Anal", "Big Dick", "Blowjob"]


def _fake_decode(value):
    text = str(value)
    if text.endswith("l=wrong") or text.endswith("l=other"):
        return "https://other.example/videos/1/"
    return TARGET


def test_fetch_scene_ignores_unrelated_card(monkeypatch):
    monkeypatch.setattr(tb, "decode_out_url", _fake_decode)
    monkeypatch.setattr(
        tb, "http_text",
        lambda url, proxy=None: fixture("destination_pornwhite.html"))
    monkeypatch.setattr(tb, "search_scenes", lambda title, limit=20: [
        {"title": "Stress Test",
         "url": "https://www.tubebdsm.com/out/?l=wrong"},
    ])
    scene = tb.fetch_scene("https://www.tubebdsm.com/out/?l=fake")
    assert scene["title"].startswith("Brooke wants Sean")
    assert scene["url"].endswith("l=fake")
    assert scene["details"].startswith("Sean is getting paid")


def test_fetch_scene_merges_exact_card(monkeypatch):
    monkeypatch.setattr(tb, "decode_out_url", _fake_decode)
    monkeypatch.setattr(
        tb, "http_text",
        lambda url, proxy=None: fixture("destination_pornwhite.html"))
    monkeypatch.setattr(tb, "search_scenes", lambda title, limit=20: [
        {"title": "Stress Test",
         "url": "https://www.tubebdsm.com/out/?l=other"},
        {"title": "Brooke wants Sean to teach her a lesson with his huge cock",
         "url": "https://www.tubebdsm.com/out/?l=exact",
         "image": "https://c1.ttcache.com/thumb/1.jpg",
         "duration": 900,
         "performers": [{"name": "Brooke Haze"}, {"name": "Sean Lawless"}],
         "studio": {"name": "Pornwhite"}},
    ])
    scene = tb.fetch_scene("https://www.tubebdsm.com/out/?l=fake")
    assert scene["title"].startswith("Brooke wants Sean")
    assert scene["image"] == "https://c1.ttcache.com/thumb/1.jpg"
    assert scene["duration"] == 900
    assert [p["name"] for p in scene["performers"]] == [
        "Brooke Haze", "Sean Lawless"]
    assert scene["details"].startswith("Sean is getting paid")
    assert scene["date"] == "2017-11-08"
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert "Teen (18+)" in tag_names
    assert "Brooke Haze" not in tag_names


def test_fetch_scene_accepts_direct_destination_url(monkeypatch):
    monkeypatch.setattr(
        tb, "http_text",
        lambda url, proxy=None: fixture("destination_pornwhite.html"))
    monkeypatch.setattr(tb, "search_scenes", lambda title, limit=20: [])
    scene = tb.fetch_scene(TARGET)
    assert scene["url"] == TARGET
    assert scene["title"].startswith("Brooke wants Sean")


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
