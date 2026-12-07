import datetime as dt
import importlib.util
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "qorno_scraper.py"
SPEC = importlib.util.spec_from_file_location("qorno_scraper", SCRAPER)
qorno = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qorno)

FIXTURES = Path(__file__).parent / "fixtures"
SEARCH_HTML = (FIXTURES / "scene_search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
TARGET_HTML = (FIXTURES / "target_scene.html").read_text(encoding="utf-8")
AGE_HTML = (FIXTURES / "age_verification.html").read_text(encoding="utf-8")

SEARCH_URL = "https://www.qorno.com/category/interracial"
PERFORMER_URL = "https://www.qorno.com/pornstar/brandi-love"
TARGET_URL = (
    "https://bigbigtits.com/video/737224/"
    "blonde-babe-kelly-wells-gets-her-tight-ass-stretched-by-a-bbc-in-"
    "doggystyle-anal/"
)
NOW = dt.datetime(2026, 12, 3, 12, 0, tzinfo=dt.timezone.utc)


def _first_out_url(html_text):
    return qorno._absolute(
        qorno.html.unescape(re.search(r'href="(/out/\?l=[^"]+)"', html_text).group(1))
    )


def test_parse_scene_list():
    scenes = qorno.parse_scene_list(SEARCH_HTML, now=NOW)

    assert len(scenes) == 3
    first = scenes[0]
    assert first["title"] == (
        "Dante Diggz Invited Me to His House to Rail My Tight Pussy "
        "for the First Time"
    )
    assert first["url"].startswith("https://www.qorno.com/out/?l=")
    assert first["image"] == (
        "https://c4.ttcache.com/thumbnail/Rmh5qmy2aJ6/288x162/hq.2.webp")
    assert first["duration"] == 1047
    assert first["date"] == "2025-12-03"
    assert first["studio"] == {
        "name": "XHamster",
        "url": "https://www.qorno.com/source/xhamster",
    }
    assert first["performers"] == [{"name": "Dante Diggz"}]

    second = scenes[1]
    assert second["duration"] == 2188
    assert [p["name"] for p in second["performers"]] == [
        "Marie Luv", "Marie Mccray"]

    third = scenes[2]
    assert third["studio"]["name"] == "Eporner"
    assert third["date"] == "2026-02-06"


def test_parse_scene_list_limit():
    scenes = qorno.parse_scene_list(SEARCH_HTML, now=NOW, limit=1)
    assert len(scenes) == 1


def test_decode_out_target():
    url = _first_out_url(PERFORMER_HTML)
    assert qorno.decode_out_target(url) == (
        "https://around.xxx/videos/1156482/"
        "brandi-love-interracial-porn?aff=10"
    )
    assert qorno.decode_out_target("https://www.qorno.com/pornstar/x") is None
    assert qorno.decode_out_target("https://www.qorno.com/out/?l=not-base64") is None


def test_parse_performer():
    performer = qorno.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Brandi Love",
        "url": PERFORMER_URL,
    }


def test_parse_performer_rejects_non_performer_page():
    with pytest.raises(qorno.ScraperError):
        qorno.parse_performer(SEARCH_HTML, SEARCH_URL)


def test_age_gate_detection():
    with pytest.raises(qorno.AgeVerificationError):
        qorno.parse_scene_list(AGE_HTML)
    with pytest.raises(qorno.AgeVerificationError):
        qorno.parse_performer(AGE_HTML, PERFORMER_URL)


def test_relative_date_parser():
    assert qorno._parse_relative_date("1 year ago", now=NOW) == "2025-12-03"
    assert qorno._parse_relative_date("5 days ago", now=NOW) == "2026-11-28"
    assert qorno._parse_relative_date("3 weeks ago", now=NOW) == "2026-11-12"
    assert qorno._parse_relative_date("2 hours ago", now=NOW) == "2026-12-03"
    assert qorno._parse_relative_date("2021-10-15", now=NOW) == "2021-10-15"


def test_duration_parser():
    assert qorno._parse_duration("17:27") == 1047
    assert qorno._parse_duration("1:02:03") == 3723
    assert qorno._parse_duration("PT10M31S") == 631
    assert qorno._parse_duration("") is None


