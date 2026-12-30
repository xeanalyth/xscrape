import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bdsmvilla_scraper as ip  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in ip.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ip, "_proxy_override", None)


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "bdsmvilla.yml").read_text(encoding="utf-8")
    for action in ('sceneByURL', 'sceneByName', 'sceneByFragment', 'sceneByQueryFragment', 'galleryByURL', 'galleryByFragment', 'performerByURL', 'performerByName', 'performerByFragment',):
        assert f"{action}:" in text
    assert "--stash" in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "bdsmvilla_scraper.py").read_text(encoding="utf-8")
    assert 'main_for("bdsmvilla")' in text or "def main(" in text


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert ip._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert ip._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("BDSMVILLA_PROXY", "socks5h://user:pass@proxy:1080")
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
        ip.urllib.request, "proxy_bypass", lambda host: host == "bdsmvilla.com"
    )
    monkeypatch.setattr(
        ip, "_urllib_text", lambda url, proxy, accept, timeout: '{"ok": true}'
    )

    assert ip.http_json("https://bdsmvilla.com/api/videos/1") == {"ok": True}


def test_video_id_from_url_embed_and_id():
    assert ip.video_id_from(
        "https://bdsmvilla.com/video/24889/"
        "dominating-chanel-preston-with-james-deen-and-isis-love"
    ) == 24889
    assert ip.video_id_from("https://bdsmvilla.com/video/24889") == 24889
    assert ip.video_id_from("https://bdsmstreak.com/embed/24889?nc=1") == 24889
    assert ip.video_id_from("24889") == 24889
    assert ip.video_id_from(24889) == 24889


def test_video_id_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_embed_video():
    video = load("video.json")["data"]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert fragment["url"] == (
        "https://bdsmvilla.com/video/24889/"
        "dominating-chanel-preston-with-james-deen-and-isis-love")
    assert fragment["date"] == "2018-09-02"
    assert fragment["duration"] == 5139
    assert fragment["image"] == (
        "https://bdsmvilla.com/vthumbs/24889/default.jpg")
    assert fragment["details"].startswith(
        "Chanel Preston, Isis Love and James Deen")
    assert [p["name"] for p in fragment["performers"]] == [
        "Chanel Preston", "Isis Love", "James Deen"]
    assert fragment["performers"][0]["url"] == (
        "https://bdsmvilla.com/models/chanel-preston")
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "Long" in tag_names
    assert "HD" in tag_names
    assert "Threesome" in tag_names
    assert len(tag_names) == len({name.casefold() for name in tag_names})
    assert "studio" not in fragment


def test_scene_fragment_from_mp4_video():
    video = load("video_mp4.json")["data"]
    fragment = ip.scene_fragment(video)

    assert fragment["title"] == "James Deen and Dana DeArmond"
    assert fragment["date"] == "2026-06-24"
    assert fragment["duration"] == 2019
    assert fragment["url"] == (
        "https://bdsmvilla.com/video/72446/james-deen-and-dana-dearmond")
    assert [p["name"] for p in fragment["performers"]] == [
        "James Deen", "Dana DeArmond"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Watch Scene - bdsmvilla.com.mp4", "Watch Scene"),
        ("bdsmvilla.com - Watch Scene", "Watch Scene"),
        ("Watch Scene (BdsmVilla).mp4", "Watch Scene"),
        ("Watch Scene [24889].mp4", "Watch Scene"),
        ("Watch Scene Bdsm Villa.mp4", "Watch Scene"),
        ("Watch Scene", "Watch Scene"),
    ],
)
def test_clean_title_strips_site_and_suffix_noise(raw, expected):
    assert ip.clean_title(raw) == expected


def test_normalize_title_and_pick_best():
    assert ip.normalize_title("Rock & Roll") == "rock and roll"
    items = [
        {"title": "Watch Scene"},
        {"title": "Watch Scene Two"},
        {"title": "Watch Scene Two II"},
    ]
    assert ip.pick_best(items, "watch scene two")["title"] == "Watch Scene Two"


