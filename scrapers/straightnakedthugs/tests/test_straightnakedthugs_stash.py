import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import straightnakedthugs_scraper as snt  # noqa: E402

PERFORMER_URL = "https://www.straightnakedthugs.com/models/alex-rikers"

NEXT_DATA = {
    "props": {
        "pageProps": {
            "model": {
                "name": "Alex Rikers",
                "slug": "alex-rikers",
                "thumb": "//c76b96f0df.mjedge.net/IndieBucks/alex_rikers.jpg",
                "extra_thumbnails": [],
                "bio": (
                    "Although he&#039;s straight, Alex loves to pleasure his "
                    "cock and work out some cum."
                ),
                "fields": [
                    ["Age", "21"],
                    ["Body", "Slim"],
                    ["Cut / Uncut", "Cut"],
                    ["Dick Size", "8.5"],
                    ["Hair", "Black"],
                    ["Height", "5&#039;9&quot;"],
                    ["Orientation", "Straight"],
                    ["Sexual Positions", "Top"],
                    ["Pubic", "Natural"],
                    ["Race", "White"],
                ],
            },
            "catalog": {"data": [], "total": 0, "per_page": 32, "page": 1},
        }
    }
}

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://www.straightnakedthugs.com/models/alex-rikers">
<meta property="og:image" content="//c76b96f0df.mjedge.net/IndieBucks/alex_rikers-700x0.jpg">
<meta property="og:url" content="https://www.straightnakedthugs.com/models/alex-rikers?nats=track">
<script id="__NEXT_DATA__" type="application/json">__MODEL_JSON__</script>
</head><body><h1>Alex Rikers</h1></body></html>
""".replace("__MODEL_JSON__", json.dumps(NEXT_DATA))

UNCAT_DATA = json.loads(json.dumps(NEXT_DATA))
UNCAT_DATA["props"]["pageProps"]["model"]["fields"] = [
    ["Cut / Uncut", "Uncut"],
    ["Hair", "Brown"],
    ["Height", "5'8\""],
    ["Race", "White"],
]
UNCAT_HTML = (
    '<html><head><link rel="canonical" '
    'href="https://www.straightnakedthugs.com/models/blinx">'
    '<script id="__NEXT_DATA__">'
    + json.dumps(UNCAT_DATA) + "</script></head></html>"
)

CATALOG_DATA = {
    "props": {
        "pageProps": {
            "contents": {
                "data": [
                    {
                        "models_slugs": [
                            {"name": "Alex Rikers", "slug": "alex-rikers"},
                            {"name": "Blinx", "slug": "blinx"},
                        ]
                    }
                ]
            }
        }
    }
}
CATALOG_HTML = (
    '<html><head><script id="__NEXT_DATA__">'
    + json.dumps(CATALOG_DATA) + "</script></head></html>"
)


def test_parse_performer():
    performer = snt.parse_performer(PERFORMER_HTML, PERFORMER_URL)
    assert performer["name"] == "Alex Rikers"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://c76b96f0df.mjedge.net/IndieBucks/alex_rikers-700x0.jpg")
    assert performer["gender"] == "Male"
    assert performer["hair_color"] == "Black"
    assert performer["height"] == "175 cm"
    assert performer["ethnicity"] == "White"
    assert performer["circumcised"] == "Cut"
    assert "Although he's straight" in performer["details"]
    assert "Age: 21" in performer["details"]
    assert "Dick Size: 8.5" in performer["details"]
    assert "Orientation: Straight" in performer["details"]


def test_parse_performer_uncut_and_height():
    performer = snt.parse_performer(
        UNCAT_HTML, "https://www.straightnakedthugs.com/models/blinx")
    assert performer["name"] == "Alex Rikers"
    assert performer["circumcised"] == "Uncut"
    assert performer["hair_color"] == "Brunette"
    assert performer["height"] == "173 cm"


def test_parse_performer_not_found():
    try:
        snt.parse_performer(
            "<html><title>Page Not Found | Straight Naked Thugs</title></html>",
            PERFORMER_URL)
    except snt.ScraperError as exc:
        assert exc.status == 404
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_performer_list():
    results = snt.parse_performer_list(CATALOG_HTML)
    assert results == [
        {"name": "Alex Rikers", "url": PERFORMER_URL},
        {"name": "Blinx", "url": "https://www.straightnakedthugs.com/models/blinx"},
    ]


def test_url_helpers():
    assert snt.is_performer_url(PERFORMER_URL)
    assert snt.is_performer_url(PERFORMER_URL + "?nats=track")
    assert not snt.is_performer_url(
        "https://www.straightnakedthugs.com/videos/test-scene")
    assert snt.performer_url_from("Alex Rikers") == PERFORMER_URL
    assert snt.performer_url_from(
        "https://www.straightnakedthugs.com/models/alex-rikers?nats=x"
    ) == PERFORMER_URL


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        snt, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    monkeypatch.setattr(
        snt, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    performer = snt.fetch_performer(PERFORMER_URL)
    assert performer["image"] == "data:image/jpeg;base64,AA=="


def test_fetch_performer_drops_failed_image(monkeypatch):
    monkeypatch.setattr(
        snt, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    monkeypatch.setattr(
        snt, "_image_data_url", lambda url, page_url, cache=None: None)
    performer = snt.fetch_performer(PERFORMER_URL)
    assert "image" not in performer


def test_search_performers_direct_slug(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return PERFORMER_HTML

    monkeypatch.setattr(snt, "http_text", fake_http)
    results = snt.search_performers("Alex Rikers")
    assert requested == [PERFORMER_URL]
    assert results[0]["name"] == "Alex Rikers"


def test_search_performers_miss(monkeypatch):
    def fake_http(url, proxy=None):
        raise snt.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(snt, "http_text", fake_http)
    assert snt.search_performers("Nobody Here") == []
    assert snt.performer_for_name("Nobody Here") is None


def test_stash_result_renames_urls():
    result = snt._stash_result({
        "name": "Alex Rikers",
        "url": PERFORMER_URL,
        "tags": [{"name": "big-dick"}],
    })
    assert result["urls"] == [PERFORMER_URL]
    assert result["tags"] == [{"name": "Big Dick"}]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
