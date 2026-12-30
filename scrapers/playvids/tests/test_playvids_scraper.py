import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "playvids_scraper.py"
SPEC = importlib.util.spec_from_file_location("playvids_scraper", SCRAPER)
pv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pv)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.playvids.com/de/SampleVid01/sample-scene-title"
RICH_SCENE_URL = "https://www.playvids.com/de/RichScene01/rich-scene-title"
EMBED_URL = "https://www.playvids.com/de/embed/SampleVid01"
PERFORMER_URL = "https://www.playvids.com/de/pornstar/Sample-Performer"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene_minimal():
    scene = pv.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Sample Scene Title"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://cdn-img1.playvids.com/thumbs/260/2608720/73.jpg"
    assert scene["date"] == "2020-10-26"
    assert scene["duration"] == 424
    assert "details" not in scene
    assert "description" not in scene
    assert "performers" not in scene
    assert "studio" not in scene
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Young", "Amateur", "Threesome", "Teen"]


def test_parse_scene_performers_studio_and_tags():
    scene = pv.parse_scene(fixture("scene_rich.html"), RICH_SCENE_URL)

    assert scene["title"] == "Rich Scene Title"
    assert scene["details"] == "Sample scene description."
    assert scene["duration"] == 31 * 60 + 54
    assert scene["performers"] == [
        {
            "name": "Sample Performer",
            "url": "https://www.playvids.com/de/pornstar/Sample-Performer",
        },
        {
            "name": "Second Performer",
            "url": "https://www.playvids.com/de/pornstar/Second-Performer",
        },
    ]
    assert scene["studio"] == {
        "name": "Brazzers",
        "url": "https://www.playvids.com/de/Brazzers/free",
    }
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Threesomes", "Teen", "Hot", "HD Porn"]
    assert names.count("Teen") == 1


def test_scene_urls():
    for url in (
        SCENE_URL,
        "https://playvids.com/SampleVid01/sample-scene-title",
        "https://www.playvids.com/es/SampleVid01/sample-scene-title",
        "https://www.playvids.com/de/SampleVid01/vf/sample-scene-title",
        "https://www.playvids.com/U3pBrYhsjXM/pc/old-scene",
        "https://www.playvids.com/bKmGLe3IwjZ/sv/old-scene",
        "https://www.playvids.com/de/v/akGraiAT4SY",
        "https://www.playvids.com/v/akGraiAT4SY",
        EMBED_URL,
        "https://www.playvids.com/embed/SampleVid01",
    ):
        assert pv.is_scene_url(url), url
    for url in (
        "https://www.playvids.com/videos?qry=teen",
        "https://www.playvids.com/de/pornstar/Sample-Performer",
        "https://www.playvids.com/de/category/threesomes",
        "https://www.playvids.com/de/tgs/teen",
        "https://www.playvids.com/de/Brazzers/free",
        "https://www.playvids.com/de/SEXYhub-com/free",
        "https://www.playvids.com/de/u/sampleuser",
        "https://example.com/de/SampleVid01/sample-scene-title",
    ):
        assert not pv.is_scene_url(url), url


def test_performer_urls():
    assert pv.is_performer_url(PERFORMER_URL)
    assert pv.is_performer_url(
        "https://www.playvids.com/pornstar/Sample-Performer")
    assert not pv.is_performer_url(SCENE_URL)
    assert not pv.is_performer_url(
        "https://www.playvids.com/de/pornstars")


def test_parse_scene_list():
    scenes = pv.parse_scene_list(fixture("search.html"), limit=3)

    assert len(scenes) == 2
    assert scenes[0] == {
        "title": "Sample Scene Title",
        "url": SCENE_URL,
        "image": "https://cdn-img1.playvids.com/thumbs/260/2608720/353_m.jpg",
        "duration": 424,
    }
    assert scenes[1]["title"] == "Other Scene"
    assert scenes[1]["url"] == (
        "https://www.playvids.com/de/OtherVid002/other-scene")
    assert scenes[1]["duration"] == 288


def test_build_search_url_cleans_title():
    url = pv.build_search_url("Sample Scene Title - playvids.com.mp4")

    assert url == "https://www.playvids.com/videos?qry=Sample+Scene+Title"


def test_search_scenes_uses_listing(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None, referer=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)

    scenes = pv.search_scenes("Sample Scene", limit=2)

    assert requested == ["https://www.playvids.com/videos?qry=Sample+Scene"]
    assert len(scenes) == 2
    assert scenes[0]["image"] == (
        "https://cdn-img1.playvids.com/thumbs/260/2608720/353_m.jpg")


def test_stash_scene_by_name_exposes_thumbnail(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text",
        lambda url, proxy=None, referer=None: fixture("search.html"))
    results = pv.stash_action("sceneByName", {"name": "Sample Scene"})
    assert results[0]["image"] == (
        "https://cdn-img1.playvids.com/thumbs/260/2608720/353_m.jpg")


def test_scene_for_title_fetches_best_match_and_embeds_image(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None, referer=None):
        requested.append(url)
        if "/videos?" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)
    monkeypatch.setattr(
        pv, "_image_data_url",
        lambda *args, **kwargs: "data:image/jpeg;base64,AA==")

    scene = pv.scene_for_title("Sample Scene Title")

    assert requested[0] == "https://www.playvids.com/videos?qry=Sample+Scene+Title"
    assert requested[1] == SCENE_URL
    assert scene["title"] == "Sample Scene Title"
    assert scene["image"] == "data:image/jpeg;base64,AA=="


