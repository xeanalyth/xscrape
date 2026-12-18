import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "punishworld_scraper.py"
SPEC = importlib.util.spec_from_file_location("punishworld_scraper", SCRAPER)
pw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pw)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://punishworld.com/"
    "117496-sexy-amateur-bts-fitness-milf-riding-big-dick/"
)
ACTOR_URL = "https://punishworld.com/actor/56221-penny-barber/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = pw.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Sexy Amateur Bts Fitness Milf Riding Big Dick"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-10-10"
    assert scene["image"] == (
        "https://punishworld.com/storage/2022/04/"
        "hot-amateur-bts-fitness-milf-riding-big-cock.jpg")
    assert scene["duration"] == 209
    assert scene["details"] == (
        "Sexy Amateur Bts Fitness Milf Riding Big Dick "
        "– with Funny, Homemade, Mature")
    assert [p["name"] for p in scene["performers"]] == [
        "Penny Barber", "Van Wylde"]
    assert [t["name"] for t in scene["tags"]] == [
        "amateur", "homemade", "mature", "cowgirl", "funny"]


def test_parse_scene_list():
    scenes = pw.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 20
    assert scenes[0]["title"] == "Cunt Busters"
    assert scenes[0]["url"] == "https://punishworld.com/25602-cunt-busters/"
    assert scenes[0]["duration"] == 360
    assert scenes[1]["title"] == (
        "Brutal whipping and slashing for this submissive lady")
    assert scenes[1]["duration"] == 2340


def test_parse_performer():
    performer = pw.parse_performer(fixture("actor.html"), ACTOR_URL)

    assert performer["name"] == "Penny Barber"
    assert performer["url"] == ACTOR_URL
    assert performer["image"] == (
        "https://punishworld.com/storage/2023/08/"
        "chosen-wives-for-freeuse-family.jpg")
    assert performer["details"].startswith("Penny Barber hardcore porn videos")


def test_actor_entries_from_actor_index():
    entries = pw._actor_entries(fixture("actors.html"))
    assert {"name": "Sara Jay",
            "url": "https://punishworld.com/actor/7700-sara-jay/"} in entries


def test_clean_title_removes_downloader_noise():
    assert pw.clean_title(
        "Sexy Amateur Bts Fitness Milf Riding Big Dick - Punishworld.com "
        "- XXX Videos.mp4"
    ) == "Sexy Amateur Bts Fitness Milf Riding Big Dick"


def test_clean_description_strips_site_template():
    assert pw.clean_description(
        "This one’s hot: Best ass whipping ever! – Whipping, bdsm, fetish "
        "action – click punishworld.com."
    ) == "Best ass whipping ever! – Whipping, bdsm, fetish action"
    assert pw.clean_description(
        "Private tape: Spanking Whipping. Uncensored Spanking, Whipping, "
        "punishment. On punishworld.com."
    ) == "Spanking Whipping. Uncensored Spanking, Whipping, punishment."
    assert pw.clean_description(
        "The wait is over: Extreme Orgasm for Y. Teen Mad Rough anal Orgasm "
        "Threesome Blowjob Facial – tags: Brutal, Anal, Facial – hosted by "
        "punishworld.com."
    ) == (
        "Extreme Orgasm for Y. Teen Mad Rough anal Orgasm Threesome Blowjob "
        "Facial – tags: Brutal, Anal, Facial")


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Sexy Amateur Bts Fitness Milf Riding Big Dick 2"},
        {"title": "Sexy Amateur Bts Fitness Milf Riding Big Dick"},
    ]
    assert pw.pick_best(
        items, "Sexy Amateur Bts Fitness Milf Riding Big Dick") is items[1]


def test_fetch_scene_resolves_embed_url(monkeypatch):
    embed_url = "https://punishworld.com/embed/117496"
    scene_html = fixture("scene.html")
    embed_html = fixture("embed.html")

    def fake_http_text(url, proxy=None):
        if url == embed_url:
            return embed_html
        assert url == SCENE_URL
        return scene_html

    monkeypatch.setattr(pw, "http_text", fake_http_text)
    scene = pw.fetch_scene(embed_url)
    assert scene["url"] == SCENE_URL
    assert scene["title"] == "Sexy Amateur Bts Fitness Milf Riding Big Dick"


def test_fetch_scene_rejects_foreign_url():
    with pytest.raises(pw.ScraperError):
        pw.fetch_scene("https://example.com/123-video/")
