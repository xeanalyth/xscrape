import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import keporn_scraper as ip  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in ip.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ip, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert ip._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert ip._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("KEPORN_PROXY", "socks5h://user:pass@proxy:1080")
    assert ip._proxy() == "socks5h://user:pass@proxy:1080"


def test_all_proxy_fallback(monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "socks5h://proxy:1080")
    assert ip._proxy() == "socks5h://proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(ip, "_proxy_override", "socks5h://cli:1080")
    assert ip._proxy() == "socks5h://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        ip.urllib.request, "proxy_bypass", lambda host: host == "keporn.com"
    )
    monkeypatch.setattr(ip, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert ip.http_json("https://keporn.com/api/json/video/x.json") == {"proxy": None}


def test_video_id_from_url_id_and_embed():
    assert ip.video_id_from("https://keporn.com/videos/191530/i-wont-tell-abella-danger/") == 191530
    assert ip.video_id_from("https://keporn.com/embed/191530") == 191530
    assert ip.video_id_from("191530") == 191530


def test_video_id_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_full_video():
    video = load("video.json")["video"]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == 'I Wont Tell - Abella Danger'
    assert fragment["date"] == "2025-11-25"
    assert fragment["url"] == "https://keporn.com/videos/191530/i-wont-tell-abella-danger/"
    assert fragment["duration"] == 480
    assert fragment["studio"] == {
        "name": 'Abella Danger',
        "url": "https://keporn.com/channel/abella-danger/",
    }
    assert [p["name"] for p in fragment["performers"]] == ['Abella Danger']
    tags = [tag["name"] for tag in fragment["tags"]]
    assert "Brunette" in tags
    assert fragment["image"].startswith("https://kep-i.fu-cdn.com/")


def test_scene_fragment_skips_placeholder_studio():
    video = {
        "video_id": "1",
        "title": "Example",
        "dir": "example",
        "channel": {"title": "FULL VIDEO", "dir": "bdsm-premium-videos"},
        "models": {},
        "categories": {},
    }

    fragment = ip.scene_fragment(video)

    assert "studio" not in fragment


def test_scene_fragment_uses_channel_studio():
    video = {
        "video_id": "1",
        "title": "Example",
        "dir": "example",
        "channel": {"title": "Example Studio", "dir": "example-studio"},
        "models": {},
        "categories": {},
    }

    fragment = ip.scene_fragment(video)

    assert fragment["studio"] == {
        "name": "Example Studio",
        "url": "https://keporn.com/channel/example-studio/",
    }


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == 'Delicious And Lesbian Rimming Dirt - Karlee Grey, Abella Karlee And Abella Dangers'
    assert fragment["url"].startswith("https://keporn.com/videos/193791/")
    assert fragment["performers"][0]["name"] == 'Abella Dangers'
    assert {"name": "Body Hair Fetish"} in fragment["tags"]
    assert fragment["date"] == "2025-11-24"
    assert fragment["image"].startswith("https://kep-i.fu-cdn.com/")


def test_scene_fragment_combines_categories_and_tags():
    video = {
        "video_id": "2",
        "title": "Example",
        "dir": "example",
        "categories": {"1": {"title": "MILF"}},
        "tags": {"2": {"title": "big tits"}, "3": {"title": "MILF"}},
        "models": {},
    }

    fragment = ip.scene_fragment(video)

    assert fragment["tags"] == [{"name": "MILF"}, {"name": "big tits"}]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Watch Comely And Porn - keporn.com - XXX Videos", "Watch Comely And Porn"),
        ("keporn.com - Watch Comely And Porn", "Watch Comely And Porn"),
        ("Watch Comely And Porn (keporn.com)", "Watch Comely And Porn"),
        ("Watch Comely And Porn [191530]", "Watch Comely And Porn"),
        ("Watch Comely And Porn XXX Videos", "Watch Comely And Porn"),
        ("Watch Comely And Porn", "Watch Comely And Porn"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert ip.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = {"title": "Watch Comely And Porn", "video_id": "1", "dir": "x"}
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(ip, "search_videos", fake_search)

    ip.scene_for_title("Watch Comely And Porn - keporn.com - XXX Videos.mp4")

    assert seen["title"] == "Watch Comely And Porn"


def test_normalize_title_ignores_case_punctuation_and_extension():
    assert ip.normalize_title("Watch Comely And Porn") == "watch comely and porn"
    assert ip.normalize_title("Watch Comely And Porn.mp4") == (
        "watch comely and porn mp4"
    )
    assert ip.normalize_title("  ROCK & ROLL  ") == "rock and roll"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "Watch Comely"},
        {"title": "Watch Comely And Porn"},
        {"title": "Watch Comely And Porn II"},
    ]
    assert ip.pick_best(videos, "watch comely and porn")["title"] == (
        "Watch Comely And Porn"
    )


