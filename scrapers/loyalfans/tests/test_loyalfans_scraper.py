import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "loyalfans_scraper.py"
SPEC = importlib.util.spec_from_file_location("loyalfans_scraper", SCRAPER)
lf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lf)

POST = {
    "slug": "forget-diamonds-1850281518583",
    "title": "Forget diamonds..",
    "content": "A pillow is really a girl&#39;s best friend. 😏<br />More.",
    "post_type_label": "video",
    "created_at": {"date": "2026-12-08 05:00:35"},
    "labels": [{"name": "Media"}, {"name": "Cosplay"}],
    "hashtags": [{"name": "media"}, "Pillow"],
    "video_object": {
        "poster": "https://cdn2.loyalfans.com/poster.jpg",
        "duration": 20,
    },
    "owner": {
        "name": "CosplayCougar",
        "display_name": "Cosplay Cougar",
        "slug": "cosplaycougar",
    },
}

PROFILE = {
    "name": "CosplayCougar",
    "display_name": "Cosplay Cougar",
    "slug": "cosplaycougar",
    "bio": "Pillow humper.",
    "profile_photo": {"images": {
        "medium": "https://cdn2.loyalfans.com/medium.jpg",
        "original": "https://cdn2.loyalfans.com/original.jpg",
    }},
}


def test_parse_scene_url_forms():
    for url in (
        "https://www.loyalfans.com/cosplaycougar/video/forget-diamonds-1",
        "https://loyalfans.com/cosplaycougar/post/forget-diamonds-1/",
    ):
        parsed = lf.parse_scene_url(url)
        assert parsed["creator"] == "cosplaycougar"
        assert parsed["slug"] == "forget-diamonds-1"
        assert parsed["url"].startswith("https://www.loyalfans.com/")


def test_parse_scene_url_rejects_non_scene_paths():
    assert lf.parse_scene_url("https://www.loyalfans.com/cosplaycougar") is None
    assert lf.parse_scene_url("https://example.com/a/video/b") is None


def test_post_to_scene_maps_public_fields():
    scene = lf.post_to_scene(
        POST, "https://www.loyalfans.com/cosplaycougar/video/forget-diamonds-1")
    assert scene["title"] == "Forget diamonds.."
    assert scene["code"] == "forget-diamonds-1850281518583"
    assert scene["date"] == "2026-12-08"
    assert scene["duration"] == 20
    assert scene["image"] == "https://cdn2.loyalfans.com/poster.jpg"
    assert scene["details"] == "A pillow is really a girl's best friend. 😏 More."
    assert [t["name"] for t in scene["tags"]] == ["Media", "Cosplay", "Pillow"]
    assert scene["performers"] == [{
        "name": "Cosplay Cougar",
        "urls": ["https://www.loyalfans.com/cosplaycougar"],
    }]
    assert scene["studio"]["name"] == "Cosplay Cougar"


def test_post_without_title_falls_back_to_content():
    post = dict(POST, title="", content="Hello there")
    scene = lf.post_to_scene(post, "https://www.loyalfans.com/a/video/b")
    assert scene["title"] == "Hello there"


def test_performer_to_fragment():
    fragment = lf.performer_to_fragment(PROFILE)
    assert fragment["name"] == "Cosplay Cougar"
    assert fragment["urls"] == ["https://www.loyalfans.com/cosplaycougar"]
    assert fragment["details"] == "Pillow humper."
    assert fragment["image"] == "https://cdn2.loyalfans.com/original.jpg"
    assert fragment["aliases"] == ["CosplayCougar"]


def test_stash_result_renames_url_keys():
    result = lf._stash_result({
        "url": "https://www.loyalfans.com/a",
        "studio": {"url": "https://www.loyalfans.com/a"},
        "tags": [{"name": "Media", "url": "https://x"}],
    })
    assert result["urls"] == ["https://www.loyalfans.com/a"]
    assert result["studio"]["urls"] == ["https://www.loyalfans.com/a"]
    assert result["tags"] == [{"name": "Media"}]


def test_scene_fragment_uses_urls(monkeypatch):
    seen = {}

    def fake_fetch(url):
        seen["url"] = url
        return {"title": "Forget diamonds.."}

    monkeypatch.setattr(lf, "fetch_scene", fake_fetch)

    result = lf.stash_action(
        "sceneByFragment",
        {"urls": ["https://www.loyalfans.com/cosplaycougar/video/x"]})

    assert result == {"title": "Forget diamonds.."}
    assert seen["url"] == "https://www.loyalfans.com/cosplaycougar/video/x"


def test_scene_query_fragment_without_url_is_empty(monkeypatch):
    def fail(url):
        raise AssertionError("no fetch expected")

    monkeypatch.setattr(lf, "fetch_scene", fail)

    assert lf.stash_action("sceneByQueryFragment", {"title": "x"}) == {}
    assert lf.stash_action("sceneByFragment", {}) == {}
