import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import upornia_scraper as up  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://upornia.com/videos/647299/obedient-girl-sensi-pearl/"
)
MODEL_URL = "https://upornia.com/models/sensi-pearl/"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in up.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(up, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert up._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert up._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("UPORNIA_PROXY", "socks5h://user:pass@proxy:1080")
    assert up._proxy() == "socks5h://user:pass@proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(up, "_proxy_override", "socks5h://cli:1080")
    assert up._proxy() == "socks5h://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        up.urllib.request, "proxy_bypass", lambda host: host == "upornia.com"
    )
    monkeypatch.setattr(up, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert up.http_json("https://upornia.com/api/json/video/x.json") == {
        "proxy": None
    }


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(up, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(up.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(up.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(up, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert up.http_json("https://upornia.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_video_id_from_url_forms():
    assert up.video_id_from(SCENE_URL) == 647299
    assert up.video_id_from(
        "https://www.upornia.com/videos/647299/obedient-girl-sensi-pearl/"
    ) == 647299
    assert up.video_id_from("https://upornia.com/embed/647299/") == 647299
    assert up.video_id_from(
        "https://upornia.tube/videos/647299/obedient-girl-sensi-pearl/"
    ) == 647299
    assert up.video_id_from("647299") == 647299


def test_video_id_from_invalid_value():
    with pytest.raises(up.ScraperError):
        up.video_id_from("https://example.com/not-a-video")


def test_host_check():
    assert up.is_upornia_url(SCENE_URL)
    assert up.is_upornia_url("https://de.upornia.com/videos/647299/slug/")
    assert up.is_upornia_url("https://upornia.tube/videos/647299/slug/")
    assert not up.is_upornia_url("https://example.com/videos/647299/slug/")


def test_scene_fragment_from_video():
    video = load("video.json")["video"]
    fragment = up.scene_fragment(video)

    assert fragment["title"] == "Obedient Girl: Sensi Pearl"
    assert fragment["date"] == "2016-04-22"
    assert fragment["url"] == SCENE_URL
    assert fragment["duration"] == 540
    assert "studio" not in fragment
    assert fragment["performers"] == [{"name": "Sensi Pearl"}]
    assert fragment["image"].startswith("https://tn.upornia.com/")

    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert tag_names == ["BDSM", "Hardcore"]


def test_scene_fragment_preserves_mirror_host():
    video = load("video.json")["video"]
    fragment = up.scene_fragment(video, base="https://upornia.tube")

    assert fragment["url"] == (
        "https://upornia.tube/videos/647299/obedient-girl-sensi-pearl/"
    )


def test_scene_fragment_uses_content_source_when_no_channel():
    video = load("video.json")["video"]
    video["channel"] = {}
    video["content_source_name"] = "Real Studio"
    video["content_source_dir"] = "real-studio"
    fragment = up.scene_fragment(video)

    assert fragment["studio"] == {
        "name": "Real Studio",
        "url": "https://upornia.com/channel/real-studio/",
    }


def test_search_result_categories_data_becomes_tags():
    video = load("search.json")["videos"][0]
    fragment = up.scene_fragment(video)

    assert fragment["title"] == (
        "Sensi Pearl, Bobbi Starr And Lizzy London In Best Sex Scene Big "
        "Tits Incredible Only For You"
    )
    assert fragment["url"] == (
        "https://upornia.com/videos/4905893/"
        "sensi-pearl-bobbi-starr-and-lizzy-london-in-best-sex-scene-big-"
        "tits-incredible-only-for-you/"
    )
    assert fragment["performers"] == [
        {"name": "Bobbi Starr"},
        {"name": "Lizzy London"},
        {"name": "Sensi Pearl"},
    ]
    assert fragment["image"].startswith("https://tn.upornia.com/")
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "BDSM" in tag_names
    assert "HD" in tag_names
    assert "Teens" not in tag_names


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Obedient Girl: Sensi Pearl - Upornia.com - XXX Videos",
            "Obedient Girl: Sensi Pearl",
        ),
        (
            "Upornia.com - Obedient Girl: Sensi Pearl",
            "Obedient Girl: Sensi Pearl",
        ),
        (
            "Obedient Girl: Sensi Pearl (Upornia com)",
            "Obedient Girl: Sensi Pearl",
        ),
        (
            "Obedient Girl: Sensi Pearl [Upornia]",
            "Obedient Girl: Sensi Pearl",
        ),
        (
            "Obedient Girl: Sensi Pearl Upornia.tube",
            "Obedient Girl: Sensi Pearl",
        ),
        (
            "Obedient Girl: Sensi Pearl XXX Videos",
            "Obedient Girl: Sensi Pearl",
        ),
        ("Uporniazed Up", "Uporniazed Up"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert up.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = load("video.json")["video"]
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(up, "search_videos", fake_search)

    up.scene_for_title(
        "Obedient Girl: Sensi Pearl - Upornia.com - XXX Videos.mp4"
    )

    assert seen["title"] == "Obedient Girl: Sensi Pearl"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "Obedient Girl"},
        {"title": "Obedient Girl: Sensi Pearl"},
        {"title": "Obedient Girl: Sensi Pearl 2"},
    ]
    assert up.pick_best(
        videos, "obedient girl: sensi pearl"
    )["title"] == "Obedient Girl: Sensi Pearl"


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(up, "fetch_video", lambda url: video)

    fragment = up.stash_action("sceneByURL", {"url": SCENE_URL})

    assert fragment["title"] == "Obedient Girl: Sensi Pearl"
    assert fragment["url"] == SCENE_URL


def test_scene_by_url_rejects_foreign_host():
    assert up.stash_action(
        "sceneByURL",
        {"url": "https://www.example.com/videos/647299/slug/"},
    ) == {}


def test_fragment_ignores_foreign_url_with_videos_segment():
    assert up.stash_action(
        "sceneByQueryFragment",
        {
            "url": "https://www.example.com/videos/647299/something/",
            "title": "",
        },
    ) == {}


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(up, "search_videos", lambda title, limit=20: [video])

    fragment = up.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Obedient Girl: Sensi Pearl.mp4"}]},
    )

    assert fragment["title"] == "Obedient Girl: Sensi Pearl"
    assert fragment["performers"] == [{"name": "Sensi Pearl"}]


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = up.performer_fragment(model)

    assert fragment["name"] == "Sensi Pearl"
    assert fragment["url"] == MODEL_URL
    assert fragment["aliases"] == "Cassie Nelson"
    assert fragment["birthdate"] == "1988-12-13"
    assert fragment["country"] == "US"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["weight"] == "45"
    assert fragment["measurements"] == "32B-63 cm-78 cm"
    assert fragment["image"].startswith("https://tn.upornia.com/")


def test_model_dir_from_url_and_dir():
    assert up.model_dir_from(MODEL_URL) == "sensi-pearl"
    assert up.model_dir_from("https://upornia.com/model/sensi-pearl/") == (
        "sensi-pearl"
    )
    assert up.model_dir_from("https://upornia.tube/models/sensi-pearl/") == (
        "sensi-pearl"
    )
    assert up.model_dir_from("sensi-pearl") == "sensi-pearl"


def test_model_dir_from_invalid_value():
    with pytest.raises(up.ScraperError):
        up.model_dir_from(SCENE_URL)


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(up, "fetch_model", lambda value: model)

    fragment = up.stash_action(
        "performerByFragment", {"url": MODEL_URL})

    assert fragment["name"] == "Sensi Pearl"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        up,
        "search_models",
        lambda name: [{"title": "Sensi Pearl", "dir": "sensi-pearl"}],
    )
    monkeypatch.setattr(up, "fetch_model", lambda value: model)

    fragment = up.stash_action(
        "performerByFragment", {"name": "sensi pearl"})

    assert fragment["name"] == "Sensi Pearl"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        up,
        "search_models",
        lambda name: [{"title": "Sensi Pearl", "dir": "sensi-pearl"}],
    )

    results = up.stash_action("performerByName", {"name": "sensi"})

    assert results == [{"name": "Sensi Pearl", "url": MODEL_URL}]


def test_package_manifest_lists_yaml_and_script():
    root = Path(__file__).resolve().parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)

    assert re.search(r"^id: upornia$", manifest, re.M)
    assert files == ["upornia.yml", "upornia_scraper.py"]
