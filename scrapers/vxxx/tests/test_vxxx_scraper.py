import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import vxxx_scraper as vx  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in vx.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vx, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert vx._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert vx._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("VXXX_PROXY", "socks5h://user:pass@proxy:1080")
    assert vx._proxy() == "socks5h://user:pass@proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(vx, "_proxy_override", "socks5h://cli:1080")
    assert vx._proxy() == "socks5h://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        vx.urllib.request, "proxy_bypass", lambda host: host == "vxxx.com"
    )
    monkeypatch.setattr(vx, "_urllib_json", lambda url, proxy: {"proxy": proxy})

    assert vx.http_json("https://vxxx.com/api/json/video/x.json") == {"proxy": None}


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(vx, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(vx.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(vx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(vx, "_curl_json", lambda url, proxy: {"proxy": proxy})

    assert vx.http_json("https://vxxx.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_video_id_from_all_url_forms():
    assert vx.video_id_from("https://vxxx.com/video-146609/") == 146609
    assert vx.video_id_from("https://vxxx.com/videos/528237/slug/") == 528237
    assert vx.video_id_from("https://vxxx.com/embed-528237/") == 528237
    assert vx.video_id_from("https://vxxx.com/embed/528237") == 528237
    assert vx.video_id_from("146609") == 146609


def test_video_id_from_invalid_value():
    with pytest.raises(vx.ScraperError):
        vx.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_video_with_models():
    video = load("video.json")["video"]
    fragment = vx.scene_fragment(video)

    assert fragment["title"] == "A Positive Pregnancy Test"
    assert fragment["date"] == "2020-11-03"
    assert fragment["url"] == "https://vxxx.com/video-146609/"
    assert "studio" not in fragment
    assert fragment["performers"] == [{"name": "Veronica Vella"}]
    assert fragment["image"].startswith("https://tn.vxxx.com/")

    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "Brunette" in tag_names
    assert "HD" in tag_names
    assert "POV" in tag_names
    assert "Tattoo" in tag_names
    assert "Teens (18+)" in tag_names


def test_scene_fragment_uses_channel_as_studio():
    video = load("video_simple.json")["video"]
    fragment = vx.scene_fragment(video)

    assert fragment["title"] == "Hottie kneels to pass test"
    assert fragment["date"] == "2022-07-02"
    assert fragment["url"] == "https://vxxx.com/video-528237/"
    assert fragment["studio"] == {
        "name": "Old n young (18+)",
        "url": "https://vxxx.com/channel/old-n-young/",
    }
    assert [tag["name"] for tag in fragment["tags"]] == ["Deepthroat", "HD", "POV"]


def test_search_result_categories_data_becomes_tags():
    video = load("search.json")["videos"][0]
    fragment = vx.scene_fragment(video)

    assert fragment["url"] == "https://vxxx.com/video-528237/"
    assert [tag["name"] for tag in fragment["tags"]] == ["Deepthroat", "HD", "POV"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("What A Woman - Alisa I - Vxxx.com - XXX Videos", "What A Woman - Alisa I"),
        ("Vxxx.com - What A Woman - Alisa I", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I (Vxxx com)", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I [Vxxx]", "What A Woman - Alisa I"),
        ("What A Woman - Alisa I XXX Videos", "What A Woman - Alisa I"),
        ("Vxxxed Up", "Vxxxed Up"),
        ("What A Woman - Alisa I", "What A Woman - Alisa I"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert vx.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = {
        "title": "A Positive Pregnancy Test",
        "video_id": "146609",
        "dir": "a-positive-pregnancy-test",
    }
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(vx, "search_videos", fake_search)

    vx.scene_for_title("A Positive Pregnancy Test - Vxxx.com - XXX Videos.mp4")

    assert seen["title"] == "A Positive Pregnancy Test"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "A Positive Pregnancy"},
        {"title": "A Positive Pregnancy Test"},
        {"title": "A Positive Pregnancy Test 2"},
    ]
    assert (
        vx.pick_best(videos, "a positive pregnancy test")["title"]
        == "A Positive Pregnancy Test"
    )


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["video"]
    monkeypatch.setattr(vx, "fetch_video", lambda url: video)

    fragment = vx.stash_action(
        "sceneByURL", {"url": "https://vxxx.com/video-146609/"}
    )

    assert fragment["title"] == "A Positive Pregnancy Test"


def test_fragment_ignores_foreign_url_with_videos_segment():
    # A foreign scene URL such as /videos/17/... must not become vxxx id 17.
    assert vx.stash_action(
        "sceneByQueryFragment",
        {"url": "https://www.example.com/videos/17/some-scene/",
         "title": ""},
    ) == {}


def test_scene_by_url_rejects_foreign_host():
    assert vx.stash_action(
        "sceneByURL",
        {"url": "https://www.example.com/videos/17/some-scene/"},
    ) == {}


def test_stash_scene_by_fragment_uses_filename_when_no_title(monkeypatch):
    video = {
        "title": "A Positive Pregnancy Test",
        "video_id": "146609",
        "dir": "a-positive-pregnancy-test",
        "post_date": "2020-11-03 18:02:36",
        "models": "Veronica Vella",
        "categories_data": "brunette|12|Brunette,hd|32|HD",
    }
    monkeypatch.setattr(vx, "search_videos", lambda title, limit=20: [video])

    fragment = vx.stash_action(
        "sceneByFragment",
        {"files": [{"path": "/media/A Positive Pregnancy Test.mp4"}]},
    )

    assert fragment["title"] == "A Positive Pregnancy Test"
    assert fragment["performers"] == [{"name": "Veronica Vella"}]
    assert [tag["name"] for tag in fragment["tags"]] == ["Brunette", "HD"]


def test_performer_fragment():
    model = load("model.json")["model"]
    fragment = vx.performer_fragment(model)

    assert fragment["name"] == "Cherry Kiss"
    assert fragment["url"] == "https://vxxx.com/pornstar/cherry-kiss_15715/"
    assert fragment["birthdate"] == "1993-12-31"
    assert fragment["country"] == "RS"
    assert fragment["ethnicity"] == "Caucasian"
    assert fragment["height"] == "172"
    assert fragment["weight"] == "54"
    assert fragment["aliases"].startswith("Chary Kiss")
    assert fragment["image"].startswith("https://tn.vxxx.com/")


def test_model_dir_from_url_and_dir():
    assert (
        vx.model_dir_from("https://vxxx.com/pornstar/cherry-kiss_15715/")
        == "cherry-kiss_15715"
    )
    assert (
        vx.model_dir_from("https://vxxx.com/pornstars/cherry-kiss_15715/")
        == "cherry-kiss_15715"
    )
    assert vx.model_dir_from("cherry-kiss_15715") == "cherry-kiss_15715"


def test_model_dir_from_invalid_value():
    with pytest.raises(vx.ScraperError):
        vx.model_dir_from("https://vxxx.com/video-146609/")


def test_performer_by_fragment_uses_url(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(vx, "fetch_model", lambda value: model)

    fragment = vx.stash_action(
        "performerByFragment",
        {"url": "https://vxxx.com/pornstar/cherry-kiss_15715/"},
    )

    assert fragment["name"] == "Cherry Kiss"


def test_performer_by_fragment_searches_name(monkeypatch):
    model = load("model.json")["model"]
    monkeypatch.setattr(
        vx,
        "search_models",
        lambda name: [{"title": "Cherry Kiss", "dir": "cherry-kiss_15715"}],
    )
    monkeypatch.setattr(vx, "fetch_model", lambda value: model)

    fragment = vx.stash_action("performerByFragment", {"name": "cherry kiss"})

    assert fragment["name"] == "Cherry Kiss"


def test_performer_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        vx,
        "search_models",
        lambda name: [{"title": "Cherry Kiss", "dir": "cherry-kiss_15715"}],
    )

    results = vx.stash_action("performerByName", {"name": "cherry"})

    assert results == [
        {"name": "Cherry Kiss", "url": "https://vxxx.com/pornstar/cherry-kiss_15715/"}
    ]
