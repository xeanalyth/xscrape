import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import inporn_scraper as ip  # noqa: E402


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

    monkeypatch.setenv("INPORN_PROXY", "socks5h://user:pass@proxy:1080")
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
        ip.urllib.request, "proxy_bypass", lambda host: host == "inporn.com"
    )
    monkeypatch.setattr(ip, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert ip.http_json("https://inporn.com/api/json/video/x.json") == {"proxy": None}


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(ip, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(ip.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(ip.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(ip, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert ip.http_json("https://inporn.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_proxy_used_when_not_bypassed(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(ip.urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(ip.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(ip, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert ip.http_json("https://inporn.com/api/json/video/x.json") == {
        "proxy": "http://proxy:8080"
    }


def test_video_id_from_url_id_and_embed():
    assert (
        ip.video_id_from(
            "https://inporn.com/video/1314319/watch-comely-and-porn/"
        )
        == 1314319
    )
    assert ip.video_id_from("https://inporn.com/videos/1314319/") == 1314319
    assert ip.video_id_from("https://inporn.com/embed/1314319") == 1314319
    assert ip.video_id_from("1314319") == 1314319


def test_video_id_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_full_video():
    video = load("video.json")["video"]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == (
        "Watch Comely And Porn With Abella Dangers, "
        "Abella Danger And Manuel Ferrara"
    )
    assert fragment["date"] == "2023-03-03"
    assert fragment["url"] == (
        "https://inporn.com/video/1314319/"
        "watch-comely-and-porn-with-abella-dangers-"
        "abella-danger-and-manuel-ferrara/"
    )
    assert fragment["duration"] == 480
    assert "studio" not in fragment
    assert fragment["performers"] == [
        {"name": "Abella Dangers"},
        {"name": "Abella Danger"},
        {"name": "Manuel Ferrara"},
    ]
    tags = [tag["name"] for tag in fragment["tags"]]
    assert "Big Ass" in tags
    assert "POV" in tags
    assert fragment["image"].startswith("https://iptn.m3pd.com/")


def test_scene_fragment_skips_full_video_studio():
    video = {
        "video_id": "1",
        "title": "Example",
        "dir": "example",
        "post_date": "2026-11-29 00:00:00",
        "channel": {"title": "FULL VIDEO", "dir": "Full-Premium-video"},
        "models": {},
        "categories": {},
        "thumb": "https://example.test/thumb.jpg",
    }

    fragment = ip.scene_fragment(video)

    assert "studio" not in fragment


def test_scene_fragment_uses_channel_studio():
    video = {
        "video_id": "151235",
        "title": "Compilation",
        "dir": "compilation",
        "channel": {"title": "HardX", "dir": "hardx"},
        "models": {},
        "categories": {},
    }

    fragment = ip.scene_fragment(video)

    assert fragment["studio"] == {
        "name": "HardX",
        "url": "https://inporn.com/pornsite/hardx/",
    }


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = ip.scene_fragment(video)

    assert fragment["title"].startswith("Watch Comely And Porn")
    assert fragment["url"].startswith("https://inporn.com/video/1314319/")
    assert fragment["performers"][0] == {"name": "Abella Dangers"}
    assert {"name": "Big Ass"} in fragment["tags"]
    assert fragment["date"] == "2023-03-03"
    assert fragment["image"].startswith("https://iptn.m3pd.com/")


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

    assert fragment["tags"] == [
        {"name": "MILF"},
        {"name": "big tits"},
    ]


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Watch Comely And Porn - InPorn.com - XXX Videos",
            "Watch Comely And Porn",
        ),
        ("InPorn.com - Watch Comely And Porn", "Watch Comely And Porn"),
        ("Watch Comely And Porn (InPorn com)", "Watch Comely And Porn"),
        ("Watch Comely And Porn [InPorn]", "Watch Comely And Porn"),
        ("Watch Comely And Porn XXX Videos", "Watch Comely And Porn"),
        ("Watch Comely And Porn [1314319]", "Watch Comely And Porn"),
        ("InPorned Out", "InPorned Out"),
        ("Watch Comely And Porn", "Watch Comely And Porn"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert ip.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = {
        "title": "Watch Comely And Porn",
        "video_id": "1314319",
        "dir": "watch-comely-and-porn",
    }
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(ip, "search_videos", fake_search)

    ip.scene_for_title("Watch Comely And Porn - InPorn.com - XXX Videos.mp4")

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
    assert ip.filename_video_id("Watch Comely And Porn [1314319].mp4") == 1314319
    assert ip.filename_video_id("1314319_Watch Comely And Porn.mp4") == 1314319
    assert ip.filename_video_id("InPorn 1314319 - Watch Comely.mp4") == 1314319
    assert ip.filename_video_id("Watch Comely And Porn.mp4") is None


def test_scene_for_filename_prefers_embedded_id(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.scene_for_filename("Whatever [1314319].mp4")

    assert fragment["url"].startswith("https://inporn.com/video/1314319/")


def test_title_search_returns_exact_fragment(monkeypatch):
    videos = [
        {"title": "Watch Comely", "video_id": "1", "dir": "watch-comely"},
        {
            "title": "Watch Comely And Porn",
            "video_id": "1314319",
            "dir": "watch-comely-and-porn",
            "post_date": "2023-03-03 11:41:26",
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

    fragment = ip.stash_action(
        "sceneByURL", {"url": "https://inporn.com/video/1314319/"}
    )

    assert fragment["title"].startswith("Watch Comely And Porn")


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Whatever [1314319].mp4"}]},
    )

    assert fragment["url"].startswith("https://inporn.com/video/1314319/")


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = ip.performer_fragment(model)

    assert fragment["name"] == "Abella Danger"
    assert fragment["url"] == "https://inporn.com/pornstar/abella-danger_16336/"
    assert fragment["birthdate"] == "1995-11-19"
    assert fragment["country"] == "US"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["gender"] == "Female"
    assert fragment["hair_color"] == "Brown"
    assert fragment["eye_color"] == "Hazel"
    assert "height" not in fragment
    assert fragment["weight"] == "59"
    assert fragment["aliases"].startswith("Amira Day")
    assert fragment["image"].startswith("https://iptn.m3pd.com/")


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
    assert ip.model_dir_from(
        "https://inporn.com/pornstar/abella-danger_16336/"
    ) == "abella-danger_16336"
    assert ip.model_dir_from("abella-danger_16336") == "abella-danger_16336"


def test_model_dir_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.model_dir_from("https://inporn.com/video/1314319/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action(
        "performerByFragment",
        {"url": "https://inporn.com/pornstar/abella-danger_16336/"},
    )

    assert fragment["name"] == "Abella Danger"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Abella Danger", "dir": "abella-danger_16336"}],
    )
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    fragment = ip.stash_action("performerByFragment", {"name": "abella danger"})

    assert fragment["name"] == "Abella Danger"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        ip,
        "search_models",
        lambda name: [{"title": "Abella Danger", "dir": "abella-danger_16336"}],
    )

    results = ip.stash_action("performerByName", {"name": "abella"})

    assert results == [
        {
            "name": "Abella Danger",
            "url": "https://inporn.com/pornstar/abella-danger_16336/",
        }
    ]
