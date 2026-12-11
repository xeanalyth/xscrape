import base64
import hashlib
import importlib.util
import io
import json
import re
import sys
import urllib.parse
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "12milf_scraper.py"
SPEC = importlib.util.spec_from_file_location("twelvemilf_scraper", SCRAPER)
twelvemilf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(twelvemilf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
ACTOR_HTML = (FIXTURES / "actor.html").read_text(encoding="utf-8")
ACTORS_JSON = json.loads((FIXTURES / "actors.json").read_text(encoding="utf-8"))

SCENE_URL = "https://www.12milf.com/helena-prices-steamy-solo-show/"
ACTOR_URL = "https://www.12milf.com/actor/helena-price/"
TITLE = "Helena Price\u2019s Steamy Solo Show"
POSTER = (
    "https://12milf.com/video-images/"
    "27d3cd69-d428-4a45-bec9-ab3b307f89ce/poster.jpg")

# Small synthetic copy of the site's timezone-gate document.  The real page is
# 1.2 KB, sets tm_ads_visitor_timezone and reloads.
GATE_HTML = """<!DOCTYPE html>
<html><head><title>Pagina laden</title>
<script>document.cookie="tm_ads_visitor_timezone=Europe/Berlin;path=/";
window.location.reload();</script></head>
<body><p>Pagina laden</p></body></html>"""


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv("TWELVEMILF_PROXY", "socks5://user:pass@proxy:1080")
    assert twelvemilf._proxy() == "socks5h://user:pass@proxy:1080"


def test_normalize_url_forces_www():
    assert twelvemilf.normalize_url(
        "https://12milf.com/fr/slug/") == (
            "https://www.12milf.com/fr/slug/")
    assert twelvemilf.normalize_url(
        "www.12milf.com/slug/") == "https://www.12milf.com/slug/"


def test_timezone_gate_detection():
    assert twelvemilf.is_timezone_gate(GATE_HTML)
    assert not twelvemilf.is_timezone_gate(SCENE_HTML)
    assert not twelvemilf.is_timezone_gate("")
    # A full page mentioning the cookie is not a gate.
    assert not twelvemilf.is_timezone_gate(
        "<html><body>" + "x" * 9000 + "tm_ads_visitor_timezone</body></html>")


def test_http_text_retries_gate_with_curl_cffi(monkeypatch):
    calls = []

    def fake_urllib(url, proxy, accept, referer):
        calls.append(("urllib", url))
        return GATE_HTML

    def fake_curl_cffi(url, accept, referer, proxy=None):
        calls.append(("curl_cffi", url))
        return SCENE_HTML

    monkeypatch.setattr(twelvemilf, "_urllib_text", fake_urllib)
    monkeypatch.setattr(twelvemilf, "_curl_cffi_text", fake_curl_cffi)
    monkeypatch.setattr(twelvemilf, "_proxy", lambda: None)

    assert twelvemilf.http_text("https://12milf.com/slug/") == SCENE_HTML
    assert calls == [
        ("urllib", "https://www.12milf.com/slug/"),
        ("curl_cffi", "https://www.12milf.com/slug/"),
    ]


def test_http_text_raises_if_gate_persists(monkeypatch):
    monkeypatch.setattr(
        twelvemilf, "_urllib_text",
        lambda *args, **kwargs: GATE_HTML)
    monkeypatch.setattr(
        twelvemilf, "_curl_cffi_text",
        lambda *args, **kwargs: GATE_HTML)
    monkeypatch.setattr(twelvemilf, "_proxy", lambda: None)

    with pytest.raises(twelvemilf.ScraperError, match="timezone gate"):
        twelvemilf.http_text(SCENE_URL)


def test_headers_send_timezone_cookie():
    headers = twelvemilf._headers(twelvemilf.HTML_ACCEPT)
    assert headers["Cookie"] == "tm_ads_visitor_timezone=Europe/Berlin"
    assert "Chrome/131" in headers["User-Agent"]


def test_parse_duration():
    assert twelvemilf._parse_duration("P0DT0H8M7S") == 487
    assert twelvemilf._parse_duration("08:07") == 487
    assert twelvemilf._parse_duration("1:02:03") == 3723
    assert twelvemilf._parse_duration("") is None


def test_parse_scene():
    scene = twelvemilf.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == TITLE
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-10-23"
    assert scene["image"] == POSTER
    assert scene["duration"] == 487
    assert scene["studio"] == {"name": "12MILF"}
    assert scene["details"].startswith(
        "Get ready for a wild ride as the gorgeous brunette milf")
    assert scene["details"].endswith("desires right in front of you!")
    assert scene["performers"] == [
        {"name": "Helena Price", "url": ACTOR_URL},
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names[:4] == ["Big Ass", "Brunette", "Female Orgasm", "HD Porn"]
    assert "all natural" in tag_names
    assert "Helena Price" not in tag_names
    assert "12MILF" not in tag_names


def test_parse_scene_requires_html():
    with pytest.raises(twelvemilf.ScraperError):
        twelvemilf.parse_scene("", SCENE_URL)


def test_player_sources_are_decoded_and_sorted():
    formats, poster = twelvemilf.player_from_page(SCENE_HTML)

    assert poster == POSTER
    assert [fmt["height"] for fmt in formats] == [240, 360, 480, 720]
    assert [fmt["format_id"] for fmt in formats] == [
        "240p", "360p", "480p", "720p"]
    for fmt in formats:
        assert fmt["url"].startswith("https://stream.12milf.com/")
        assert "play_%dp.mp4" % fmt["height"] in fmt["url"]
        assert "token=HS256-" in fmt["url"]
        assert "expires=" in fmt["url"]
        assert fmt["ext"] == "mp4"


def test_decode_player_payload_handles_entities():
    player_html = (
        '<video poster="https://12milf.com/poster.jpg">'
        '<source src="https://stream.12milf.com/x/play_240p.mp4'
        '?token=abc&#038;expires=1" label="240p" type="video/mp4" />'
        "</video>")
    payload = urllib.parse.urlencode({
        "post_id": "123",
        "type": "video",
        "tag": player_html,
    })
    encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
    iframe = (
        "https://www.12milf.com/wp-content/plugins/clean-tube-player/public/"
        "player-x.php?q=" + urllib.parse.quote(encoded))

    decoded = twelvemilf.decode_player_payload(iframe)
    assert 'label="240p"' in decoded
    assert "&expires=1" in decoded
    formats, poster = twelvemilf.parse_player_sources(decoded)
    assert formats[0]["height"] == 240
    assert formats[0]["url"].endswith("?token=abc&expires=1")
    assert poster == "https://12milf.com/poster.jpg"


def test_decode_player_payload_rejects_garbage():
    assert twelvemilf.decode_player_payload(
        "https://www.12milf.com/wp-content/plugins/clean-tube-player/public/"
        "player-x.php?q=not-used") == ""


def test_parse_scene_list():
    scenes = twelvemilf.parse_scene_list(SEARCH_HTML)

    assert scenes == [{
        "title": TITLE,
        "url": SCENE_URL,
        "image": POSTER,
        "duration": 487,
    }]


@pytest.mark.parametrize("raw,expected", [
    ("Title - 12milf.com", "Title"),
    ("Title | 12MILF", "Title"),
    ("Title - MILF PORN and PORNO movies and sex videos", "Title"),
    ("Title.12milf.com.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX"),
])
def test_clean_title(raw, expected):
    assert twelvemilf.clean_title(raw) == expected


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = twelvemilf.parse_scene_list(SEARCH_HTML)
    assert twelvemilf.pick_best_scene(scenes, TITLE.lower()) is scenes[0]
    assert twelvemilf.pick_best_scene(scenes, "unrelated title") is scenes[0]
    assert twelvemilf.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        twelvemilf, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        twelvemilf, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert twelvemilf.scene_for_title(scenes[0]["title"]) == {
        "title": "Full", "url": scenes[0]["url"]}


def test_scene_for_title_relaxes_missing_apostrophe(monkeypatch):
    calls = []

    def fake_search(query, limit=20):
        calls.append(query)
        if query.casefold() == "helena":
            return [{
                "title": TITLE,
                "url": SCENE_URL,
                "image": POSTER,
                "duration": 487,
            }]
        return [{
            "title": "Her stepmother wants to join",
            "url": "https://www.12milf.com/her-stepmother-wants-to-join/",
        }]

    monkeypatch.setattr(twelvemilf, "search_scenes", fake_search)
    monkeypatch.setattr(
        twelvemilf, "fetch_scene",
        lambda url: {"title": "Helena Price\u2019s Steamy Solo Show", "url": url})

    result = twelvemilf.scene_for_title("Helena Prices Steamy Solo Show")
    assert result == {"title": TITLE, "url": SCENE_URL}
    assert calls[0] == "Helena Prices Steamy Solo Show"
    assert calls[1] == "helena"


def test_scene_for_title_does_not_return_unrelated(monkeypatch):
    unrelated = [{
        "title": "Her stepmother wants to join",
        "url": "https://www.12milf.com/her-stepmother-wants-to-join/",
    }]
    monkeypatch.setattr(
        twelvemilf, "search_scenes", lambda query, limit=20: unrelated)
    assert twelvemilf.scene_for_title("Totally different movie") is None


def test_title_match_score():
    assert twelvemilf.title_match_score(TITLE, TITLE) == 1.0
    assert twelvemilf.title_match_score(
        "Helena Prices Steamy Solo Show", TITLE) >= 0.75
    assert twelvemilf.title_match_score("Something else", TITLE) == 0.0


def test_parse_performer_uses_url_slug_when_page_is_generic():
    performer = twelvemilf.parse_performer(ACTOR_HTML, ACTOR_URL)

    assert performer == {"name": "Helena Price", "url": ACTOR_URL}


def test_performer_url_from():
    assert twelvemilf.performer_url_from("Helena Price") == ACTOR_URL
    assert twelvemilf.performer_url_from("/actor/helena-price/") == ACTOR_URL
    assert twelvemilf.performer_url_from(ACTOR_URL) == ACTOR_URL
    assert twelvemilf.performer_url_from(
        "https://www.12milf.com/?actors=helena-price") == ACTOR_URL


def test_search_performers_uses_rest_api(monkeypatch):
    seen = {}

    def fake_http_json(url, proxy=None):
        seen["url"] = url
        return ACTORS_JSON

    monkeypatch.setattr(twelvemilf, "http_json", fake_http_json)
    performers = twelvemilf.search_performers("Helena Price")

    assert performers == [{"name": "Helena Price", "url": ACTOR_URL}]
    assert "wp-json/wp/v2/actors" in seen["url"]
    assert "search=Helena+Price" in seen["url"]


def test_search_performers_falls_back_to_actor_url(monkeypatch):
    def fail(url, proxy=None):
        raise twelvemilf.ScraperError("HTTP 429", status=429)

    monkeypatch.setattr(twelvemilf, "http_json", fail)
    monkeypatch.setattr(
        twelvemilf, "fetch_performer",
        lambda value: {"name": "Helena Price", "url": ACTOR_URL})
    assert twelvemilf.search_performers("Helena Price") == [
        {"name": "Helena Price", "url": ACTOR_URL}]


def test_fetch_scene_uses_normalized_url(monkeypatch):
    seen = {}

    def fake_http_text(url, proxy=None, accept=None, referer=None):
        seen.update(url=url, referer=referer)
        return SCENE_HTML

    monkeypatch.setattr(twelvemilf, "http_text", fake_http_text)
    scene = twelvemilf.fetch_scene("12milf.com/helena-prices-steamy-solo-show/")

    assert scene["title"] == TITLE
    assert seen["url"] == SCENE_URL
    assert seen["referer"] == "https://www.12milf.com/"


def test_fetch_performer_prefers_actor_api(monkeypatch):
    monkeypatch.setattr(
        twelvemilf, "_actor_api",
        lambda slug: {"name": "Helena Price", "url": ACTOR_URL})
    monkeypatch.setattr(
        twelvemilf, "http_text",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("page should not be fetched")))
    assert twelvemilf.fetch_performer(ACTOR_URL) == {
        "name": "Helena Price", "url": ACTOR_URL}


def test_stash_action_scene_by_url(monkeypatch):
    monkeypatch.setattr(twelvemilf, "fetch_scene", lambda url: {"url": url})
    assert twelvemilf.stash_action(
        "sceneByURL", {"url": SCENE_URL}) == {"url": SCENE_URL}


def test_stash_action_performer_by_fragment(monkeypatch):
    monkeypatch.setattr(
        twelvemilf, "performer_for_name", lambda name: {"name": name})
    assert twelvemilf.stash_action(
        "performerByFragment", {"name": "Helena Price"}) == {
            "name": "Helena Price"}


def test_stash_protocol(monkeypatch, capsys):
    monkeypatch.setattr(
        twelvemilf, "fetch_scene", lambda url: {"title": "Scene", "url": url})
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert twelvemilf.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == {"title": "Scene", "urls": [SCENE_URL]}


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["12milf.yml", "12milf_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
