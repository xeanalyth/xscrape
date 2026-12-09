import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import teen21_scraper as ip  # noqa: E402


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

    monkeypatch.setenv("TEEN21_PROXY", "socks5h://user:pass@proxy:1080")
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
        ip.urllib.request, "proxy_bypass", lambda host: host == "teen21.com"
    )
    monkeypatch.setattr(ip, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert ip.http_json("https://teen21.com/api/json/video/x.json") == {"proxy": None}


def test_video_id_from_url_id_and_embed():
    assert ip.video_id_from("https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/") == 129156
    assert ip.video_id_from("https://teen21.com/embed/129156") == 129156
    assert ip.video_id_from("129156") == 129156


def test_video_id_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_full_video():
    video = load("video.json")["video"]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == 'Estefania Pahe, Amber Rose And Amber Black In Big Tits Black Babe And Hot Spanish Milf Posed'
    assert fragment["date"] == "2025-11-22"
    assert fragment["url"] == "https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/"
    assert fragment["duration"] == 361
    assert fragment["studio"] == {
        "name": 'PlayBoy.tv',
        "url": "https://teen21.com/channel/playboy-tv/",
    }
    assert [p["name"] for p in fragment["performers"]] == ['Amber Black', 'Amber Rose', 'Emilee Ann Miller', 'Estefania Pahe', 'Katie Kush']
    tags = [tag["name"] for tag in fragment["tags"]]
    assert "Big Ass" in tags
    assert fragment["image"].startswith("https://teen21-i.fu-cdn.com/")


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
        "url": "https://teen21.com/channel/example-studio/",
    }


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == 'Estefania Pahe, Amber Rose And Amber Black In Big Tits Black Babe And Hot Spanish Milf Posed'
    assert fragment["url"].startswith("https://teen21.com/videos/129156/")
    assert fragment["performers"][0]["name"] == 'Amber Black'
    assert {"name": "Ass"} in fragment["tags"]
    assert fragment["date"] == "2025-11-22"
    assert fragment["image"].startswith("https://teen21-i.fu-cdn.com/")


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
        ("Watch Comely And Porn - teen21.com - XXX Videos", "Watch Comely And Porn"),
        ("teen21.com - Watch Comely And Porn", "Watch Comely And Porn"),
        ("Watch Comely And Porn (teen21.com)", "Watch Comely And Porn"),
        ("Watch Comely And Porn [129156]", "Watch Comely And Porn"),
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

    ip.scene_for_title("Watch Comely And Porn - teen21.com - XXX Videos.mp4")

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
    assert ip.filename_video_id("Watch Comely And Porn [129156].mp4") == 129156
    assert ip.filename_video_id("129156_Watch Comely And Porn.mp4") == 129156
    assert ip.filename_video_id("teen21 129156 - Watch Comely.mp4") == 129156
    assert ip.filename_video_id("Watch Comely And Porn.mp4") is None


def test_scene_for_filename_prefers_embedded_id(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.scene_for_filename("Whatever [129156].mp4")

    assert fragment["url"].startswith("https://teen21.com/videos/129156/")


def test_title_search_returns_exact_fragment(monkeypatch):
    videos = [
        {"title": "Watch Comely", "video_id": "1", "dir": "watch-comely"},
        {
            "title": "Watch Comely And Porn",
            "video_id": "129156",
            "dir": "watch-comely-and-porn",
            "post_date": "2025-11-22 12:00:00",
            "models": "Katie Kush",
            "categories": "MILF,POV",
            "scr": "https://example.test/thumb.jpg",
        },
    ]
    monkeypatch.setattr(ip, "search_videos", lambda title, limit=20: videos)

    fragment = ip.scene_for_title("Watch Comely And Porn.mp4")

    assert fragment is not None
    assert fragment["title"] == "Watch Comely And Porn"
    assert fragment["performers"] == [{"name": "Katie Kush"}]


def test_title_search_without_results_returns_none(monkeypatch):
    monkeypatch.setattr(ip, "search_videos", lambda title, limit=20: [])
    assert ip.scene_for_title("Nothing At All") is None


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda url: video)

    fragment = ip.stash_action("sceneByURL", {"url": "https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/"})

    assert fragment["title"] == 'Estefania Pahe, Amber Rose And Amber Black In Big Tits Black Babe And Hot Spanish Milf Posed'


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Whatever [129156].mp4"}]},
    )

    assert fragment["url"].startswith("https://teen21.com/videos/129156")


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = ip.performer_fragment(model)

    assert fragment["name"] == "Katie Kush"
    assert fragment["url"] == "https://teen21.com/model/katie-kush_122970/"
    assert fragment["birthdate"] == "1997-04-21"
    assert fragment["country"] == "US"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["gender"] == "Female"
    assert fragment["hair_color"] == "Blonde"
    assert fragment["eye_color"] == "Blue"
    assert fragment["height"] == "154"
    assert fragment["weight"] == "52"
    assert fragment["aliases"].startswith('Bianca Dale')
    assert fragment["image"].startswith("https://teen21-i.fu-cdn.com/")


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
    assert ip.model_dir_from("https://teen21.com/model/katie-kush_122970/") == "katie-kush_122970"
    assert ip.model_dir_from("katie-kush_122970") == "katie-kush_122970"


def test_model_dir_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.model_dir_from("https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action("performerByFragment", {"url": "https://teen21.com/model/katie-kush_122970/"})

    assert fragment["name"] == "Katie Kush"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Katie Kush", "dir": "katie-kush_122970"}],
    )
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action("performerByFragment", {"name": "Katie Kush"})

    assert fragment["name"] == "Katie Kush"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Katie Kush", "dir": "katie-kush_122970"}],
    )

    results = ip.stash_action("performerByName", {"name": "Katie Kush"})

    assert results == [
        {
            "name": "Katie Kush",
            "url": "https://teen21.com/model/katie-kush_122970/",
        }
    ]
