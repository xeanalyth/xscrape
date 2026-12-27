import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fuxxx_scraper as fx  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in fx.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(fx, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert fx._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert fx._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("FUXXX_PROXY", "socks5h://user:pass@proxy:1080")
    assert fx._proxy() == "socks5h://user:pass@proxy:1080"


def test_all_proxy_fallback(monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "socks5h://proxy:1080")
    assert fx._proxy() == "socks5h://proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(fx, "_proxy_override", "socks5h://cli:1080")
    assert fx._proxy() == "socks5h://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        fx.urllib.request, "proxy_bypass", lambda host: host == "fuxxx.com"
    )
    monkeypatch.setattr(fx, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://fuxxx.com/api/json/video/x.json") == {"proxy": None}


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(fx, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://fuxxx.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_proxy_used_when_not_bypassed(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://fuxxx.com/api/json/video/x.json") == {
        "proxy": "http://proxy:8080"
    }


def test_video_id_from_url_id_and_embed():
    assert fx.video_id_from("https://fuxxx.com/videos/2130394/what-a-woman-alisa-i/") == 2130394
    assert fx.video_id_from("https://fuxxx.com/embed/2130394") == 2130394
    assert fx.video_id_from("2130394") == 2130394


def test_video_id_from_invalid_value():
    with pytest.raises(fx.ScraperError):
        fx.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_full_video():
    video = load("video.json")["video"]
    fragment = fx.scene_fragment(video)

    assert fragment["title"] == "What A Woman - Alisa I"
    assert fragment["date"] == "2026-11-29"
    assert fragment["url"] == "https://fuxxx.com/videos/2130394/what-a-woman-alisa-i/"
    assert fragment["studio"] == {
        "name": "FEMJOY",
        "url": "https://fuxxx.com/channel/femjoy/",
    }
    assert fragment["performers"] == [{"name": "Alisa I"}]
    assert "boobs" in [tag["name"] for tag in fragment["tags"]]
    assert fragment["image"].startswith("https://fux-i.fu-cdn.com/")


def test_scene_fragment_skips_get_full_video_studio():
    video = {
        "video_id": "2129780",
        "title": "Cheer Team",
        "dir": "cheer-team",
        "post_date": "2026-11-29 00:00:00",
        "channel": {"title": "GET FULL VIDEO", "dir": "full-premium-video"},
        "models": {},
        "tags": {},
        "thumb": "https://example.test/thumb.jpg",
    }

    fragment = fx.scene_fragment(video)

    assert "studio" not in fragment


def test_scene_fragment_uses_categories_when_tags_are_empty():
    video = {
        "video_id": "1017821",
        "title": "Wild New Year college orgy, part 4",
        "dir": "wild-new-year-college-orgy-part-4",
        "post_date": "2024-11-14 00:06:18",
        "tags": None,
        "categories": {
            "1598": {"title": "Blonde", "dir": "blonde"},
            "1585": {"title": "Brunette", "dir": "brunette"},
            "1417": {"title": "Lesbian", "dir": "lesbian"},
        },
        "models": {},
        "channel": {"title": "WTF Pass", "dir": "wtf-pass"},
        "thumb": "https://example.test/thumb.jpg",
    }

    fragment = fx.scene_fragment(video)

    assert fragment["tags"] == [
        {"name": "Blonde"},
        {"name": "Brunette"},
        {"name": "Lesbian"},
    ]


def test_scene_fragment_merges_tags_and_categories_without_case_duplicates():
    video = {
        "video_id": "2130394",
        "title": "What A Woman - Alisa I",
        "dir": "what-a-woman-alisa-i",
        "tags": {"11044": {"title": "boobs", "dir": "boobs"}},
        "categories": {
            "1854": {"title": "Boobs", "dir": "boobs"},
            "1598": {"title": "Blonde", "dir": "blonde"},
        },
        "models": {},
    }

    fragment = fx.scene_fragment(video)

    assert fragment["tags"] == [{"name": "boobs"}, {"name": "Blonde"}]


def test_scene_fragment_skips_ignored_studio_dir():
    video = {
        "video_id": "1",
        "title": "Example",
        "dir": "example",
        "channel": {"title": "Example Studio", "dir": "full-premium-video"},
        "models": {},
        "tags": {},
        "thumbsrc": "https://example.test/thumb.jpg",
    }

    fragment = fx.scene_fragment(video)

    assert "studio" not in fragment


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = fx.scene_fragment(video)

    assert fragment["title"] == "Cherry Kiss In Secretarys Academy"
    assert fragment["url"] == (
        "https://fuxxx.com/videos/2129963/cherry-kiss-in-secretarys-academy/"
    )
    assert fragment["studio"]["name"] == "Thagson"
    assert fragment["performers"] == [{"name": "Cherry Kiss"}]
    assert {"name": "face fuck"} in fragment["tags"]
    assert fragment["date"] == "2026-11-29"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("What A Woman - Alisa I - Fuxxx.com - XXX Videos", "What A Woman - Alisa I"),
        ("Fuxxx.com - What A Woman - Alisa I", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I (Fuxxx com)", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I [Fuxxx]", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I XXX Videos", "What A Woman - Alisa I"),
        ("Fuxxxed Up", "Fuxxxed Up"),
        ("What A Woman - Alisa I", "What A Woman - Alisa I"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert fx.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = {
        "title": "What A Woman - Alisa I",
        "video_id": "2130394",
        "dir": "what-a-woman-alisa-i",
    }
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(fx, "search_videos", fake_search)

    fx.scene_for_title("What A Woman - Alisa I - Fuxxx.com - XXX Videos.mp4")

    assert seen["title"] == "What A Woman - Alisa I"


def test_normalize_title_ignores_case_punctuation_and_extension():
    assert fx.normalize_title("What A Woman - Alisa I") == "what a woman alisa i"
    assert fx.normalize_title("What A Woman - Alisa I.mp4") == "what a woman alisa i mp4"
    assert fx.normalize_title("  ROCK & ROLL  ") == "rock and roll"


def test_search_matching_falls_back_to_shorter_query(monkeypatch):
    long_title = (
        "To Step Sis Do You Have A Hole In Your Pants? Your Vagina Is "
        "Sticking Out! With Lily Cherry, Chloe C")
    expected = (
        "To Step Sis Do You Have A Hole In Your Pants? Your Vagina Is "
        "Sticking Out! With Lily Cherry, Chloe Cherry And Lily Rader")
    calls = []

    def fake_search(query, limit=20):
        calls.append(query)
        if "lily cherry" not in query.casefold():
            return [{"title": expected, "url": "https://fuxxx.com/video/x/"}]
        return []

    monkeypatch.setattr(fx, "search_videos", fake_search)
    results = fx.search_matching(long_title)
    assert results and results[0]["title"] == expected
    assert "lily cherry" in calls[0].casefold()
    assert any("lily cherry" not in call.casefold() for call in calls)


def test_title_matching_rejects_unrelated_hits():
    assert not fx.title_matches("Rough Love Spunk Mouth", "To Step Sis")
    assert fx.title_matches(
        "To Step Sis Do You Have A Hole In Your Pants? Your Vagina Is Sticking Out!",
        "To Step Sis Do You Have A Hole In Your Pants")


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "What A Woman"},
        {"title": "What A Woman - Alisa I"},
        {"title": "What A Woman - Alisa II"},
    ]
    assert fx.pick_best(videos, "what a woman - alisa i")["title"] == "What A Woman - Alisa I"


def test_title_search_returns_exact_fragment(monkeypatch):
    videos = [
        {"title": "What A Woman", "video_id": "1", "dir": "what-a-woman"},
        {
            "title": "What A Woman - Alisa I",
            "video_id": "2130394",
            "dir": "what-a-woman-alisa-i",
            "post_date": "2026-11-29 18:40:00",
            "models": "Alisa I",
            "tags": "solo",
            "scr": "https://example.test/thumb.webp",
            "content_source_name": "FEMJOY",
            "content_source_dir": "femjoy",
        },
    ]
    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: videos)

    fragment = fx.scene_for_title("What A Woman - Alisa I.mp4")

    assert fragment is not None
    assert fragment["title"] == "What A Woman - Alisa I"
    assert fragment["performers"] == [{"name": "Alisa I"}]


