import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

fx = importlib.import_module("01tube_scraper")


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

    monkeypatch.setenv("ONETUBE_PROXY", "socks5h://user:pass@proxy:1080")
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
        fx.urllib.request, "proxy_bypass", lambda host: host == "01tube.com"
    )
    monkeypatch.setattr(fx, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://01tube.com/api/json/video/x.json") == {"proxy": None}


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(fx, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://01tube.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_proxy_used_when_not_bypassed(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert fx.http_json("https://01tube.com/api/json/video/x.json") == {
        "proxy": "http://proxy:8080"
    }


def test_video_id_from_url_id_and_embed():
    assert (
        fx.video_id_from(
            "https://01tube.com/videos/772911/mila-pie-blonde-babe-in-white-shirt/"
        )
        == 772911
    )
    assert fx.video_id_from("https://01tube.com/embed/772911") == 772911
    assert fx.video_id_from("772911") == 772911


def test_video_id_from_invalid_value():
    with pytest.raises(fx.ScraperError):
        fx.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_full_video():
    video = load("video.json")["video"]
    fragment = fx.scene_fragment(video)

    assert fragment["title"] == "Mila Pie - Blonde Babe In White Shirt"
    assert fragment["date"] == "2026-11-29"
    assert fragment["url"] == (
        "https://01tube.com/videos/772911/mila-pie-blonde-babe-in-white-shirt/"
    )
    assert fragment["studio"] == {
        "name": "ClubSweethearts",
        "url": "https://01tube.com/channel/clubsweethearts/",
    }
    assert fragment["performers"] == [{"name": "Mila Pie"}]
    assert {"name": "babe"} in fragment["tags"]
    assert fragment["image"].startswith("https://01timg.m3pd.com/")


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = fx.scene_fragment(video)

    assert fragment["title"] == "Mila Pie - Blonde Babe In White Shirt"
    assert fragment["url"] == (
        "https://01tube.com/videos/772911/mila-pie-blonde-babe-in-white-shirt/"
    )
    assert fragment["studio"]["name"] == "ClubSweethearts"
    assert fragment["performers"] == [{"name": "Mila Pie"}]
    assert {"name": "babe"} in fragment["tags"]
    assert fragment["date"] == "2026-11-29"


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Mila Pie - Blonde Babe In White Shirt - 01Tube.com - XXX Videos",
            "Mila Pie - Blonde Babe In White Shirt",
        ),
        ("01Tube.com - Mila Pie - Blonde Babe", "Mila Pie - Blonde Babe"),
        ("Mila Pie (01Tube com)", "Mila Pie"),
        ("Mila Pie [01Tube]", "Mila Pie"),
        ("Mila Pie XXX Videos", "Mila Pie"),
        ("01tubed Up", "01tubed Up"),
        ("Mila Pie - Blonde Babe", "Mila Pie - Blonde Babe"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert fx.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = {
        "title": "Mila Pie - Blonde Babe In White Shirt",
        "video_id": "772911",
        "dir": "mila-pie-blonde-babe-in-white-shirt",
    }
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(fx, "search_videos", fake_search)

    fx.scene_for_title(
        "Mila Pie - Blonde Babe In White Shirt - 01Tube.com - XXX Videos.mp4"
    )

    assert seen["title"] == "Mila Pie - Blonde Babe In White Shirt"


def test_normalize_title_ignores_case_punctuation_and_extension():
    assert fx.normalize_title("Mila Pie - Blonde Babe") == "mila pie blonde babe"
    assert (
        fx.normalize_title("Mila Pie - Blonde Babe.mp4") == "mila pie blonde babe mp4"
    )
    assert fx.normalize_title("  ROCK & ROLL  ") == "rock and roll"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "Mila Pie"},
        {"title": "Mila Pie - Blonde Babe In White Shirt"},
        {"title": "Mila Pie - Blonde Babe In White Shirt 2"},
    ]
    assert (
        fx.pick_best(videos, "mila pie - blonde babe in white shirt")["title"]
        == "Mila Pie - Blonde Babe In White Shirt"
    )


