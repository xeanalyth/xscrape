import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "hotguysfuck_scraper",
    Path(__file__).parents[1] / "hotguysfuck_scraper.py",
)
hgf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hgf)

VIDEO_URL = (
    "https://www.hotguysfuck.com/video/"
    "levi-carter-has-an-after-hours-hookup-with-sienna-harper"
)

VIDEO = {
    "id": 4621,
    "mainPhoto": "https://cdn.example/main.jpg",
    "title": "Levi Carter has an after-hours hookup with Sienna Harper.",
    "slug": "levi-carter-has-an-after-hours-hookup-with-sienna-harper",
    "duration": "12:04",
    "dateRelease": "2026-12-04",
    "description": "An after-hours hookup.",
    "models": [
        {
            "id": 791,
            "name": "Levi Carter",
            "slug": "levi-carter",
            "avatar": "https://cdn.example/levi.webp",
        },
        {
            "id": 796,
            "name": "Sienna Harper",
            "slug": "sienna-harper",
            "avatar": "https://cdn.example/sienna.webp",
        },
    ],
    "tags": [{"name": "After Hours"}, {"name": "Office"}],
}

SEARCH = {
    "videos": {
        "data": [
            {
                "id": 4621,
                "mainPhoto": "https://cdn.example/small.jpg",
                "title": VIDEO["title"],
                "slug": VIDEO["slug"],
                "duration": "12:04",
                "dateRelease": "Dec 04",
                "models": VIDEO["models"],
            },
            {
                "id": 9999,
                "mainPhoto": "https://cdn.example/other.jpg",
                "title": "Unrelated scene",
                "slug": "unrelated-scene",
                "duration": "5:00",
                "dateRelease": "Aug 14",
                "models": [],
            },
        ]
    }
}


def test_scene_from_video():
    scene = hgf.parse_scene_payload({"video": VIDEO})

    assert scene["title"] == VIDEO["title"]
    assert scene["code"] == "4621"
    assert scene["date"] == "2026-12-04"
    assert scene["duration"] == 724
    assert scene["url"] == VIDEO_URL
    assert scene["studio"]["name"] == "Hot Guys Fuck"
    assert [p["name"] for p in scene["performers"]] == [
        "Levi Carter",
        "Sienna Harper",
    ]
    assert [tag["name"] for tag in scene["tags"]] == ["After Hours", "Office"]


def test_search_omits_partial_dates():
    scenes = hgf.parse_search_payload(SEARCH)

    assert len(scenes) == 2
    # "Dec 04" has no year, so the search result must not claim a date.
    assert "date" not in scenes[0]
    assert scenes[0]["url"] == VIDEO_URL
    assert scenes[1]["code"] == "9999"


def test_clean_title():
    assert hgf.clean_title(
        "Levi Carter has an after-hours hookup with Sienna Harper - "
        "HotGuysFuck.com.mp4"
    ) == "Levi Carter has an after-hours hookup with Sienna Harper"


def test_fragment_fetches_full_scene(monkeypatch):
    calls = []

    def fake_json(url, proxy=None):
        calls.append(url)
        if "/api/search-all" in url:
            return SEARCH
        if "/api/video" in url:
            return {"video": VIDEO}
        raise AssertionError(url)

    monkeypatch.setattr(hgf, "http_json", fake_json)
    scene = hgf.stash_action(
        "sceneByFragment",
        {"title": "Levi Carter has an after-hours hookup with Sienna Harper.mp4"},
    )

    assert scene["date"] == "2026-12-04"
    assert scene["details"] == "An after-hours hookup."
    assert any("/api/video" in url for url in calls)


def test_stash_protocol_error_returns_empty(monkeypatch, capsys):
    def fail(url):
        raise hgf.ScraperError("no api")

    monkeypatch.setattr(hgf, "fetch_scene", fail)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": VIDEO_URL})))

    assert hgf.main(["--stash", "sceneByURL"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "no api" in captured.err


MODEL_DATA = {
    "profileName": "Collin Simpson",
    "squareAvatar": "https://cdn.example/collin.webp",
    "aboutMe": "A model bio.",
    "physic": {
        "heightData": {"feet": 5, "inches": 10},
        "weight": 205,
        "sexString": "male",
    },
    "location": "Arizona, USA",
}

MODEL_PAGE = (
    '<script id="__NEXT_DATA__" type="application/json">'
    + json.dumps({"props": {"pageProps": {"dehydratedState": {
        "queries": [{"state": {"data": MODEL_DATA}}]}}}})
    + "</script>"
)


def test_performer_from_model():
    performer = hgf._performer_from_model(
        MODEL_DATA, "https://www.hotguysfuck.com/model/collin-simpson")
    assert performer["name"] == "Collin Simpson"
    assert performer["url"].endswith("/model/collin-simpson")
    assert performer["height"] == "178"
    assert performer["weight"] == "93"
    assert performer["country"] == "US"
    assert performer["gender"] == "male"


def test_fetch_performer_parses_next_data(monkeypatch):
    monkeypatch.setattr(hgf, "http_text", lambda url, **kwargs: MODEL_PAGE)
    performer = hgf.fetch_performer(
        "https://www.hotguysfuck.com/model/collin-simpson")
    assert performer["name"] == "Collin Simpson"


def test_search_performers(monkeypatch):
    monkeypatch.setattr(hgf, "http_json", lambda url, proxy=None: {
        "videos": {"data": [{
            "name": "Collin Simpson",
            "slug": "collin-simpson",
            "avatar": "https://cdn.example/collin.webp",
        }]}
    })
    performers = hgf.search_performers("Collin")
    assert performers == [{
        "name": "Collin Simpson",
        "url": "https://www.hotguysfuck.com/model/collin-simpson",
        "image": "https://cdn.example/collin.webp",
    }]


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["hotguysfuck.yml", "hotguysfuck_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
