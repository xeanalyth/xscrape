import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

fx = importlib.import_module("xnxx_scraper")


FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return handle.read()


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

    monkeypatch.setenv("XNXX_PROXY", "socks5h://user:pass@proxy:1080")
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
        fx.urllib.request, "proxy_bypass", lambda host: host == "www.xnxx.com"
    )
    monkeypatch.setattr(fx, "_urllib_text", lambda url, proxy: f"proxy={proxy}")

    assert fx.http_text("https://www.xnxx.com/video-1ivs5yd9/x") == "proxy=None"


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(fx, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_text", lambda url, proxy: f"proxy={proxy}")

    assert (
        fx.http_text("https://www.xnxx.com/video-1ivs5yd9/x")
        == "proxy=http://cli:1080"
    )


def test_proxy_used_when_not_bypassed(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(fx.urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(fx.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(fx, "_curl_text", lambda url, proxy: f"proxy={proxy}")

    assert (
        fx.http_text("https://www.xnxx.com/video-1ivs5yd9/x")
        == "proxy=http://proxy:8080"
    )


def test_video_id_from_url_embed_and_bare_id():
    assert (
        fx.video_id_from(
            "https://www.xnxx.com/video-1ivs5yd9/step_dad_proves_i_m_not_a_lesbian"
        )
        == "1ivs5yd9"
    )
    assert (
        fx.video_id_from("https://www.xnxx.com/embedframe/1ivs5yd9") == "1ivs5yd9"
    )
    assert fx.video_id_from("1ivs5yd9") == "1ivs5yd9"


def test_video_url_is_canonical():
    assert (
        fx.video_url("https://www.xnxx.com/video-1ivs5yd9/anything")
        == "https://www.xnxx.com/video-1ivs5yd9/x"
    )
    assert fx.video_url("1ivs5yd9") == "https://www.xnxx.com/video-1ivs5yd9/x"


def test_video_id_from_rejects_other_sites():
    with pytest.raises(fx.ScraperError):
        fx.video_id_from("https://example.com/video-1ivs5yd9/x")
    with pytest.raises(fx.ScraperError):
        fx.video_id_from("https://www.xnxx.com/pornstar/alex_adams69")


def test_scene_fragment_from_full_page():
    fragment = fx.parse_scene(load("video.html"), "https://www.xnxx.com/video-1ivs5yd9/x")

    assert fragment["title"] == "Step Dad Proves I'm Not A Lesbian - FamilyTherapy"
    assert fragment["date"] == "2026-10-04"
    assert fragment["url"] == (
        "https://www.xnxx.com/video-1ivs5yd9/"
        "step_dad_proves_i_m_not_a_lesbian_-_familytherapy"
    )
    assert fragment["studio"] == {
        "name": "Alex Adams",
        "url": "https://www.xnxx.com/porn-maker/alex_adams",
    }
    assert fragment["performers"] == [
        {"name": "Alex Adams"},
        {"name": "Myra Moans"},
    ]
    assert {"name": "facial"} in fragment["tags"]
    assert {"name": "POV"} in fragment["tags"]
    assert fragment["image"].startswith("https://thumb-cdn77.xnxx-cdn.com/")
    # The JSON-LD description is just the title, so it is not copied to details.
    assert "details" not in fragment


def test_scene_fragment_decodes_html_entities():
    fragment = fx.parse_scene(load("video_no_sponsor.html"))

    assert fragment["title"].startswith(
        '"Before telling your father that you a gay we need to test it".'
    )
    assert fragment["studio"]["name"] == "Sex Associates"
    assert fragment["performers"] == [
        {"name": "Sofie Lund"},
        {"name": "Otto Holm"},
    ]
    assert fragment["date"] == "2024-12-03"


def test_scene_fragment_uses_visible_description(monkeypatch):
    markup = (
        '<html><head><meta property="og:title" content="Title" />'
        '<meta property="og:url" content="https://www.xnxx.com/video-abc123/x" />'
        "</head><body>"
        '<p class="metadata-row video-description">A real description.</p>'
        "</body></html>"
    )
    fragment = fx.parse_scene(markup)
    assert fragment["details"] == "A real description."


def test_scene_fragment_without_title_raises():
    with pytest.raises(fx.ScraperError):
        fx.parse_scene("<html><body>nothing</body></html>")


def test_performer_fragment_from_profile_page():
    fragment = fx.parse_performer(
        load("performer.html"), "https://www.xnxx.com/pornstar/alex_adams69"
    )

    assert fragment["name"] == "Alex Adams"
    assert fragment["url"] == "https://www.xnxx.com/pornstar/alex_adams69"
    assert fragment["gender"] == "Male"
    assert fragment["image"].startswith("https://profile-cdn77.xnxx-cdn.com/")


def test_performer_fragment_requires_profile_data():
    with pytest.raises(fx.ScraperError):
        fx.parse_performer(load("video.html"))


def test_performer_id_from_url_and_slug():
    assert fx.performer_id_from("https://www.xnxx.com/pornstar/alex_adams69") == (
        "alex_adams69"
    )
    assert fx.performer_id_from("alex_adams69") == "alex_adams69"


def test_performer_id_from_invalid_value():
    with pytest.raises(fx.ScraperError):
        fx.performer_id_from("https://www.xnxx.com/video-1ivs5yd9/x")


def test_search_results_parse():
    results = fx.parse_search(load("search.html"))

    assert len(results) == 20
    assert results[0]["title"].startswith('"Before telling your father')
    assert results[0]["url"] == (
        "https://www.xnxx.com/video-1dmi7x4d/"
        "_before_telling_your_father_that_you_a_gay_we_need_to_test_it_."
        "_stepmom_wants_to_check_if_i_am_gay"
    )
    assert results[0]["image"].startswith("https://thumb-cdn77.xnxx-cdn.com/")


def test_search_results_respect_limit():
    results = fx.parse_search(load("search.html"), limit=3)
    assert len(results) == 3


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Step Dad Proves I'm Not A Lesbian - FamilyTherapy - XNXX.COM - XXX Videos.mp4",
            "Step Dad Proves I'm Not A Lesbian - FamilyTherapy",
        ),
        ("XNXX.com - Title [1ivs5yd9].mp4", "Title"),
        ("Title (xnxx.com).mp4", "Title"),
        ("Title [XNXX] XXX Videos.mp4", "Title"),
        ("Mila [Full HD].mp4", "Mila [Full HD]"),
        ("C:\\media\\Title - XNXX.COM.mp4", "Title"),
    ],
)
def test_clean_title_strips_site_and_download_noise(raw, expected):
    assert fx.clean_title(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Title [1ivs5yd9].mp4", "1ivs5yd9"),
        ("1ivs5yd9_Title.mp4", "1ivs5yd9"),
        ("video-s88cb15 title.mp4", "s88cb15"),
        ("Title 2024.mp4", None),
        ("Mila [Full HD].mp4", None),
        ("Title [12345678].mp4", None),
        ("Perfect_Scene.mp4", None),
    ],
)
def test_filename_video_id(raw, expected):
    assert fx.filename_video_id(raw) == expected