def test_filename_video_id():
    assert ip.filename_video_id("Watch Comely And Porn [191530].mp4") == 191530
    assert ip.filename_video_id("191530_Watch Comely And Porn.mp4") == 191530
    assert ip.filename_video_id("keporn 191530 - Watch Comely.mp4") == 191530
    assert ip.filename_video_id("Watch Comely And Porn.mp4") is None


def test_scene_for_filename_prefers_embedded_id(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.scene_for_filename("Whatever [191530].mp4")

    assert fragment["url"].startswith("https://keporn.com/videos/191530/")


def test_title_search_returns_exact_fragment(monkeypatch):
    videos = [
        {"title": "Watch Comely", "video_id": "1", "dir": "watch-comely"},
        {
            "title": "Watch Comely And Porn",
            "video_id": "191530",
            "dir": "watch-comely-and-porn",
            "post_date": "2025-11-25 12:00:00",
            "models": "Abella Danger",
            "categories": "MILF,POV",
            "scr": "https://example.test/thumb.jpg",
        },
    ]
    monkeypatch.setattr(ip, "search_videos", lambda title, limit=20: videos)

    fragment = ip.scene_for_title("Watch Comely And Porn.mp4")

    assert fragment is not None
    assert fragment["title"] == "Watch Comely And Porn"
    assert fragment["performers"] == [{"name": "Abella Danger"}]


def test_title_search_without_results_returns_none(monkeypatch):
    monkeypatch.setattr(ip, "search_videos", lambda title, limit=20: [])
    assert ip.scene_for_title("Nothing At All") is None


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda url: video)

    fragment = ip.stash_action("sceneByURL", {"url": "https://keporn.com/videos/191530/i-wont-tell-abella-danger/"})

    assert fragment["title"] == 'I Wont Tell - Abella Danger'


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Whatever [191530].mp4"}]},
    )

    assert fragment["url"].startswith("https://keporn.com/videos/191530")


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = ip.performer_fragment(model)

    assert fragment["name"] == "Abella Danger"
    assert fragment["url"] == "https://keporn.com/model/abella-danger_16336/"
    assert fragment["birthdate"] == "1995-11-19"
    assert fragment["country"] == "US"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["gender"] == "Female"
    assert fragment["hair_color"] == "Brown"
    assert fragment["eye_color"] == "Hazel"
    assert "height" not in fragment
    assert fragment["weight"] == "59"
    assert fragment["aliases"].startswith('Amira Day')
    assert fragment["image"].startswith("https://kep-i.fu-cdn.com/")


def test_performer_fragment_maps_body_art_flags():
    model = {
        "title": "Example",
        "dir": "example",
        "tattoo": 1,
        "piercing": 0,
        "tattoo_description": "",
        "piercing_description": "",
    }

    fragment = ip.performer_fragment(model)

    assert fragment["tattoos"] == "Yes"
    assert "piercings" not in fragment


def test_model_dir_from_url_and_dir():
    assert ip.model_dir_from("https://keporn.com/model/abella-danger_16336/") == "abella-danger_16336"
    assert ip.model_dir_from("abella-danger_16336") == "abella-danger_16336"


def test_model_dir_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.model_dir_from("https://keporn.com/videos/191530/i-wont-tell-abella-danger/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action("performerByFragment", {"url": "https://keporn.com/model/abella-danger_16336/"})

    assert fragment["name"] == "Abella Danger"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Abella Danger", "dir": "abella-danger_16336"}],
    )
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action("performerByFragment", {"name": "Abella Danger"})

    assert fragment["name"] == "Abella Danger"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Abella Danger", "dir": "abella-danger_16336"}],
    )

    results = ip.stash_action("performerByName", {"name": "Abella Danger"})

    assert results == [
        {
            "name": "Abella Danger",
            "url": "https://keporn.com/model/abella-danger_16336/",
        }
    ]
