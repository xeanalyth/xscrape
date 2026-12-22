import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import indexxx_scraper as ix  # noqa: E402

PERFORMER_URL = "https://www.indexxx.com/m/leyla-morgan"

PERFORMER_HTML = """
<html><head>
<title>Leyla Morgan - model profile - indexxx.com</title>
<link rel="canonical" href="https://www.indexxx.com/m/leyla-morgan">
<meta name="description" content="The model portfolio of Leyla Morgan.">
<meta name="keywords" content="Leyla Morgan, Kimberley, Leila, photos, galleries, gallery">
<meta property="og:title" content="Leyla Morgan">
<meta property="og:url" content="https://www.indexxx.com/m/leyla-morgan">
<meta property="og:image" content="https://img.indexxx.com/images/models/leyla-morgan-1040094.jpg">
<meta property="profile:gender" content="female">
</head><body>
<div itemscope itemtype="http://schema.org/Person">
  <div id="modelTitleSection">
    <h1 id="model-name" itemprop="name">Leyla Morgan</h1>
    <span class="flag-badge me-1" title="United Kingdom">
      <img alt="United Kingdom" src="/static/flagicons-7.5.0/4x3/gb.svg">
    </span>
  </div>
  <img class="model-img modelImg" itemprop="image" alt="Leyla Morgan"
       src="https://img.indexxx.com/images/models/leyla-morgan-1040094.jpg">
  <span class="alias">Mara</span>
  <span class="alias">Leyla Morgan</span>
</div>
<div id="tagBox" class="tagsPanel">
  <div class="box-title">Tags</div>
  <div class="box-body"><ul class="list-inline tagList">
    <li><a href="/tags/608/1987/">1987</a></li>
    <li><a href="/tags/1323/34a/">34a</a></li>
    <li><a href="/tags/2263/5ft7in/">5ft7in</a></li>
    <li><a href="/tags/13040/action-a2m/">a2m</a></li>
    <li><a href="/tags/11947/hair-length-long/">hair.length=long</a></li>
    <li><a href="/tags/1384/interracial/">interracial</a></li>
    <li><a href="/tags/30/brunette/">brunette</a></li>
    <li><a href="/tags/1222/country-uk/">country=uk</a></li>
    <li><a href="/tags/66/brown-eyes/">brown.eyes</a></li>
    <li><a href="/tags/12857/genre-sph/">sph</a></li>
    <li><a href="/tags/12016/breast-size-34a/">breast.size=34a</a></li>
    <li><a href="/tags/11922/height-5ft7in/">height=5ft7in</a></li>
    <li><a href="/tags/200/birth-date-1987-02-16/">birth.date=1987.02.16</a></li>
    <li><a href="/tags/201/tattoo/">tattoo</a></li>
    <li><a href="/tags/202/piercing/">piercing</a></li>
  </ul></div>
</div>
<div class="model-snippet-box">
  <div class="box-title">Submitted Model Info</div>
  <div class="box-body"><div class="modelNote"><p>
    Birth date: February 16, 1987<br>
    Nationality: British<br>
    Breasts: 34A natural<br>
    Height: 5'.7 "<br>
    Eyes: Blue<br>
    Hair: Brown<br>
    Tattoos: None<br>
    Piercings: None
  </p></div></div>
</div>
</body></html>
"""

PERFORMER_FACTS_ONLY_HTML = """
<html><head>
<link rel="canonical" href="https://www.indexxx.com/m/leah-l-amour">
<meta name="keywords" content="Leah L'amour, photos, galleries, gallery">
<meta property="og:title" content="Leah L'amour">
<meta property="profile:gender" content="female">
</head><body>
<h1 id="model-name" itemprop="name">Leah L'amour</h1>
<span class="flag-badge" title="United States"></span>
<div id="tagBox"><ul>
  <li><a href="/tags/1/blonde/">blonde</a></li>
  <li><a href="/tags/2/birth-year-1952/">birth.year=1952</a></li>
  <li><a href="/tags/3/height-5ft3in/">height=5ft3in</a></li>
  <li><a href="/tags/4/country-usa/">country=usa</a></li>
  <li><a href="/tags/5/breast-size-36e/">breast.size=36e</a></li>
</ul></div>
<div class="modelNote"><p>Birth date: March 4, 1952<br>Weight: 120 lbs<br>
  Tattoos: small flower<br>Ethnicity: Caucasian</p></div>
</body></html>
"""

SEARCH_HTML = """
<html><body>
<h2>Search Results</h2>
<h3>Models found</h3>
<div class="floatingElementsContainer">
  <div class="modelPanel card border-0 text-center align-items-center">
    <div class="d-flex card-img"><a href="/m/leyla-morgan" itemprop="image">
      <img src="https://img.indexxx.com/thumb.jpg" alt="Leyla Morgan"></a></div>
    <div class="justify-content-center"><a class="modelLink3" itemprop="url"
      href="/m/leyla-morgan"><span itemprop="name">Leyla Morgan (Kimberley, Leila)</span></a></div>
  </div>
</div>
<h3>Models with similar names found</h3>
<div class="floatingElementsContainer">
  <div class="modelPanel card border-0 text-center align-items-center">
    <div class="d-flex card-img"><a href="/m/leela-martin" itemprop="image">
      <img src="https://img.indexxx.com/thumb2.jpg" alt="Leela Martin"></a></div>
    <div class="justify-content-center"><a class="modelLink3" itemprop="url"
      href="/m/leela-martin"><span itemprop="name">Leela Martin</span></a></div>
  </div>
</div>
<h3>Search usage</h3>
<div class="modelPanel card border-0 text-center align-items-center">
  <div><a class="modelLink3" href="/m/popular-model"><span itemprop="name">Popular Model</span></a></div>
</div>
</body></html>
"""