def test_title_search_without_results_returns_none(monkeypatch):
    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: [])
    assert fx.scene_for_title("Nothing At All") is None


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(fx, "fetch_video", lambda url: video)

    fragment = fx.stash_action("sceneByURL", {"url": "https://fuxxx.com/videos/2130394/"})

    assert fragment["title"] == "What A Woman - Alisa I"


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = {
        "title": "What A Woman - Alisa I",
        "video_id": "2130394",
        "dir": "what-a-woman-alisa-i",
        "post_date": "2026-11-29 18:40:00",
        "models": "Alisa I",
        "tags": "solo",
    }
    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: [video])

    fragment = fx.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/What A Woman - Alisa I.mp4"}]},
    )

    assert fragment["title"] == "What A Woman - Alisa I"


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = fx.performer_fragment(model)

    assert fragment["name"] == "Cherry Kiss"
    assert fragment["url"] == "https://fuxxx.com/model/cherry-kiss_15715/"
    assert fragment["birthdate"] == "1993-12-31"
    assert fragment["country"] == "RS"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["height"] == "172"
    assert fragment["weight"] == "54"
    assert fragment["aliases"].startswith("Chary Kiss")
    assert fragment["image"].startswith("https://fux-i.fu-cdn.com/")


def test_model_dir_from_url_and_dir():
    assert fx.model_dir_from("https://fuxxx.com/model/cherry-kiss_15715/") == "cherry-kiss_15715"
    assert fx.model_dir_from("cherry-kiss_15715") == "cherry-kiss_15715"


def test_model_dir_from_invalid_value():
    with pytest.raises(fx.ScraperError):
        fx.model_dir_from("https://fuxxx.com/videos/2130394/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(fx, "fetch_model", lambda value: model)

    fragment = fx.stash_action(
        "performerByFragment",
        {"url": "https://fuxxx.com/model/cherry-kiss_15715/"},
    )

    assert fragment["name"] == "Cherry Kiss"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        fx,
        "search_models",
        lambda name: [{"title": "Cherry Kiss", "dir": "cherry-kiss_15715"}],
    )
    monkeypatch.setattr(fx, "fetch_model", lambda value: model)

    fragment = fx.stash_action("performerByFragment", {"name": "cherry kiss"})

    assert fragment["name"] == "Cherry Kiss"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        fx,
        "search_models",
        lambda name: [{"title": "Cherry Kiss", "dir": "cherry-kiss_15715"}],
    )

    results = fx.stash_action("performerByName", {"name": "cherry"})

    assert results == [
        {"name": "Cherry Kiss", "url": "https://fuxxx.com/model/cherry-kiss_15715/"}
    ]