def test_normalize_title_ignores_case_punctuation_and_entities():
    assert fx.normalize_title("Mila Pie - Blonde Babe") == "mila pie blonde babe"
    assert fx.normalize_title("  ROCK & ROLL  ") == "rock and roll"
    assert fx.normalize_title('"Before telling your father"') == (
        "before telling your father"
    )


def test_pick_best_prefers_exact_title():
    results = [
        {"title": "Mila Pie"},
        {"title": "Mila Pie - Blonde Babe In White Shirt"},
        {"title": "Mila Pie - Blonde Babe In White Shirt 2"},
    ]
    assert fx.pick_best(results, "mila pie - blonde babe in white shirt")["title"] == (
        "Mila Pie - Blonde Babe In White Shirt"
    )


def test_pick_best_returns_none_for_no_results():
    assert fx.pick_best([], "anything") is None


def test_scene_for_filename_uses_embedded_id(monkeypatch):
    seen = {}

    def fake_fetch(value):
        seen["value"] = value
        return {"title": "From id"}

    monkeypatch.setattr(fx, "fetch_video", fake_fetch)
    monkeypatch.setattr(
        fx, "scene_for_title", lambda title: pytest.fail("title search used")
    )

    fragment = fx.scene_for_filename("Title [1ivs5yd9].mp4")
    assert fragment == {"title": "From id"}
    assert seen["value"] == "1ivs5yd9"


def test_scene_for_filename_falls_back_to_title(monkeypatch):
    def fail_fetch(value):
        raise fx.ScraperError("gone")

    monkeypatch.setattr(fx, "fetch_video", fail_fetch)
    monkeypatch.setattr(fx, "scene_for_title", lambda title: {"title": title})

    assert fx.scene_for_filename("Title [1ivs5yd9].mp4") == {
        "title": "Title [1ivs5yd9].mp4"
    }