def test_filename_video_id():
    assert ip.filename_video_id("Title [24889].mp4") == 24889
    assert ip.filename_video_id("24889_Title.mp4") == 24889
    assert ip.filename_video_id("BdsmVilla 24889 - Title.mp4") == 24889
    assert ip.filename_video_id("Title.mp4") is None


def test_search_queries_drop_stopwords():
    queries = ip.search_queries(
        "Dominating Chanel Preston with James Deen and Isis Love - BdsmVilla.mp4")
    assert queries[0] == "Dominating Chanel Preston with James Deen and Isis Love"
    assert "Dominating Chanel Preston James Deen Isis Love" in queries


def test_scene_for_title_retries_without_stopwords(monkeypatch):
    video = load("video.json")["data"]
    seen = []

    def fake_search(query, limit=20):
        seen.append(query)
        if query == "Dominating Chanel Preston James Deen Isis Love":
            return [{"id": 24889, "title": video["title"]}]
        return []

    monkeypatch.setattr(ip, "search_videos", fake_search)
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.scene_for_title(
        "Dominating Chanel Preston with James Deen and Isis Love - BdsmVilla.mp4")

    assert fragment["title"] == video["title"]
    assert seen[0] == "Dominating Chanel Preston with James Deen and Isis Love"
    assert "Dominating Chanel Preston James Deen Isis Love" in seen


