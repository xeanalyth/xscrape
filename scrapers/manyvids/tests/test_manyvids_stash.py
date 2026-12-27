import hashlib
import importlib.util
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location(
    "manyvids_scraper", ROOT / "manyvids_scraper.py")
mv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mv)

SCENE = {
    "id": 1234567,
    "title": "A Scene &amp; More",
    "description": "<p>Line one</p><p>line two</p>",
    "url": "/Video/1234567/a-scene-and-more",
    "launchDate": "2024-05-06T00:00:00.000Z",
    "screenshot": "https://cdn.example/scene.jpg",
    "tagList": [{"label": "Tag One"}, {"label": "Tag One"}],
    "model": {
        "displayName": "Alex Doe",
        "profileUrl": "/Profile/42/alex-doe",
    },
}


def load_definition():
    return yaml.safe_load((ROOT / "manyvids.yml").read_text(encoding="utf-8"))


def test_scene_search_does_not_return_images(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {
        "vids": [{
            "id": 1234567,
            "title": "A Scene",
            "slug": "a-scene",
        }]
    })
    results = mv.search_scenes("A Scene")
    assert results == [{
        "title": "A Scene",
        "url": "https://www.manyvids.com/Video/1234567/a-scene",
        "code": "1234567",
    }]
    assert "image" not in results[0]


def test_fetch_scene_returns_full_metadata(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {"data": SCENE})
    scene = mv.fetch_scene("https://www.manyvids.com/Video/1234567/a-scene")
    assert scene["title"] == "A Scene & More"
    assert scene["details"] == "Line one line two"
    assert scene["code"] == "1234567"
    assert scene["date"] == "2024-05-06"
    assert scene["image"] == "https://cdn.example/scene.jpg"
    assert scene["url"] == (
        "https://www.manyvids.com/Video/1234567/a-scene-and-more")
    assert [tag["name"] for tag in scene["tags"]] == ["Tag One"]
    assert scene["performers"] == [{
        "name": "Alex Doe",
        "urls": ["https://www.manyvids.com/Profile/42/alex-doe"],
    }]
    assert scene["studio"] == {
        "name": "Alex Doe",
        "url": "https://www.manyvids.com/Profile/42/alex-doe",
    }


def test_fetch_performer_maps_social_urls(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {"data": {
        "displayName": "Alex Doe",
        "legacyUserId": 42,
        "urlHandle": "alex-doe",
        "socLinkInstagram": "@alex",
        "socLinkTwitter": "https://twitter.com/alex",
        "location": "Texas",
        "hairColor": "Brown",
        "createdAt": "2020-01-02T00:00:00.000Z",
        "portrait": "https://cdn.example/alex.jpg",
        "description": "<p>Bio</p>",
    }})
    performer = mv.fetch_performer("https://www.manyvids.com/Profile/42/alex-doe")
    assert performer["name"] == "Alex Doe"
    assert performer["urls"] == [
        "https://www.manyvids.com/Profile/42/alex-doe/Store/Videos",
        "https://instagram.com/alex",
        "https://twitter.com/alex",
    ]
    assert performer["careerStart"] == "2020"


def test_fetch_performer_accepts_unwrapped_profile(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {
        "displayName": "Alex Doe",
        "legacyUserId": 42,
        "urlHandle": "alex-doe",
        "socLinkTwitter": "https://twitter.com/alex",
        "portrait": "https://cdn.example/alex.jpg",
    })
    performer = mv.fetch_performer("https://www.manyvids.com/Profile/42/alex-doe")
    assert performer["name"] == "Alex Doe"
    assert performer["urls"] == [
        "https://www.manyvids.com/Profile/42/alex-doe/Store/Videos",
        "https://twitter.com/alex",
    ]
    assert performer["image"] == "https://cdn.example/alex.jpg"


def test_fetch_performer_rejects_empty_payload(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {"data": None})
    with pytest.raises(mv.ScraperError, match="No ManyVids profile found"):
        mv.fetch_performer("https://www.manyvids.com/Profile/42/alex-doe")