def test_scene_for_title_ignores_unrelated_results(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None, referer=None: fixture("search.html"))
    assert pv.scene_for_title("Completely Different Movie") is None


def test_fetch_scene_embed_follows_canonical(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None, referer=None):
        requested.append(url)
        if "/embed/" in url:
            return fixture("embed.html")
        return fixture("scene_rich.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)
    monkeypatch.setattr(pv, "_image_data_url", lambda *args, **kwargs: None)

    scene = pv.fetch_scene(EMBED_URL)

    assert requested == [
        EMBED_URL,
        "https://www.playvids.com/RichScene01/rich-scene-title",
    ]
    assert scene["title"] == "Rich Scene Title"
    assert scene["url"] == RICH_SCENE_URL
    assert "image" not in scene


def test_parse_performer():
    performer = pv.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert performer == {
        "name": "Sample Performer",
        "url": PERFORMER_URL,
        "image": "https://cdn-img1.playvids.com/star/1/2/3311_avatar.jpg",
    }


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None, referer=None: fixture("performer.html"))
    monkeypatch.setattr(
        pv, "_image_data_url",
        lambda *args, **kwargs: "data:image/jpeg;base64,AA==")

    performer = pv.fetch_performer(PERFORMER_URL)

    assert performer["name"] == "Sample Performer"
    assert performer["image"] == "data:image/jpeg;base64,AA=="


def test_search_performers_reads_suggests_stars(monkeypatch):
    monkeypatch.setattr(
        pv, "http_json",
        lambda url, proxy=None: json.loads(fixture("suggests.json")))

    results = pv.search_performers("sample")

    assert results == [
        {"name": "Sample Performer", "url": PERFORMER_URL},
        {
            "name": "Second Performer",
            "url": "https://www.playvids.com/de/pornstar/Second-Performer",
        },
    ]


def test_performer_from_fragment_searches_by_name(monkeypatch):
    monkeypatch.setattr(
        pv, "http_json",
        lambda url, proxy=None: json.loads(fixture("suggests.json")))
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None, referer=None: fixture("performer.html"))
    monkeypatch.setattr(pv, "_image_data_url", lambda *args, **kwargs: None)

    performer = pv.stash_action(
        "performerByFragment", {"name": "Sample Performer"})

    assert performer["name"] == "Sample Performer"


def test_scene_by_fragment_searches_by_title(monkeypatch):
    def fake_http_text(url, proxy=None, referer=None):
        if "/videos?" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(pv, "http_text", fake_http_text)
    monkeypatch.setattr(pv, "_image_data_url", lambda *args, **kwargs: None)

    scene = pv.stash_action(
        "sceneByFragment", {"title": "Sample Scene Title"})

    assert scene["title"] == "Sample Scene Title"


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None, referer=None: fixture("search.html"))

    scenes = pv.stash_action("sceneByName", {"name": "Sample Scene"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"] == "Sample Scene Title"


def test_scene_by_query_fragment_with_url(monkeypatch):
    monkeypatch.setattr(
        pv, "http_text", lambda url, proxy=None, referer=None: fixture("scene.html"))
    monkeypatch.setattr(pv, "_image_data_url", lambda *args, **kwargs: None)

    scene = pv.stash_action("sceneByQueryFragment", {"url": SCENE_URL})

    assert scene["title"] == "Sample Scene Title"


def test_stash_result_normalises_urls_tags_and_keeps_duration():
    result = pv._stash_result({
        "title": "Scene",
        "url": SCENE_URL,
        "description": "Scene details",
        "duration": 424,
        "studio": {"name": "Studio", "url": "https://www.playvids.com/de/Studio/free"},
        "performers": [{"name": "One", "url": PERFORMER_URL}],
        "tags": ["hd porn", {"name": "teen"}, {"name": "Teen"}],
    })

    assert result["urls"] == [SCENE_URL]
    assert result["details"] == "Scene details"
    assert result["duration"] == 424
    assert result["studio"]["urls"] == [
        "https://www.playvids.com/de/Studio/free"]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]
    assert result["tags"] == [{"name": "HD Porn"}, {"name": "Teen"}]
    assert "description" not in result
    assert "url" not in result


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(pv, "_proxy_override", None)
    for name in pv.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PLAYVIDS_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert pv._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("PLAYVIDS_PROXY")
    assert pv._proxy() == "http://standard-proxy:3128"


def test_duration_parsing():
    assert pv._parse_duration("T8M17S") == 497
    assert pv._parse_duration("PT1H2M3S") == 3723
    assert pv._parse_duration("497") == 497
    assert pv._parse_duration(None) is None


def test_stash_scene_by_url_reads_payload(monkeypatch, capsys):
    monkeypatch.setattr(pv, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        pv, "fetch_scene", lambda url: {"title": "T", "url": url, "duration": 10})
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert pv.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "T"
    assert result["urls"] == [SCENE_URL]
    assert result["duration"] == 10


def test_stash_lookup_error_returns_empty_object(monkeypatch, capsys):
    monkeypatch.setattr(pv, "run_index_cli", lambda argv, path: None)

    def fail(url):
        raise pv.ScraperError("missing")

    monkeypatch.setattr(pv, "fetch_scene", fail)
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert pv.main(["--stash", "sceneByURL"]) == 0
    assert json.loads(capsys.readouterr().out) == {}

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"name": "Sample"})))
    monkeypatch.setattr(
        pv, "search_scenes", lambda name, limit=20: (_ for _ in ()).throw(
            pv.ScraperError("search failed")))
    assert pv.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_clean_title():
    assert pv.clean_title(
        "sample-scene-title - playvids.com.mp4") == "sample scene title"