def test_parse_performer():
    performer = ix.parse_performer(PERFORMER_HTML, PERFORMER_URL)
    assert performer["name"] == "Leyla Morgan"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://img.indexxx.com/images/models/leyla-morgan-1040094.jpg")
    assert performer["gender"] == "Female"
    assert performer["birthdate"] == "1987-02-16"
    assert performer["country"] == "GB"
    assert performer["hair_color"] == "Brunette"
    assert performer["eye_color"] == "Brown"
    assert performer["height"] == "170 cm"
    assert performer["measurements"] == "34A"
    assert performer["tattoos"] == "Yes"
    assert performer["piercings"] == "Yes"
    aliases = [part.strip() for part in performer["aliases"].split(",")]
    assert "Kimberley" in aliases
    assert "Leila" in aliases
    assert "Mara" in aliases
    assert "Leyla Morgan" not in aliases
    assert "photos" not in aliases


def test_parse_performer_submitted_facts_fallback():
    performer = ix.parse_performer(
        PERFORMER_FACTS_ONLY_HTML,
        "https://www.indexxx.com/m/leah-l-amour")
    assert performer["name"] == "Leah L'amour"
    assert performer["gender"] == "Female"
    assert performer["birthdate"] == "1952-03-04"
    assert performer["country"] == "US"
    assert performer["hair_color"] == "Blonde"
    assert performer["height"] == "160 cm"
    assert performer["weight"] == "54 kg"
    assert performer["measurements"] == "36E"
    assert performer["ethnicity"] == "Caucasian"
    assert performer["tattoos"] == "small flower"


def test_parse_performer_not_found():
    try:
        ix.parse_performer(
            "<html><title>404 - Page Not Found</title></html>", PERFORMER_URL)
    except ix.ScraperError as exc:
        assert exc.status == 404
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_search_performers():
    results = ix.parse_search_performers(SEARCH_HTML)
    assert results == [
        {
            "name": "Leyla Morgan",
            "url": PERFORMER_URL,
            "aliases": "Kimberley, Leila",
        },
        {
            "name": "Leela Martin",
            "url": "https://www.indexxx.com/m/leela-martin",
        },
    ]


def test_url_helpers_and_legacy_url():
    assert ix.is_performer_url(PERFORMER_URL)
    assert ix.is_performer_url(
        "https://www.indexxx.com/models/98640/leyla-morgan/")
    assert not ix.is_performer_url("https://www.indexxx.com/search/?query=x")
    assert ix.performer_url_from("Leyla Morgan") == PERFORMER_URL
    assert ix.performer_url_from(
        "https://www.indexxx.com/models/98640/leyla-morgan/") == PERFORMER_URL


def test_country_and_height_helpers():
    assert ix._country_code("United Kingdom") == "GB"
    assert ix._country_code("ukraine") == "UA"
    assert ix._country_code("American") == "US"
    assert ix._parse_height("5ft7in") == "170 cm"
    assert ix._parse_height("5'.7 \"") == "170 cm"
    assert ix._parse_weight("120 lbs") == "54 kg"


def test_challenge_detection():
    assert ix._looks_like_challenge(
        "<html><head><title>Just a moment...</title></head></html>")
    assert ix._looks_like_challenge(
        "<html><head><title>Attention Required! | Cloudflare</title></head></html>")
    assert not ix._looks_like_challenge(
        "<html><head><title>Leyla Morgan - model profile</title></head></html>")


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        ix, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    monkeypatch.setattr(
        ix, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    performer = ix.fetch_performer(PERFORMER_URL)
    assert performer["image"] == "data:image/jpeg;base64,AA=="


def test_fetch_performer_drops_blocked_image(monkeypatch):
    monkeypatch.setattr(
        ix, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    monkeypatch.setattr(
        ix, "_image_data_url", lambda url, page_url, cache=None: None)
    performer = ix.fetch_performer(PERFORMER_URL)
    assert "image" not in performer


def test_search_performers_direct_slug(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return PERFORMER_HTML

    monkeypatch.setattr(ix, "http_text", fake_http)
    results = ix.search_performers("Leyla Morgan")
    assert requested == [PERFORMER_URL]
    assert results[0]["name"] == "Leyla Morgan"
    assert "image" not in results[0]


def test_search_performers_falls_back_to_site_search(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        if url.endswith("/m/leyla-morgan"):
            raise ix.ScraperError("HTTP 404", status=404)
        if "/search/?" in url:
            return SEARCH_HTML
        if url.endswith("/m/leyla-morgan"):
            return PERFORMER_HTML
        raise AssertionError(url)

    monkeypatch.setattr(ix, "http_text", fake_http)
    results = ix.search_performers("Leyla Morgan")
    assert results[0]["name"] == "Leyla Morgan"
    assert any("/search/?" in url for url in requested)


def test_performer_for_name_hydrates_best_search_result(monkeypatch):
    def fake_http(url, proxy=None):
        if url.endswith("/m/leyla-morgan"):
            return PERFORMER_HTML
        if "/search/?" in url:
            return SEARCH_HTML
        raise AssertionError(url)

    monkeypatch.setattr(ix, "http_text", fake_http)
    monkeypatch.setattr(
        ix, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    performer = ix.performer_for_name("Leyla Morgan")
    assert performer["name"] == "Leyla Morgan"
    assert performer["birthdate"] == "1987-02-16"


def test_stash_result_renames_urls():
    result = ix._stash_result({
        "name": "Leyla Morgan",
        "url": PERFORMER_URL,
        "tags": [{"name": "big-ass"}],
    })
    assert result["urls"] == [PERFORMER_URL]
    assert result["tags"] == [{"name": "Big Ass"}]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