def test_scene_for_filename_prefers_embedded_id(monkeypatch):
    video = load("video.json")["data"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.scene_for_filename("Whatever [24889].mp4")

    assert fragment["url"].startswith("https://bdsmvilla.com/video/24889/")


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")["data"]
    monkeypatch.setattr(ip, "fetch_video", lambda url: video)

    fragment = ip.run_action(
        "sceneByURL",
        {"url": (
            "https://bdsmvilla.com/video/24889/"
            "dominating-chanel-preston-with-james-deen-and-isis-love"
        )},
    )
    assert fragment["title"] == video["title"]


def test_stash_scene_by_name_enriches_results(monkeypatch):
    video = load("video.json")["data"]
    summary = {
        "id": 24889,
        "title": video["title"],
        "path": video["path"],
        "cover": video["cover"],
        "duration": video["duration"],
        "published_at": video["published_at"],
    }
    monkeypatch.setattr(ip, "search_videos", lambda query, limit=20: [summary])
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    results = ip.run_action("sceneByName", {"name": video["title"]})

    assert len(results) == 1
    assert results[0]["title"] == video["title"]
    assert [p["name"] for p in results[0]["performers"]] == [
        "Chanel Preston", "Isis Love", "James Deen"]


def test_stash_scene_by_fragment_uses_filename(monkeypatch):
    video = load("video.json")["data"]
    monkeypatch.setattr(ip, "fetch_video", lambda value: video)

    fragment = ip.run_action(
        "sceneByFragment",
        {"files": [{"path": "/media/Whatever [24889].mp4"}]},
    )
    assert fragment["url"].startswith("https://bdsmvilla.com/video/24889/")


def test_scene_fragment_miss_returns_empty_on_no_match(monkeypatch):
    monkeypatch.setattr(ip, "scene_for_filename", lambda value: None)
    assert ip.run_action("sceneByFragment", {"title": "Missing"}) == {}


def test_performer_fragment():
    model = load("model.json")["data"]
    fragment = ip.performer_fragment(model)

    assert fragment["name"] == "Chanel Preston"
    assert fragment["url"] == "https://bdsmvilla.com/models/chanel-preston"
    assert fragment["image"] == "https://bdsmvilla.com/media/models/10.webp"
    assert fragment["details"].startswith("Chanel Preston is a mainstream")
    assert "birthdate" not in fragment
    assert "gender" not in fragment


def test_model_slug_from_url_and_slug():
    assert ip.model_slug_from(
        "https://bdsmvilla.com/models/chanel-preston") == "chanel-preston"
    assert ip.model_slug_from("chanel-preston") == "chanel-preston"


def test_model_slug_from_invalid_value():
    with pytest.raises(ip.ScraperError):
        ip.model_slug_from("https://bdsmvilla.com/video/24889/title")


def test_model_slug_candidates_matches_punctuation_variants():
    slugs = [
        "chanel-preston",
        "chanell-heart",
        "april-oneil",
        "lady-julina-subscribe-19-2k",
    ]
    assert ip._model_slug_candidates("Chanel Preston", slugs) == [
        "chanel-preston"]
    assert set(ip._model_slug_candidates("Chanel", slugs)) == {
        "chanel-preston", "chanell-heart"}
    assert ip._model_slug_candidates("April O'Neil", slugs) == ["april-oneil"]
    assert ip._model_slug_candidates("Lady Julina", slugs) == [
        "lady-julina-subscribe-19-2k"]


def test_search_models_uses_sitemap_fixture(monkeypatch):
    markup = (FIXTURES / "sitemap_models.xml").read_text(encoding="utf-8")
    model = load("model.json")["data"]
    monkeypatch.setattr(ip, "http_text", lambda url, *a, **k: markup)
    monkeypatch.setattr(ip, "fetch_model", lambda slug: model)

    results = ip.search_models("Chanel Preston")

    assert [item["name"] for item in results] == ["Chanel Preston"]


def test_stash_performer_by_name_shape(monkeypatch):
    model = load("model.json")["data"]
    monkeypatch.setattr(ip, "search_models", lambda name: [model])

    results = ip.run_action("performerByName", {"name": "Chanel"})

    assert results == [{
        "name": "Chanel Preston",
        "url": "https://bdsmvilla.com/models/chanel-preston",
    }]


def test_stash_performer_by_url_and_fragment(monkeypatch):
    model = load("model.json")["data"]
    monkeypatch.setattr(ip, "fetch_model", lambda value: model)

    assert ip.run_action(
        "performerByURL",
        {"url": "https://bdsmvilla.com/models/chanel-preston"},
    )["name"] == "Chanel Preston"

    assert ip.run_action(
        "performerByFragment",
        {"url": "https://bdsmvilla.com/models/chanel-preston"},
    )["name"] == "Chanel Preston"


def test_gallery_fragment():
    album = load("album.json")["data"]
    fragment = ip.gallery_fragment(album)

    assert fragment["title"] == "Latina girl kidnapping"
    assert fragment["url"] == "https://bdsmvilla.com/album/60"
    assert fragment["date"] == "2026-07-07"
    assert fragment["details"] == "Kidnapping"
    assert fragment["image"].startswith("https://bdsmvilla.com/storage/photos/")
    assert [tag["name"] for tag in fragment["tags"]] == ["Latina Bondage Ass"]


def test_albums_search_and_gallery_actions(monkeypatch):
    albums = load("albums.json")
    album = load("album.json")["data"]
    monkeypatch.setattr(ip, "fetch_albums_page", lambda page=1: albums)
    monkeypatch.setattr(ip, "fetch_album", lambda value: album)

    matches = ip.search_albums("Chanel Preston bdsm")
    assert matches and matches[0]["id"] == 65

    by_url = ip.run_action(
        "galleryByURL", {"url": "https://bdsmvilla.com/album/60"})
    assert by_url["title"] == "Latina girl kidnapping"

    by_fragment = ip.run_action(
        "galleryByFragment", {"title": "Chanel Preston bdsm"})
    assert by_fragment["url"] == "https://bdsmvilla.com/album/60"


def test_index_entries(monkeypatch):
    monkeypatch.setattr(
        ip,
        "http_json",
        lambda url: {
            "data": [{
                "id": 1,
                "title": "Example",
                "path": "/video/1/example",
                "slug": "example",
            }]
        },
    )
    entries = ip._index_entries("https://bdsmvilla.com/", 20, 10, "scene")
    assert entries == [{
        "url": "https://bdsmvilla.com/video/1/example",
        "title": "Example",
    }]
