import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "hobbyporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("hobbyporn_scraper", SCRAPER)
hobby = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hobby)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hobby.porn/video/"
    "a-beautiful-skinny-morocco-supporter-get-fucked-hard-on-a-special-"
    "football-match-night/"
)
MODEL_URL = "https://hobby.porn/model/alina-rai/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = hobby.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "A Beautiful Skinny Morocco Supporter Get Fucked Hard On A Special "
        "Football Match Night !!!")
    assert scene["urls"] == [
        SCENE_URL,
        "https://www.pornhub.com/view_video.php?viewkey=6b27e4a7e81d0",
    ]
    assert scene["date"] == "2026-12-20"
    assert scene["duration"] == 365
    assert scene["image"] == (
        "https://hobby.porn/contents/videos_screenshots/86000/86019/"
        "preview_720p.mp4.jpg")
    assert scene["details"].startswith("Moroccan skinny fan MadBros")
    assert scene["studio"] == {"name": "MadBros"}
    assert scene["performers"] == [{
        "name": "MadBros",
        "url": "https://hobby.porn/model/madbros/",
    }]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert "Anal Porn" in tag_names
    assert "French" in tag_names


def test_parse_performer():
    performer = hobby.parse_performer(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Alina Rai"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://hobby.porn/contents/models/1292/s1_alina-rai.jpg")
    assert performer["country"] == "Russian Federation"
    assert performer["ethnicity"] == "Asian"
    assert performer["height"] == 165
    assert performer["weight"] == 53
    assert performer["hair_color"] == "Brunette"
    assert performer["details"].startswith("Alina Rai is a couple")


def test_parse_scene_search_results():
    results = hobby.parse_scene_list(fixture("search.html"))
    assert len(results) == 24
    assert results[0]["title"] == (
        "Amateur couple enjoys a juicy pussy pounding and cumshot finale")
    assert results[0]["url"] == (
        "https://hobby.porn/video/horny-amateur-couple-having-a-good-fuck/")
    assert results[0]["image"].endswith(
        "/contents/videos_screenshots/58000/58394/preview_720p.mp4.jpg")


def test_parse_performer_search_results():
    results = hobby.parse_performer_list(fixture("models_a.html"))
    assert len(results) == 30
    assert results[0] == {
        "name": "Aeries Steele",
        "url": "https://hobby.porn/model/aeries-steele/",
    }
    assert all("image" not in row for row in results)


def test_search_scenes_uses_slug_url(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(hobby, "http_text", fake_http_text)
    results = hobby.search_scenes("Amateur couple", limit=2)
    assert requested == ["https://hobby.porn/search/amateur-couple/"]
    assert len(results) == 2


def test_search_performers_filters_letter_listing(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return fixture("models_a.html")

    monkeypatch.setattr(hobby, "http_text", fake_http_text)
    results = hobby.search_performers("Alina Rai")
    assert requested == ["https://hobby.porn/models/a/"]
    assert results
    assert results[0]["name"] == "Alina Rai"
    assert results[0]["url"] == "https://hobby.porn/model/alina-rai/"
    assert hobby.search_performers("no such model") == []


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        hobby, "_image_data_url",
        lambda url, page_url, cache: "data:image/jpeg;base64,abc")
    scene = hobby.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,abc"


def test_fetch_scene_drops_image_when_embed_fails(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        hobby, "_image_data_url", lambda url, page_url, cache: None)
    scene = hobby.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("model.html"))
    monkeypatch.setattr(
        hobby, "_image_data_url",
        lambda url, page_url, cache: "data:image/jpeg;base64,abc")
    performer = hobby.fetch_performer(MODEL_URL)
    assert performer["image"] == "data:image/jpeg;base64,abc"


def test_scene_by_name_does_not_embed_images(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("search.html"))

    def fail(*args, **kwargs):
        raise AssertionError("search results must not embed images")

    monkeypatch.setattr(hobby, "_image_data_url", fail)
    results = hobby.stash_action("sceneByName", {"name": "Amateur couple"})
    assert isinstance(results, list)
    assert results
    assert all(not str(row.get("image", "")).startswith("data:")
               for row in results)


def test_performer_by_name_has_no_images(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("models_a.html"))
    results = hobby.stash_action("performerByName", {"name": "Alina Rai"})
    assert results[0]["name"] == "Alina Rai"
    assert all("image" not in row for row in results)


def test_scene_for_title_strips_fallback_image(monkeypatch):
    monkeypatch.setattr(
        hobby, "http_text", lambda url, **kwargs: fixture("search.html"))

    def fail_fetch(*args, **kwargs):
        raise hobby.ScraperError("offline")

    monkeypatch.setattr(hobby, "fetch_scene", fail_fetch)
    result = hobby.scene_for_title(
        "Amateur couple enjoys a juicy pussy pounding and cumshot finale")
    assert result["title"] == (
        "Amateur couple enjoys a juicy pussy pounding and cumshot finale")
    assert "image" not in result


def test_stash_result_stringifies_height():
    assert hobby._stash_result({"height": 165})["height"] == "165"
