import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import hdzog_scraper as hz  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hdzog.com/videos/36389/freeway-loads-feat-autumn-briggs/"
)
MODEL_URL = "https://hdzog.com/models/autumn-briggs/"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in hz.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(hz, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert hz._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert hz._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("HDZOG_PROXY", "socks5h://user:pass@proxy:1080")
    assert hz._proxy() == "socks5h://user:pass@proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(hz, "_proxy_override", "socks5h://cli:1080")
    assert hz._proxy() == "socks5h://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        hz.urllib.request, "proxy_bypass", lambda host: host == "hdzog.com"
    )
    monkeypatch.setattr(hz, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert hz.http_json("https://hdzog.com/api/json/video/x.json") == {
        "proxy": None
    }


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(hz, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(hz.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(hz.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(hz, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert hz.http_json("https://hdzog.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_video_id_from_url_forms():
    assert hz.video_id_from(SCENE_URL) == 36389
    assert hz.video_id_from(
        "https://www.hdzog.com/videos/36389/freeway-loads/") == 36389
    assert hz.video_id_from("https://hdzog.com/embed/36389/") == 36389
    assert hz.video_id_from(
        "https://hdzog.tube/videos/36389/freeway-loads/") == 36389
    assert hz.video_id_from("36389") == 36389


def test_video_id_from_invalid_value():
    with pytest.raises(hz.ScraperError):
        hz.video_id_from("https://example.com/not-a-video")


def test_host_check():
    assert hz.is_hdzog_url(SCENE_URL)
    assert hz.is_hdzog_url("https://de.hdzog.com/videos/36389/slug/")
    assert hz.is_hdzog_url("https://hdzog.tube/videos/36389/slug/")
    assert not hz.is_hdzog_url("https://example.com/videos/36389/slug/")


def test_scene_fragment_from_video():
    video = load("video.json")["video"]
    fragment = hz.scene_fragment(video)

    assert fragment["title"] == "Freeway Loads! Feat. Autumn Briggs"
    assert fragment["date"] == "2015-03-14"
    assert fragment["url"] == SCENE_URL
    assert fragment["duration"] == 420
    assert fragment["studio"] == {
        "name": "Big Mouthfuls",
        "url": "https://hdzog.com/channel/big-mouthfuls/",
    }
    assert fragment["performers"] == [{"name": "Autumn Briggs"}]
    assert fragment["image"].startswith("https://tn.hdzog.com/")
    assert fragment["details"].startswith("Autumn Briggs did the damn thing")

    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "Babe" in tag_names
    assert "HD" in tag_names
    assert "bigmouthfuls" in tag_names
    assert "natural tits" in tag_names


def test_scene_fragment_preserves_mirror_host():
    video = load("video.json")["video"]
    fragment = hz.scene_fragment(video, base="https://hdzog.tube")

    assert fragment["url"] == (
        "https://hdzog.tube/videos/36389/freeway-loads-feat-autumn-briggs/"
    )


def test_scene_fragment_uses_content_source_when_no_channel():
    video = load("video.json")["video"]
    video["channel"] = {}
    video["content_source_name"] = "Big Mouthfuls"
    video["content_source_dir"] = "big-mouthfuls"
    fragment = hz.scene_fragment(video)

    assert fragment["studio"] == {
        "name": "Big Mouthfuls",
        "url": "https://hdzog.com/channel/big-mouthfuls/",
    }


def test_search_result_categories_data_becomes_tags():
    video = load("search.json")["videos"][1]
    fragment = hz.scene_fragment(video)

    assert fragment["title"] == "Autumn Briggs - Freeway Loads"
    assert fragment["url"] == (
        "https://hdzog.com/videos/1881715/autumn-briggs-freeway-loads/"
    )
    assert fragment["performers"] == [{"name": "Autumn Briggs"}]
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "Babe" in tag_names
    assert "HD" in tag_names
    assert "Teens (18+)" in tag_names


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Freeway Loads! Feat. Autumn Briggs - HDZog.com - XXX Videos",
            "Freeway Loads! Feat. Autumn Briggs",
        ),
        (
            "HDZog.com - Freeway Loads! Feat. Autumn Briggs",
            "Freeway Loads! Feat. Autumn Briggs",
        ),
        (
            "Freeway Loads! Feat. Autumn Briggs (Hdzog com)",
            "Freeway Loads! Feat. Autumn Briggs",
        ),
        (
            "Freeway Loads! Feat. Autumn Briggs [HDZog]",
            "Freeway Loads! Feat. Autumn Briggs",
        ),
        (
            "Freeway Loads! Feat. Autumn Briggs XXX Videos",
            "Freeway Loads! Feat. Autumn Briggs",
        ),
        ("Hdzogged Up", "Hdzogged Up"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert hz.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = load("video.json")["video"]
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(hz, "search_videos", fake_search)

    hz.scene_for_title(
        "Freeway Loads! Feat. Autumn Briggs - HDZog.com - XXX Videos.mp4"
    )

    assert seen["title"] == "Freeway Loads! Feat. Autumn Briggs"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "Freeway Loads"},
        {"title": "Freeway Loads! Feat. Autumn Briggs"},
        {"title": "Freeway Loads! Feat. Autumn Briggs 2"},
    ]
    assert hz.pick_best(
        videos, "freeway loads! feat. autumn briggs"
    )["title"] == "Freeway Loads! Feat. Autumn Briggs"


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(hz, "fetch_video", lambda url: video)

    fragment = hz.stash_action("sceneByURL", {"url": SCENE_URL})

    assert fragment["title"] == "Freeway Loads! Feat. Autumn Briggs"
    assert fragment["url"] == SCENE_URL


def test_scene_by_url_rejects_foreign_host():
    assert hz.stash_action(
        "sceneByURL",
        {"url": "https://www.example.com/videos/36389/slug/"},
    ) == {}


def test_fragment_ignores_foreign_url_with_videos_segment():
    assert hz.stash_action(
        "sceneByQueryFragment",
        {
            "url": "https://www.example.com/videos/36389/something/",
            "title": "",
        },
    ) == {}


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(hz, "search_videos", lambda title, limit=20: [video])

    fragment = hz.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Freeway Loads! Feat. Autumn Briggs.mp4"}]},
    )

    assert fragment["title"] == "Freeway Loads! Feat. Autumn Briggs"
    assert fragment["performers"] == [{"name": "Autumn Briggs"}]


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = hz.performer_fragment(model)

    assert fragment["name"] == "Autumn Briggs"
    assert fragment["url"] == MODEL_URL
    assert fragment["birthdate"] == "1990-10-23"
    assert fragment["country"] == "US"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["weight"] == "53"
    assert fragment["image"].startswith("https://tn.hdzog.com/")


def test_model_dir_from_url_and_dir():
    assert hz.model_dir_from(MODEL_URL) == "autumn-briggs"
    assert hz.model_dir_from("https://hdzog.tube/models/autumn-briggs/") == (
        "autumn-briggs"
    )
    assert hz.model_dir_from("autumn-briggs") == "autumn-briggs"


def test_model_dir_from_invalid_value():
    with pytest.raises(hz.ScraperError):
        hz.model_dir_from(SCENE_URL)


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(hz, "fetch_model", lambda value: model)

    fragment = hz.stash_action(
        "performerByFragment", {"url": MODEL_URL})

    assert fragment["name"] == "Autumn Briggs"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        hz,
        "search_models",
        lambda name: [{"title": "Autumn Briggs", "dir": "autumn-briggs"}],
    )
    monkeypatch.setattr(hz, "fetch_model", lambda value: model)

    fragment = hz.stash_action(
        "performerByFragment", {"name": "autumn briggs"})

    assert fragment["name"] == "Autumn Briggs"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        hz,
        "search_models",
        lambda name: [{"title": "Autumn Briggs", "dir": "autumn-briggs"}],
    )

    results = hz.stash_action("performerByName", {"name": "autumn"})

    assert results == [{"name": "Autumn Briggs", "url": MODEL_URL}]


def test_package_manifest_lists_yaml_and_script():
    root = Path(__file__).resolve().parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)

    assert re.search(r"^id: hdzog$", manifest, re.M)
    assert files == ["hdzog.yml", "hdzog_scraper.py"]
