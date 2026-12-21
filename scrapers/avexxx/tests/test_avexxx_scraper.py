"""Tests for the avexxx.com gtube-layout scraper."""

import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "avexxx_scraper.py"
SPEC = importlib.util.spec_from_file_location("avexxx_scraper", SCRAPER)
ave = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ave)

FIXTURES = Path(__file__).parent / "fixtures"
NOW = dt.datetime(2026, 12, 21, 12, 0, tzinfo=dt.timezone.utc)
SCENE_URL = (
    "https://avexxx.com/watch/"
    "her-place-after-the-club-big-tits-ride-my-face-glasses-on_61724"
)
MEMBER_URL = "https://avexxx.com/members/83977"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(ave, "_now", lambda: NOW)


def test_parse_scene():
    scene = ave.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Her place after the club big tits ride my face glasses on")
    assert scene["url"] == SCENE_URL
    assert scene["image"].startswith("https://cdn.avexxx.com/vod/")
    assert scene["date"] == "2026-07-24"
    names = {tag["name"] for tag in scene["tags"]}
    assert {"Big Ass", "HD Porn", "Big Tits", "POV", "glasses", "hot sex"} <= names
    assert scene["performers"] == [{
        "name": "mar_i_j",
        "url": MEMBER_URL,
    }]


def test_tags_are_deduplicated_case_insensitively():
    html_text = fixture("scene.html")
    scene = ave.parse_scene(html_text, SCENE_URL)
    folded = [tag["name"].casefold() for tag in scene["tags"]]

    assert len(folded) == len(set(folded))


def test_parse_scene_list():
    scenes = ave.parse_scene_list(fixture("search.html"), limit=5)

    assert scenes[0]["title"] == (
        "Her place after the club big tits ride my face glasses on")
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["image"].startswith("https://cdn.avexxx.com/vod/")
    assert len(scenes) == 2


def test_parse_performer():
    performer = ave.parse_performer(fixture("member.html"), MEMBER_URL)

    assert performer == {"name": "mar_i_j", "url": MEMBER_URL}


def test_scene_and_performer_url_patterns():
    assert ave.is_scene_url(SCENE_URL)
    assert not ave.is_scene_url("https://avexxx.com/video/61724/")
    assert not ave.is_scene_url("https://example.com/watch/x_1")
    assert ave.is_performer_url(MEMBER_URL)
    assert not ave.is_performer_url("https://avexxx.com/members/mar_i_j")


def test_relative_date():
    assert ave._relative_date("5 months ago") == "2026-07-24"
    assert ave._relative_date("2 weeks ago") == "2026-12-07"
    assert ave._relative_date("yesterday") == "2026-12-20"
    assert ave._relative_date("unknown") is None


def test_search_uses_search_path(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(ave, "http_text", fake_http_text)

    results = ave.search_scenes(
        "Her place after the club big tits ride my face glasses on")

    assert requested == [
        "https://avexxx.com/search/"
        "Her%20place%20after%20the%20club%20big%20tits%20ride%20my%20face%20glasses%20on"
    ]
    assert results[0]["url"] == SCENE_URL


def test_scene_by_url(monkeypatch):
    monkeypatch.setattr(ave, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = ave.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == (
        "Her place after the club big tits ride my face glasses on")


def test_scene_by_fragment_searches_then_fetches(monkeypatch):
    calls = []

    def fake_http_text(url, proxy=None):
        calls.append(url)
        return fixture("search.html") if "/search/" in url else fixture("scene.html")

    monkeypatch.setattr(ave, "http_text", fake_http_text)

    scene = ave.stash_action(
        "sceneByFragment",
        {"title": "Her place after the club big tits ride my face glasses on"},
    )

    assert calls[0].startswith("https://avexxx.com/search/")
    assert calls[1] == SCENE_URL
    assert scene["url"] == SCENE_URL


def test_performer_by_url(monkeypatch):
    monkeypatch.setattr(ave, "http_text", lambda url, proxy=None: fixture("member.html"))

    performer = ave.stash_action("performerByURL", {"url": MEMBER_URL})

    assert performer == {"name": "mar_i_j", "url": MEMBER_URL}


def test_performer_by_name_is_not_supported():
    with pytest.raises(ave.ScraperError):
        ave.stash_action("performerByName", {"name": "mar_i_j"})


def test_stash_result_renames_url_and_normalises_tags():
    result = ave._stash_result({
        "title": "Scene",
        "url": SCENE_URL,
        "tags": [{"name": "Big Tits"}, {"name": "big tits"}],
    })

    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert len(result["tags"]) == 1


def test_stash_cli_returns_empty_on_error(monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": "https://other.example/watch/x_1"})))

    assert ave.main(["--stash", "sceneByURL"]) == 0
    assert capsys.readouterr().out.strip() == "{}"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(ave, "_proxy_override", None)
    monkeypatch.setenv("AVEXXX_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert ave._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("AVEXXX_PROXY")
    assert ave._proxy() == "http://standard-proxy:3128"
