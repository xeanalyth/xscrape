import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import nastyclub_scraper as nc  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
HUB_URL = (
    "https://nastyclub.com/video/"
    "busty-italian-star-marica-chanelle-real-pov-private-action-her-little-secrets"
)
CHANNEL_URL = (
    "https://cuckold.xxx/video/"
    "indecent-riverside-proposition-18yo-pawg-nellia-nell-takes-bbc-and-"
    "leaves-cuck-boyfriend-unfazed"
)


def feed_rows():
    return nc._rows_from_csv((FIXTURES / "feed.csv").read_text(encoding="utf-8"))


def row_for(scene_id):
    return next(row for row in feed_rows() if row["id"] == scene_id)


def test_feed_rows_parse():
    rows = feed_rows()

    assert {row["id"] for row in rows} == {"112", "984", "871"}
    assert rows[0]["id"] == "984"
    assert rows[0]["duration"] == "3568"


def test_to_scene_resolves_channel_studio():
    scene = nc.to_scene(row_for("984"), "cuckold.xxx")

    assert scene["urls"] == [CHANNEL_URL]
    assert scene["studio"] == {
        "name": "Cuckold XXX",
        "parent": {"name": "Nasty Club"},
    }
    assert scene["date"] == "2026-12-10"
    assert scene["duration"] == 3568
    assert scene["title"].startswith("Indecent Riverside Proposition")
    assert [p["name"] for p in scene["performers"]] == [
        "Terry Banks", "Nellia Nell", "Andrew",
    ]
    assert {"name": "Cuckold"} in scene["tags"]
    assert scene["image"].startswith("https://kvs.nasty.club/")


def test_to_scene_without_channel_uses_network_studio():
    scene = nc.to_scene(row_for("112"), None)

    assert scene["studio"] == {"name": "Nasty Club"}
    assert scene["urls"] == [HUB_URL]


def test_scene_from_url_uses_feed_and_channel_map(monkeypatch):
    monkeypatch.setattr(nc, "_feeds", {nc.HUB_ALIASES[0]: feed_rows()})
    monkeypatch.setattr(nc, "_channel_ids", {"984": "cuckold.xxx", "871": "pickup.club"})

    scene = nc.scene_from_url(CHANNEL_URL)

    assert scene is not None
    assert scene["urls"] == [CHANNEL_URL]
    assert scene["studio"]["name"] == "Cuckold XXX"


def test_scene_from_page_fallback(monkeypatch):
    html = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(nc, "http_text", lambda url, **kwargs: html)
    monkeypatch.setattr(nc, "_feeds", {nc.HUB_ALIASES[0]: []})
    monkeypatch.setattr(nc, "_channel_ids", {})

    scene = nc.scene_from_url(HUB_URL)

    assert scene is not None
    assert scene["title"] == (
        "Busty Italian Star Marica Chanelle & Real POV Private Action"
    )
    assert scene["studio"] == {"name": "Nasty Club"}
    assert scene["image"].startswith("https://kvs.nasty.club/")
    assert [p["name"] for p in scene["performers"]] == [
        "Charlie Dean", "Marica Chanelle",
    ]
    assert {"name": "Big Tits"} in scene["tags"]
    assert "intimate private session" in scene["details"]


def test_scene_from_fragment_returns_none_without_match(monkeypatch):
    monkeypatch.setattr(nc, "scene_search", lambda query, limit=10: [])

    assert nc.scene_from_fragment({"title": "No such scene"}) is None


def test_scene_from_fragment_requires_close_match(monkeypatch):
    monkeypatch.setattr(nc, "scene_search", lambda query, limit=10: [
        {"title": "A completely different scene", "urls": ["x"]},
    ])

    assert nc.scene_from_fragment({"title": "Some title"}) is None


def test_match_score_prefers_prefix_over_containment():
    assert nc.match_score(
        "Busty German MILF Kathy Deep",
        "Busty German MILF Kathy Deep & Michael Fly Pick Up Latina Jogger",
    ) > nc.match_score(
        "Busty German MILF Kathy Deep",
        "Caught Fucking a Watermelon! Busty German MILF Kathy Deep Prepares Femdom",
    )


def test_scene_from_fragment_uses_url(monkeypatch):
    fragment = {"title": "Scene"}
    monkeypatch.setattr(nc, "scene_from_url", lambda url: fragment)

    assert nc.scene_from_fragment({"urls": [CHANNEL_URL]}) == fragment


def test_slug_and_host_helpers():
    assert nc.slug_from_url(CHANNEL_URL) == (
        "indecent-riverside-proposition-18yo-pawg-nellia-nell-takes-bbc-and-"
        "leaves-cuck-boyfriend-unfazed"
    )
    assert nc.host("https://www.mature.club/video/x") == "mature.club"
    assert nc.slug_from_url("https://mature.club/girl/1") is None


def test_clean_title_strips_filename_noise():
    assert nc.clean_title(
        "Busty_German_MILF_Kathy_Deep_720p.mp4") == (
            "Busty German MILF Kathy Deep"
        )


def test_stash_result_normalises_tags():
    result = nc._stash_result({"tags": ["big_ass", {"name": "pov"}]})

    assert result["tags"] == [{"name": "Big Ass"}, {"name": "POV"}]
