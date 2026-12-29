import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import reptyle_scraper as ts  # noqa: E402

SCENE_URL = "https://www.teamskeet.com/movies/test-scene"
PERFORMER_URL = "https://www.teamskeet.com/models/riley-reid"
GROUP_URL = "https://www.teamskeet.com/series/exxxtrasmall"

SCENE_HTML = """
<html><head>
<link rel="canonical" href="https://www.teamskeet.com/movies/test-scene">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"VideoObject",
 "name":"Test Scene",
 "description":"<p>A test scene description.</p>",
 "thumbnailUrl":"https://img.psmcdn.net/test/thumb.jpg",
 "embedUrl":"https://iframe.videodelivery.net/ae4a683298878e5d0b125ccc1afd3ccc",
 "uploadDate":"2026-12-12T14:30:00",
 "actor":[{"@type":"Person","name":"Riley Reid",
           "url":"https://www.teamskeet.com/models/riley-reid"}],
 "genre":["Big Ass","Blowjob","null"]}
</script></head><body>
<a class="series-link" href="/series/exxxtrasmall">Exxxtra Small</a>
<ul class="tags meta-tags"><li class="tag">Blowjob</li></ul>
</body></html>
"""

SEARCH_HTML = """
<div class="rg-cell" hidden>
  <a class="vcard" href="/movies/test-scene">
    <div class="vcard-thumb">
      <img src="https://img.psmcdn.net/test/search.jpg" alt="Test Scene">
    </div>
    <div class="vcard-info">
      <div class="vcard-title">Test Scene</div>
      <div class="vcard-meta">
        <span class="vcard-series">Exxxtra Small</span>
        <span class="vcard-sep"></span>
        <span class="vcard-views">Riley Reid, Jane Doe</span>
      </div>
    </div>
  </a>
</div>
<a class="vcard" href="/movies/test-scene">
  <div class="vcard-title">Duplicate</div>
</a>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://www.teamskeet.com/models/riley-reid">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"ProfilePage",
 "mainEntity":{"@type":"Person","name":"Riley Reid",
 "url":"https://www.teamskeet.com/models/riley-reid",
 "image":"https://img.psmcdn.net/test/profile.jpg",
 "description":"Riley Reid"}}
</script></head><body>
<h1 class="mh-facts-name">Riley Reid</h1>
<div class="mh-fact"><span class="mh-fact-label">Hair</span>
  <span class="mh-fact-value">Brunette</span></div>
<div class="mh-fact"><span class="mh-fact-label">Ethnicity</span>
  <span class="mh-fact-value">Caucasian</span></div>
<div class="mh-fact"><span class="mh-fact-label">Nationality</span>
  <span class="mh-fact-value">American</span></div>
<div class="mh-fact"><span class="mh-fact-label">Measurements</span>
  <span class="mh-fact-value">34B-25-36</span></div>
<div class="mh-fact mh-fact--wide"><span class="mh-fact-label">Most Watched</span>
  <a class="mh-fact-value mh-fact-link" href="/movies/test-scene">Test Scene</a></div>
</body></html>
"""

PERFORMER_WITH_BIO_HTML = PERFORMER_HTML.replace(
    '"description":"Riley Reid"',
    '"description":"A long biography for Riley Reid."')

GROUP_HTML = """
<html><head>
<link rel="canonical" href="https://www.teamskeet.com/series/exxxtrasmall">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"CollectionPage",
 "name":"Exxxtra Small",
 "description":"Tiny teen series.",
 "url":"https://www.teamskeet.com/series/exxxtrasmall",
 "image":"https://img.psmcdn.net/test/series.jpg",
 "mainEntity":{"@type":"ItemList","numberOfItems":1,"itemListElement":[]}}
</script></head><body></body></html>
"""

MODEL_LIST_HTML = """
<a href="/models/malibu-angel" class="mcard">
  <div class="mcard-poster">
    <img src="https://img.psmcdn.net/test/malibu.jpg" alt="Malibu Angel">
  </div>
  <div class="mcard-cap"><div class="mcard-name">Malibu Angel</div></div>
</a>
"""


def test_parse_scene():
    scene = ts.parse_scene(SCENE_HTML, SCENE_URL)
    assert scene["title"] == "Test Scene"
    assert scene["code"] == "test-scene"
    assert scene["date"] == "2026-12-12"
    assert scene["image"] == "https://img.psmcdn.net/test/thumb.jpg"
    assert scene["studio"] == {
        "name": "Exxxtra Small",
        "url": "https://www.teamskeet.com/series/exxxtrasmall",
    }
    assert scene["performers"] == [{
        "name": "Riley Reid",
        "url": "https://www.teamskeet.com/models/riley-reid",
    }]
    assert scene["tags"] == [{"name": "Big Ass"}, {"name": "Blowjob"}]
    assert scene["details"] == "A test scene description."