def test_performer_url_from():
    assert qorno.performer_url_from("Brandi Love") == (
        "https://www.qorno.com/pornstar/brandi-love/")
    assert qorno.performer_url_from(PERFORMER_URL) == (
        "https://www.qorno.com/pornstar/brandi-love/")
    with pytest.raises(qorno.ScraperError):
        qorno.performer_url_from("https://example.com/pornstar/x")


def test_pick_best_scene():
    scenes = qorno.parse_scene_list(SEARCH_HTML, now=NOW)
    best = qorno.pick_best_scene(
        scenes, "Dante Diggz Invited Me to His House to Rail My Tight Pussy "
                "for the First Time")
    assert best is scenes[0]
    assert qorno.pick_best_scene([], "anything") is None


def test_target_scene_metadata():
    scene = qorno._parse_target_scene(
        TARGET_HTML, TARGET_URL, requested_url=_first_out_url(PERFORMER_HTML))

    assert scene["title"] == (
        "Blonde babe Kelly Wells gets her tight ass stretched by a BBC "
        "in doggystyle anal")
    assert scene["details"].startswith("Kelly Wells, a stunning blonde")
    assert scene["date"] == "2026-12-02"
    assert scene["duration"] == 631
    assert scene["image"] == (
        "https://cdnstatic.fapnfuck.com/media/0c41ed3398/poster-1280.webp?v=1")
    assert scene["studio"] == {"name": "bigbigtits"}
    assert scene["url"].startswith("https://www.qorno.com/out/?l=")
    assert {"name": "Big Tits"} in scene["tags"]
    assert {"name": "interracial"} in scene["tags"]


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (TARGET_HTML, TARGET_URL))
    out_url = _first_out_url(PERFORMER_HTML)

    scene = qorno.stash_action("sceneByURL", {"url": out_url})

    assert scene["title"].startswith("Blonde babe Kelly Wells")
    assert scene["url"] == out_url
    assert scene["duration"] == 631


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (SEARCH_HTML, SEARCH_URL))

    scenes = qorno.stash_action("sceneByName", {"name": "interracial"})

    assert len(scenes) == 3
    assert scenes[0]["url"].startswith("https://www.qorno.com/out/?l=")


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (PERFORMER_HTML, PERFORMER_URL))

    performer = qorno.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Brandi Love"
    assert performer["url"] == PERFORMER_URL


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (PERFORMER_HTML, PERFORMER_URL))

    performers = qorno.stash_action(
        "performerByName", {"name": "Brandi Love"})

    assert len(performers) == 1
    assert performers[0]["name"] == "Brandi Love"


def test_stash_scene_by_fragment_uses_url(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (TARGET_HTML, TARGET_URL))
    out_url = _first_out_url(PERFORMER_HTML)

    scene = qorno.stash_action(
        "sceneByFragment",
        {"url": out_url, "title": "ignored when the URL resolves"},
    )

    assert scene["title"].startswith("Blonde babe Kelly Wells")


def test_stash_scene_by_fragment_ignores_listing_url(monkeypatch):
    monkeypatch.setattr(
        qorno, "http_get", lambda url, proxy=None: (SEARCH_HTML, SEARCH_URL))

    scene = qorno.stash_action(
        "sceneByFragment",
        {
            "url": "https://www.qorno.com/pornstar/brandi-love",
            "title": "Interracial",
        },
    )

    assert scene["title"].startswith("Dante Diggz")
    assert scene["url"].startswith("https://www.qorno.com/out/?l=")


def test_age_gate_error_message():
    assert "server-side" in qorno.AGE_GATE_MESSAGE
    assert "cookie" in qorno.AGE_GATE_MESSAGE
    assert "QORNO_PROXY" in qorno.AGE_GATE_MESSAGE


def test_proxy_normalization():
    assert qorno._normalize_proxy("socks5://host:1080") == (
        "socks5h://host:1080")
    assert qorno._normalize_proxy("socks4://host:1080") == (
        "socks4a://host:1080")
    assert qorno._normalize_proxy("http://host:8080") == "http://host:8080"
