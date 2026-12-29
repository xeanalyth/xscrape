"""Tests for the xscrape-owned Aylo catalogue client."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import aylo_api
import aylo_util


def scene_api():
    return {
        "type": "scene",
        "id": 12345,
        "title": "A Scene Title",
        "brand": "brazzers",
        "dateReleased": "2024-02-03T04:05:06+0000",
        "description": "First   line\n\n Second line ",
        "actors": [
            {
                "id": 555,
                "name": "Jane Doe",
                "gender": "Female",
                "brand": "actorsandtags",
                "aliases": ["Jane D.", "Jane Doe"],
            }
        ],
        "tags": [
            {"id": 90, "name": "Athletic"},
            {"id": 999, "name": "Big Tits"},
            {"id": 777},
        ],
        "images": {
            "poster": [{"xx": {"url": "https://img.test/poster/m=abc/1.jpg"}}],
        },
        "videos": {"mediabook": {"length": 1450}},
        "collections": [{"name": "Studio Name"}],
        "brandMeta": {"displayName": "Parent Network"},
        "parent": {
            "type": "movie",
            "id": 99,
            "title": "A Movie",
            "brand": "brazzers",
            "dateReleased": "2024-01-01T00:00:00+0000",
            "description": "Movie synopsis",
            "images": {"cover": [{"xx": {"url": "https://img.test/cover.jpg"}}]},
            "collections": [{"name": "Movie Studio"}],
            "brandMeta": {"displayName": "Parent Network"},
        },
        "timeTags": [{"id": 90, "name": "Athletic", "startTime": 60}],
    }


def test_slugify_matches_the_lodash_port():
    assert aylo_util.slugify("She's Gonna Squirt") == "shes-gonna-squirt"
    assert aylo_util.slugify("JugFuckers") == "jug-fuckers"
    assert aylo_util.slugify("WhyNotBy") == "why-not-by"
    assert aylo_util.slugify("Brazzers  Live") == "brazzers-live"


def test_dig_tries_tuple_alternatives():
    payload = {"images": {"cover": [{"xl": {"url": "x"}}]}}
    assert aylo_util.dig(
        payload, "images", ("poster", "cover"), 0, ("xx", "xl"), "url") == "x"
    assert aylo_util.dig(payload, "images", "missing", default="fallback") == (
        "fallback")


def test_normalise_search_query_strips_downloader_noise():
    assert aylo_util.normalise_search_query(
        "12345 - My Scene 1080p.x265.mp4") == "My Scene"
    assert aylo_util.normalise_search_query(
        "My Scene - XXX Videos") == "My Scene"
    assert aylo_util.normalise_search_query("  My   Scene  ") == "My Scene"


def test_guess_country_handles_us_states_and_demonyms():
    assert aylo_util.guess_country("Miami, Florida") == "USA"
    assert aylo_util.guess_country("Los Angeles, CA") == "USA"
    assert aylo_util.guess_country("Prague, Czech") == "Czech Republic"
    assert aylo_util.guess_country("Somewhere") == "Somewhere"


def test_to_scraped_scene_converts_api_fields(monkeypatch):
    monkeypatch.setattr(
        aylo_api, "full_size", lambda url, **kwargs: url.replace("/m=abc", ""))
    scene = aylo_api.to_scraped_scene(scene_api(), site_key="brazzers")

    assert scene["title"] == "A Scene Title"
    assert scene["code"] == "12345"
    assert scene["date"] == "2024-02-03"
    assert scene["urls"] == [
        "https://www.brazzers.com/scene/12345/a-scene-title"]
    assert scene["details"] == "First line\n\nSecond line"
    assert scene["image"] == "https://img.test/poster/1.jpg"
    assert scene["duration"] == 1450
    assert scene["studio"] == {
        "name": "Studio Name",
        "parent": {"name": "Parent Network"},
    }
    assert scene["performers"][0]["name"] == "Jane Doe"
    assert scene["performers"][0]["urls"] == [
        "https://www.brazzers.com/model/555/jane-doe"]
    assert scene["tags"] == [
        {"name": "Athletic Woman"},
        {"name": "Big Tits"},
    ]
    assert scene["groups"][0]["name"] == "A Movie"


def test_to_scraped_performer_converts_units_and_country():
    performer = aylo_api.to_scraped_performer(
        {
            "id": 777,
            "name": "Jane Doe",
            "gender": "Female",
            "brand": "actorsandtags",
            "aliases": ["Jane D.", "Jane Doe"],
            "bio": "A bio",
            "height": 70,
            "weight": 154,
            "birthday": "1990-05-06T00:00:00+0000",
            "birthPlace": "Miami, Florida",
            "measurements": "34DD-24-35",
            "images": {
                "master_profile": {
                    "1": {
                        "xx": {"url": "https://img.test/a.jpg"},
                        "sm": {"url": "https://img.test/a-sm.jpg"},
                    },
                    "2": {
                        "xx": {"url": "https://img.test/b.jpg"},
                    },
                }
            },
            "tags": [{"id": 125, "name": "Black Hair"}],
        },
        site="danejones",
    )

    assert performer["aliases"] == "Jane D."
    assert performer["height"] == "178"
    assert performer["weight"] == "70"
    assert performer["birthdate"] == "1990-05-06"
    assert performer["country"] == "USA"
    assert performer["images"] == [
        "https://img.test/a.jpg", "https://img.test/b.jpg"]
    assert performer["tags"] == [{"name": "Black Hair (Female)"}]
    assert performer["urls"] == [
        "https://www.danejones.com/model/777/jane-doe"]


def test_to_scraped_performer_rejects_a_non_performer():
    with pytest.raises(ValueError):
        aylo_api.to_scraped_performer({"brand": "brazzers", "type": "scene"})


def test_to_scraped_scene_reads_dict_keyed_poster(monkeypatch):
    monkeypatch.setattr(aylo_api, "full_size", lambda url, **kwargs: url)
    payload = scene_api()
    payload["images"] = {"poster": {"0": {
        "sm": {"url": "https://img.test/dict-sm.jpg"},
        "xs": {"url": "https://img.test/dict-xs.jpg"},
    }}}
    scene = aylo_api.to_scraped_scene(payload, site_key="brazzers")
    assert scene["image"] == "https://img.test/dict-sm.jpg"


def test_to_scraped_group_uses_cover_then_poster(monkeypatch):
    monkeypatch.setattr(aylo_api, "full_size", lambda url, **kwargs: url)
    group = aylo_api.to_scraped_group(scene_api()["parent"])
    assert group["name"] == "A Movie"
    assert group["front_image"] == "https://img.test/cover.jpg"


def test_to_scraped_group_reads_dict_keyed_cover(monkeypatch):
    monkeypatch.setattr(aylo_api, "full_size", lambda url, **kwargs: url)
    payload = scene_api()["parent"]
    payload["images"] = {"cover": {"0": {
        "xx": {"url": "https://img.test/dict-cover.jpg"}}}}
    group = aylo_api.to_scraped_group(payload)
    assert group["front_image"] == "https://img.test/dict-cover.jpg"
    assert group["date"] == "2024-01-01"
    assert group["urls"] == ["https://www.brazzers.com/movie/99/a-movie"]


def test_token_cache_persists_and_refreshes(tmp_path, monkeypatch):
    token_file = tmp_path / "aylo_tokens.json"
    monkeypatch.setenv(aylo_api.TOKEN_FILE_ENV, str(token_file))
    calls = []

    def fallback(url):
        calls.append(url)
        return "token-{}".format(len(calls))

    assert aylo_api.get_token_for("brazzers", fallback) == "token-1"
    assert calls == ["https://www.brazzers.com"]
    assert aylo_api.get_token_for("brazzers", fallback) == "token-1"
    assert calls == ["https://www.brazzers.com"]
    assert aylo_api.all_domains() == ["brazzers"]

    token_file.write_text(json.dumps({
        "brazzers": {"token": "old", "date": "2000-01-01"},
        "mofos": {"token": "mofos-token", "date": aylo_api._today()},
    }), encoding="utf-8")

    assert aylo_api.get_token_for("brazzers", fallback) == "token-2"
    assert aylo_api.get_token_for("mofos", fallback) == "mofos-token"
    assert aylo_api.all_domains() == ["brazzers", "mofos"]


def test_scene_search_orders_by_word_coverage(monkeypatch):
    monkeypatch.setattr(aylo_api, "all_domains", lambda: ["brazzers"])
    monkeypatch.setattr(
        aylo_api, "_create_headers_for", lambda *args, **kwargs: {"Instance": "x"})
    monkeypatch.setattr(aylo_api, "full_size", lambda url, **kwargs: url)
    short = scene_api()
    short.update({"id": 1, "title": "A Scene Title"})
    long = scene_api()
    long.update({
        "id": 2,
        "title": "A Scene Title With Extra Words",
        "code": "12346",
    })
    monkeypatch.setattr(
        aylo_api, "_api_request", lambda *args, **kwargs: [long, short])

    results = aylo_api.scene_search(
        "scene title", search_domains=["brazzers"], site_key="brazzers")

    assert [result["title"] for result in results] == [
        "A Scene Title",
        "A Scene Title With Extra Words",
    ]


def test_fragment_urls_ignore_unrelated_hosts(monkeypatch):
    monkeypatch.setattr(aylo_api, "all_domains", lambda: ["brazzers"])
    fragment = {
        "urls": [
            "https://theporndb.net/scenes/123",
            "https://www.mofos.com/scene/123/x",
            "https://www.brazzers.com/video/123/x",
        ]
    }
    assert aylo_api.fragment_urls(
        fragment, search_domains=["mofos"], url_domains=["mofos"]) == [
        "https://www.brazzers.com/video/123/x",
        "https://www.mofos.com/scene/123/x",
    ]


def test_scene_from_url_uses_parent_for_a_trailer(monkeypatch):
    parent = scene_api()
    parent.pop("parent")
    monkeypatch.setattr(
        aylo_api, "_create_headers_for", lambda *args, **kwargs: {"Instance": "x"})
    monkeypatch.setattr(
        aylo_api, "_api_request",
        lambda *args, **kwargs: {
            "type": "trailer",
            "parent": parent,
        },
    )
    monkeypatch.setattr(aylo_api, "full_size", lambda url, **kwargs: url)

    result = aylo_api.scene_from_url(
        "https://www.brazzers.com/video/12345/a-scene", site_key="brazzers")

    assert result["code"] == "12345"
    assert result["title"] == "A Scene Title"


def test_add_markers_skips_unknown_and_existing_tags(monkeypatch):
    calls = []

    def fake_graphql(query, variables=None):
        calls.append((query, variables))
        if "allTags" in query:
            return {"allTags": [{"name": "Athletic", "id": "1", "aliases": []}]}
        if "FindScene" in query:
            return {"findScene": {"scene_markers": [{"title": "Known",
                                                     "seconds": 30}]}}
        return {}

    monkeypatch.setattr(aylo_api._http, "graphql", fake_graphql)
    aylo_api.add_markers("77", [
        {"name": "Athletic", "seconds": 10},
        {"name": "Athletic", "seconds": 30},
        {"name": "Unknown", "seconds": 50},
    ])

    mutations = [
        (query, variables) for query, variables in calls
        if "SceneMarkerCreate" in query
    ]
    assert len(mutations) == 1
    assert mutations[0][1]["input"]["title"] == "Athletic"
    assert mutations[0][1]["input"]["seconds"] == 10


def test_family_does_not_import_the_community_helper():
    for name in ("xscrape_aylo.py", "aylo_api.py", "aylo_sites.py",
                 "aylo_util.py", "aylo_http.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "from AyloAPI" not in text
        assert "import AyloAPI" not in text
        assert "from py_common" not in text
        assert "import py_common" not in text


def test_api_request_logs_provider_miss_at_info(monkeypatch):
    class Response:
        status_code = 200
        text = ""

        def json(self):
            return {
                "code": 2000,
                "message": "Resource Not Found.",
            }

    infos = []
    errors = []
    monkeypatch.setattr(aylo_api._http, "request", lambda *a, **k: Response())
    monkeypatch.setattr(aylo_api._http, "info", infos.append)
    monkeypatch.setattr(aylo_api._http, "error", errors.append)
    assert aylo_api._api_request(
        "https://api.example/v2/releases", {}, site_key="brazzers") is None
    assert not errors
    assert len(infos) == 1
    assert "code 2000" in infos[0]
    assert "Resource Not Found" in infos[0]


def test_api_request_logs_validation_miss_at_info(monkeypatch):
    class Response:
        status_code = 200
        text = ""

        def json(self):
            return {
                "code": 1000,
                "message": "Input validation errors.",
                "errors": [{"code": 1753, "message": "NCII", "field": "search"}],
            }

    infos = []
    errors = []
    monkeypatch.setattr(aylo_api._http, "request", lambda *a, **k: Response())
    monkeypatch.setattr(aylo_api._http, "info", infos.append)
    monkeypatch.setattr(aylo_api._http, "error", errors.append)
    assert aylo_api._api_request(
        "https://api.example/v2/releases", {}, site_key="brazzers") is None
    assert not errors
    assert len(infos) == 1
    assert "code 1000" in infos[0]
    assert "NCII" in infos[0]