def test_parse_scene_not_found():
    try:
        ts.parse_scene("<html><title>404 — Page Not Found</title></html>", SCENE_URL)
    except ts.ScraperError as exc:
        assert exc.status == 404
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_scene_list_includes_hidden_cards():
    scenes = ts.parse_scene_list(SEARCH_HTML)
    assert scenes == [{
        "title": "Test Scene",
        "url": SCENE_URL,
        "image": "https://img.psmcdn.net/test/search.jpg",
        "studio": {"name": "Exxxtra Small"},
        "performers": [{"name": "Riley Reid"}, {"name": "Jane Doe"}],
    }]


def test_parse_performer_facts_and_bio():
    performer = ts.parse_performer(PERFORMER_HTML, PERFORMER_URL)
    assert performer == {
        "name": "Riley Reid",
        "url": PERFORMER_URL,
        "image": "https://img.psmcdn.net/test/profile.jpg",
        "hair_color": "Brunette",
        "ethnicity": "Caucasian",
        "country": "US",
        "measurements": "34B-25-36",
    }
    with_bio = ts.parse_performer(PERFORMER_WITH_BIO_HTML, PERFORMER_URL)
    assert with_bio["details"] == "A long biography for Riley Reid."


def test_parse_performer_not_found():
    try:
        ts.parse_performer("<html><title>404 — Page Not Found</title></html>",
                           PERFORMER_URL)
    except ts.ScraperError as exc:
        assert exc.status == 404
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_model_list():
    assert ts.parse_model_list(MODEL_LIST_HTML) == [{
        "name": "Malibu Angel",
        "url": "https://www.teamskeet.com/models/malibu-angel",
        "image": "https://img.psmcdn.net/test/malibu.jpg",
    }]


def test_parse_group():
    group = ts.parse_group(GROUP_HTML, GROUP_URL)
    assert group == {
        "name": "Exxxtra Small",
        "synopsis": "Tiny teen series.",
        "url": GROUP_URL,
        "front_image": "https://img.psmcdn.net/test/series.jpg",
        "studio": {"name": "TeamSkeet"},
    }


def test_clean_title_strips_site_and_resolution():
    assert ts.clean_title(
        "TeamSkeet - Test Scene - 1080p.mp4") == "Test Scene"
    assert ts.clean_title(
        "Test Scene | TeamSkeet.com Porn Video") == "Test Scene"


def test_url_helpers():
    assert ts.is_scene_url(SCENE_URL)
    assert ts.is_performer_url(PERFORMER_URL)
    assert ts.is_group_url(GROUP_URL)
    assert not ts.is_scene_url(PERFORMER_URL)
    assert ts.scene_url_from("test-scene") == SCENE_URL
    assert ts.performer_url_from("Riley Reid") == PERFORMER_URL
    assert ts.series_url_from("exxxtrasmall") == GROUP_URL
    assert ts.series_url_from(GROUP_URL) == GROUP_URL