def test_pick_best_scene_matches_a_middle_fragment():
    videos = [
        {"title": "Will And Donnies Face Fucking Clip With Donnie Rock"},
        {"title": "18-25 Clip - Will Tile"},
    ]
    assert (
        fx.pick_best_scene(videos, "Clip - Will")["title"]
        == "18-25 Clip - Will Tile"
    )
    # The old fallback returned the first hit; an unrelated list is now a miss.
    assert fx.pick_best_scene(
        [{"title": "18-25 Clip - Cherry Hilson"}], "Clip - Will") is None


def test_title_search_returns_exact_fragment(monkeypatch):
    videos = [
        {"title": "Mila Pie", "video_id": "1", "dir": "mila-pie"},
        {
            "title": "Mila Pie - Blonde Babe In White Shirt",
            "video_id": "772911",
            "dir": "mila-pie-blonde-babe-in-white-shirt",
            "post_date": "2026-11-29 20:00:00",
            "models": "Mila Pie",
            "tags": "babe,cowgirl",
            "scr": "https://example.test/thumb.jpg",
            "content_source_name": "ClubSweethearts",
            "content_source_dir": "clubsweethearts",
        },
    ]
    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: videos)

    fragment = fx.scene_for_title("Mila Pie - Blonde Babe In White Shirt.mp4")

    assert fragment is not None
    assert fragment["title"] == "Mila Pie - Blonde Babe In White Shirt"
    assert fragment["performers"] == [{"name": "Mila Pie"}]


def test_title_search_without_results_returns_none(monkeypatch):
    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: [])
    assert fx.scene_for_title("Nothing At All") is None


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(fx, "fetch_video", lambda url: video)

    fragment = fx.stash_action(
        "sceneByURL", {"url": "https://01tube.com/videos/772911/"}
    )

    assert fragment["title"] == "Mila Pie - Blonde Babe In White Shirt"


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = {
        "title": "Mila Pie - Blonde Babe In White Shirt",
        "video_id": "772911",
        "dir": "mila-pie-blonde-babe-in-white-shirt",
        "post_date": "2026-11-29 20:00:00",
        "models": "Mila Pie",
        "tags": "babe",
    }
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(fx, "search_videos", fake_search)

    fragment = fx.stash_action(
        "sceneByFragment",
        {
            "files": [
                {
                    "path": "/media/Mila Pie - Blonde Babe In White Shirt - 01Tube.com - XXX Videos.mp4"
                }
            ]
        },
    )

    assert seen["title"] == "Mila Pie - Blonde Babe In White Shirt"
    assert fragment["title"] == "Mila Pie - Blonde Babe In White Shirt"


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = fx.performer_fragment(model)

    assert fragment["name"] == "Mila Pie"
    assert fragment["url"] == "https://01tube.com/model/mila-pie/"
    assert fragment["birthdate"] == "2003-11-11"
    assert fragment["country"] == "RU"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["measurements"] == "32C-60 cm-86 cm"
    assert fragment.get("height") is None
    assert fragment.get("weight") is None
    assert fragment["image"].startswith("https://01timg.m3pd.com/")


def test_model_dir_from_url_and_dir():
    assert fx.model_dir_from("https://01tube.com/model/mila-pie/") == "mila-pie"
    assert fx.model_dir_from("mila-pie") == "mila-pie"


def test_model_dir_from_invalid_value():
    with pytest.raises(fx.ScraperError):
        fx.model_dir_from("https://01tube.com/videos/772911/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(fx, "fetch_model", lambda value: model)

    fragment = fx.stash_action(
        "performerByFragment", {"url": "https://01tube.com/model/mila-pie/"}
    )

    assert fragment["name"] == "Mila Pie"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        fx,
        "search_models",
        lambda name: [{"title": "Mila Pie", "dir": "mila-pie"}],
    )
    monkeypatch.setattr(fx, "fetch_model", lambda value: model)

    fragment = fx.stash_action("performerByFragment", {"name": "mila pie"})

    assert fragment["name"] == "Mila Pie"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        fx,
        "search_models",
        lambda name: [{"title": "Mila Pie", "dir": "mila-pie"}],
    )

    results = fx.stash_action("performerByName", {"name": "mila"})

    assert results == [
        {"name": "Mila Pie", "url": "https://01tube.com/model/mila-pie/"}
    ]