def test_scene_for_title_loads_best_match(monkeypatch):
    results = [
        {"title": "Something Else", "url": "https://www.xnxx.com/video-aaaaaaaa/x"},
        {"title": "Wanted", "url": "https://www.xnxx.com/video-bbbbbbbb/x"},
    ]
    seen = {}

    def fake_fetch(value):
        seen["value"] = value
        return {"title": "Wanted", "url": value}

    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: results)
    monkeypatch.setattr(fx, "fetch_video", fake_fetch)

    fragment = fx.scene_for_title("Wanted - XNXX.COM - XXX Videos.mp4")
    assert fragment["title"] == "Wanted"
    assert seen["value"] == "https://www.xnxx.com/video-bbbbbbbb/x"


def test_scene_for_title_falls_back_to_search_fragment(monkeypatch):
    results = [
        {"title": "Wanted", "url": "https://www.xnxx.com/video-bbbbbbbb/x", "image": "i"},
    ]

    def fail_fetch(value):
        raise fx.ScraperError("blocked")

    monkeypatch.setattr(fx, "search_videos", lambda title, limit=20: results)
    monkeypatch.setattr(fx, "fetch_video", fail_fetch)

    assert fx.scene_for_title("Wanted") == {
        "title": "Wanted",
        "url": "https://www.xnxx.com/video-bbbbbbbb/x",
        "image": "i",
    }


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(fx, "fetch_video", lambda value: {"title": "Scene"})

    fragment = fx.stash_action(
        "sceneByURL", {"url": "https://www.xnxx.com/video-1ivs5yd9/x"}
    )
    assert fragment == {"title": "Scene"}


def test_stash_scene_by_name_enriches_best_match(monkeypatch):
    results = [
        {"title": "Another Video", "url": "https://www.xnxx.com/video-aaaaaaaa/x"},
        {
            "title": "Wanted Video",
            "url": "https://www.xnxx.com/video-bbbbbbbb/wanted_video",
            "image": "thumb",
        },
    ]
    seen = {}

    def fake_fetch(value):
        seen["value"] = value
        return {
            "title": "Wanted Video",
            "url": value,
            "details": "Full description.",
            "performers": [{"name": "Alex Adams"}],
            "tags": [{"name": "POV"}],
        }

    monkeypatch.setattr(fx, "search_videos", lambda name, limit=20: results)
    monkeypatch.setattr(fx, "fetch_video", fake_fetch)

    output = fx.stash_action("sceneByName", {"name": "Wanted Video"})

    assert len(output) == 2
    assert output[0] == results[0]
    assert output[1]["details"] == "Full description."
    assert output[1]["performers"] == [{"name": "Alex Adams"}]
    assert seen["value"] == "https://www.xnxx.com/video-bbbbbbbb/wanted_video"


def test_stash_scene_by_name_keeps_card_when_detail_fetch_fails(monkeypatch):
    results = [
        {
            "title": "Wanted Video",
            "url": "https://www.xnxx.com/video-bbbbbbbb/x",
            "image": "thumb",
        }
    ]

    def fail_fetch(value):
        raise fx.ScraperError("blocked")

    monkeypatch.setattr(fx, "search_videos", lambda name, limit=20: results)
    monkeypatch.setattr(fx, "fetch_video", fail_fetch)

    assert fx.stash_action("sceneByName", {"name": "Wanted Video"}) == results


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    seen = {}

    def fake_fetch(value):
        seen["value"] = value
        return {"title": "Scene"}

    monkeypatch.setattr(fx, "fetch_video", fake_fetch)

    fragment = fx.stash_action(
        "sceneByFragment", {"files": [{"path": "/media/Scene [1ivs5yd9].mp4"}]}
    )
    assert fragment == {"title": "Scene"}
    assert seen["value"] == "1ivs5yd9"


def test_stash_scene_by_query_fragment_prefers_url(monkeypatch):
    monkeypatch.setattr(fx, "fetch_video", lambda value: {"title": "From URL"})
    monkeypatch.setattr(
        fx, "scene_for_filename", lambda value: pytest.fail("filename lookup used")
    )

    fragment = fx.stash_action(
        "sceneByQueryFragment",
        {"url": "https://www.xnxx.com/video-1ivs5yd9/x", "title": "ignored"},
    )
    assert fragment == {"title": "From URL"}


def test_stash_performer_by_fragment_needs_url(monkeypatch):
    monkeypatch.setattr(
        fx, "fetch_performer", lambda value: {"name": "Alex Adams"}
    )

    assert fx.stash_action("performerByFragment", {"name": "Alex Adams"}) == {}
    assert fx.stash_action(
        "performerByFragment",
        {"url": "https://www.xnxx.com/pornstar/alex_adams69"},
    ) == {"name": "Alex Adams"}


def test_stash_unknown_action_raises():
    with pytest.raises(fx.ScraperError):
        fx.stash_action("somethingElse", {})