def test_scene_error_carries_status(monkeypatch):
    def gone(url, proxy=None):
        raise mv.ScraperError(f"HTTP 410 for {url}", status=410)

    monkeypatch.setattr(mv, "http_json", gone)
    with pytest.raises(mv.ScraperError) as excinfo:
        mv.fetch_scene("https://www.manyvids.com/Video/1234567/gone")
    assert excinfo.value.status == 410


def test_scene_url_treats_gone_as_miss(monkeypatch):
    for status in (403, 404, 410):
        monkeypatch.setattr(
            mv, "fetch_scene",
            lambda value, status=status: (_ for _ in ()).throw(
                mv.ScraperError(f"HTTP {status}", status=status)))
        assert mv.stash_action(
            "sceneByURL",
            {"url": "https://www.manyvids.com/Video/1234567/gone"}) == {}


def test_fragment_search_skips_deleted_video(monkeypatch):
    monkeypatch.setattr(mv, "search_scenes", lambda title, limit=20: [
        {"title": "A Scene", "url": "https://www.manyvids.com/Video/1/gone"},
        {"title": "A Scene", "url": "https://www.manyvids.com/Video/2/live"},
    ])
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: (
        (_ for _ in ()).throw(mv.ScraperError("HTTP 410", status=410))
        if "/video/1" in url else {"data": {**SCENE, "id": 2}}))

    scene = mv.scene_from_fragment({"title": "A Scene"})

    assert scene["code"] == "2"


def test_fragment_search_keeps_real_errors(monkeypatch):
    monkeypatch.setattr(mv, "search_scenes", lambda title, limit=20: [
        {"title": "A Scene", "url": "https://www.manyvids.com/Video/1/a-scene"},
    ])
    monkeypatch.setattr(
        mv, "fetch_scene",
        lambda value: (_ for _ in ()).throw(mv.ScraperError("HTTP 503", status=503)))

    with pytest.raises(mv.ScraperError, match="503"):
        mv.scene_from_fragment({"title": "A Scene"})


def test_scene_actions_are_scripts():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert action in definition
    text = (ROOT / "manyvids.yml").read_text(encoding="utf-8")
    assert "scrapeJson" not in text
    assert "jsonScrapers" not in text



def test_fetch_post_maps_feed_response(monkeypatch):
    monkeypatch.setattr(mv, "http_json", lambda url, proxy=None: {
        "postId": 98765,
        "text": "Post title",
        "details": "<p>Post body</p>",
        "handle": "Alex Doe",
        "timestamp": "2024-05-06T12:00:00.000Z",
        "image": "/images/post.jpg",
    })
    post = mv.fetch_post("https://www.manyvids.com/Post/98765")
    assert post["title"] == "Post title"
    assert post["details"] == "Post body"
    assert post["code"] == "98765"
    assert post["url"] == "https://www.manyvids.com/Post/98765"
    assert post["date"] == "2024-05-06"
    assert post["performers"] == [{"name": "Alex Doe"}]
    assert post["studio"] == {"name": "Alex Doe (ManyVids)"}
    assert post["image"] == "https://www.manyvids.com/images/post.jpg"


def test_post_url_routes_to_feed_endpoint(monkeypatch):
    requested = []

    def fake_json(url, proxy=None):
        requested.append(url)
        return {"postId": 98765, "text": "Post title"}

    monkeypatch.setattr(mv, "http_json", fake_json)
    post = mv.stash_action(
        "sceneByURL", {"url": "https://www.manyvids.com/Post/98765"})
    assert post["title"] == "Post title"
    assert requested == ["https://api.manyvids.com/feed/posts/98765"]

def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["manyvids.yml", "manyvids_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_stash_result_maps_performer_fields():
    result = mv._stash_result({
        "name": "Alex Doe",
        "hairColor": "Brown",
        "careerStart": "2020",
    })
    assert result == {
        "name": "Alex Doe",
        "hair_color": "Brown",
        "career_start": "2020",
    }