def test_search_performers_direct_slug(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return PERFORMER_HTML

    monkeypatch.setattr(ts, "http_text", fake_http)
    results = ts.search_performers("Riley Reid")
    assert requested == [PERFORMER_URL]
    assert results[0]["name"] == "Riley Reid"


def test_search_performers_sitemap_fallback(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        if url.endswith("/models/riley-reid"):
            raise ts.ScraperError("HTTP 404", status=404)
        if url.endswith("/sitemap.xml"):
            return ("<urlset><url><loc>"
                    "https://www.teamskeet.com/models/rileyreid"
                    "</loc></url></urlset>")
        if url.endswith("/models/rileyreid"):
            return PERFORMER_HTML
        raise AssertionError(url)

    monkeypatch.setattr(ts, "http_text", fake_http)
    monkeypatch.setattr(ts, "_sitemap_model_caches", {})
    results = ts.search_performers("Riley Reid")
    assert results[0]["name"] == "Riley Reid"
    assert requested[0] == PERFORMER_URL
    assert any(url.endswith("/sitemap.xml") for url in requested)


def test_search_scenes_builds_search_url(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return SEARCH_HTML

    monkeypatch.setattr(ts, "http_text", fake_http)
    results = ts.search_scenes("Test Scene", limit=2)
    assert requested == ["https://www.teamskeet.com/search?filter=Test+Scene"]
    assert len(results) == 1


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(ts, "http_text", lambda url, proxy=None, referer=None: SCENE_HTML)
    monkeypatch.setattr(
        ts, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    scene = ts.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,AA=="


def test_stash_result_renames_urls_and_normalises_tags():
    result = ts._stash_result({
        "title": "Test",
        "url": SCENE_URL,
        "studio": {"name": "Exxxtra Small", "url": GROUP_URL},
        "performers": [{"name": "Riley Reid", "url": PERFORMER_URL}],
        "tags": [{"name": "big-ass"}, {"name": "blowjob"}],
    })
    assert result["urls"] == [SCENE_URL]
    assert result["studio"]["urls"] == [GROUP_URL]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]
    assert result["tags"] == [{"name": "Big Ass"}, {"name": "Blowjob"}]



def test_parse_scene_other_network_domain():
    html = SCENE_HTML.replace(
        "https://www.teamskeet.com", "https://www.mylf.com")
    scene = ts.parse_scene(html, "https://www.mylf.com/movies/test-scene")
    assert scene["url"] == "https://www.mylf.com/movies/test-scene"
    assert scene["studio"]["url"] == "https://www.mylf.com/series/exxxtrasmall"


def test_url_helpers_preserve_host():
    url = "https://www.mylf.com/movies/doctor"
    assert ts.scene_url_from(url) == url
    assert ts.performer_url_from(
        "https://www.badmilfs.com/models/some-model"
    ) == "https://www.badmilfs.com/models/some-model"
    assert ts.series_url_from(
        "https://www.freeuse.com/series/some-series"
    ) == "https://www.freeuse.com/series/some-series"

def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_parse_series_list_catalog():
    markup = (Path(__file__).parent / "fixtures" / "series_index.html").read_text(
        encoding="utf-8")
    series = ts.parse_series_list(markup)
    assert [item["slug"] for item in series] == [
        "exxxtrasmall", "bad-milfs", "bffs", "teamskeet-singles"]
    assert series[0]["name"] == "Exxxtra Small"
    assert series[0]["scene_count"] == 596
    assert series[0]["url"] == "https://www.teamskeet.com/series/exxxtrasmall"
    assert series[0]["image"].startswith("https://imgt.psmcdn.net/")
    assert series[1]["name"] == "BadMilfs"
    assert series[3]["name"] == "TeamSkeet Singles"


def test_parse_umbrella_studios():
    markup = (Path(__file__).parent / "fixtures" / "series_premium.html").read_text(
        encoding="utf-8")
    studios = ts.parse_umbrella_studios(markup)
    assert [item["name"] for item in studios] == [
        "TeamSkeet", "FamilyStrokes", "MYLF", "Swappz", "FreeUse", "Pervz"]
    assert studios[2]["domain"] == "mylf.com"
    assert all(item.get("logo") for item in studios)


def test_fetch_substudios_parses_series_page(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return (Path(__file__).parent / "fixtures" /
                "series_index.html").read_text(encoding="utf-8")

    monkeypatch.setattr(ts, "http_text", fake_http)
    results = ts.fetch_substudios()
    assert requested == ["https://www.teamskeet.com/series"]
    assert results[0]["name"] == "Exxxtra Small"


def test_fetch_umbrella_studios_parses_premium_page(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return (Path(__file__).parent / "fixtures" /
                "series_premium.html").read_text(encoding="utf-8")

    monkeypatch.setattr(ts, "http_text", fake_http)
    results = ts.fetch_umbrella_studios()
    assert requested == ["https://www.teamskeet.com/series/premium"]
    assert [item["name"] for item in results] == [
        "TeamSkeet", "FamilyStrokes", "MYLF", "Swappz", "FreeUse", "Pervz"]


def test_scene_studio_uses_series_catalog_canonical_name():
    html = SCENE_HTML.replace(
        '<a class="series-link" href="/series/exxxtrasmall">Exxxtra Small</a>',
        '<a class="series-link" href="/series/bad-milfs">BadMilfs</a>')
    scene = ts.parse_scene(html, SCENE_URL)
    assert scene["studio"] == {
        "name": "BadMilfs",
        "url": "https://www.teamskeet.com/series/bad-milfs",
    }


def test_fixture_scene_parser():
    markup = (Path(__file__).parent / "fixtures" / "scene.html").read_text(
        encoding="utf-8")
    scene = ts.parse_scene(
        markup,
        "https://www.teamskeet.com/movies/"
        "anti-horny-spray-goes-wrong-they-cant-stop-fucking")
    assert scene["title"] == "Anti-Horny Spray Goes Wrong: They Can’t Stop Fucking"
    assert scene["studio"] == {
        "name": "MYLF Singles",
        "url": "https://www.teamskeet.com/series/mylf-singles-ts",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Kayla Summers", "Serena Hill"]
    assert "Blowjob" in [tag["name"] for tag in scene["tags"]]
    assert scene["date"] == "2026-12-27"


def test_fixture_performer_parser():
    markup = (Path(__file__).parent / "fixtures" / "performer.html").read_text(
        encoding="utf-8")
    performer = ts.parse_performer(markup, PERFORMER_URL)
    assert performer["name"] == "Riley Reid"
    assert performer["country"] == "US"
    assert performer["measurements"] == "34B-25-36"
    assert performer["details"].startswith("What can be said")


def test_manifest_metadata_and_series_trigger_words():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    for word in ("Reptyle", "TeamSkeet", "Team Skeet", "ExxxtraSmall",
                 "Exxxtra Small", "FamilyStrokes", "Family Strokes",
                 "AnalMom", "Anal Mom", "PervMom", "Perv Mom",
                 "Shoplyfter", "Shoplyfter Mylf", "StepSiblings",
                 "Step Siblings"):
        assert f'  - "{word}"\n' in manifest, word
    lower = manifest.casefold()
    for name in ts.TEAMSKEET_SERIES.values():
        assert name.casefold() in lower, name
    assert (ROOT / "yt_dlp_plugins" / "extractor" / "reptyle.py").is_file()
