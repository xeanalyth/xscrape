import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "hegre_scraper.py"
SPEC = importlib.util.spec_from_file_location("hegre_scraper", SCRAPER)
hegre = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hegre)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.hegre.com/films/"
    "anna-l-and-danny-sex-on-the-beach?locale=en"
)
MASSAGE_URL = "https://www.hegre.com/massage/erotic-flexi-massage?locale=en"
MODEL_URL = "https://www.hegre.com/models/anna-l?locale=en"
GALLERY_URL = "https://www.hegre.com/photos/anna-l-garden-voyeur?locale=en"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = hegre.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Anna L And Danny Sex On The Beach"
    assert scene["url"] == (
        "https://www.hegre.com/movies/anna-l-and-danny-sex-on-the-beach")
    assert scene["duration"] == 2061
    assert scene["details"].startswith("Sun. Sea. Summer. Sex.")
    assert scene["image"].endswith("-board-image-640x.jpg?v=1743504233")
    assert scene["studio"] == {"name": "Hegre"}
    assert scene["performers"] == [{
        "name": "Anna L",
        "url": "https://www.hegre.com/models/anna-l",
    }]
    assert {"name": "Brunette"} in scene["tags"]


def test_parse_massage_scene():
    scene = hegre.parse_scene(fixture("massage.html"), MASSAGE_URL)
    assert scene["title"] == "Erotic Flexi Massage"
    assert scene["duration"] == 2204
    assert scene["performers"][0]["name"] == "Magdalena"
    assert "gymnast" in scene["details"]


def test_parse_gallery():
    gallery = hegre.parse_gallery(fixture("photos.html"), GALLERY_URL)
    assert gallery["title"] == "Anna L Garden Voyeur"
    assert gallery["url"] == (
        "https://www.hegre.com/photos/anna-l-garden-voyeur")
    assert gallery["studio"] == {"name": "Hegre"}
    assert gallery["performers"] == [{
        "name": "Anna L",
        "url": "https://www.hegre.com/models/anna-l",
    }]


def test_parse_performer():
    performer = hegre.parse_performer(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Anna L"
    assert performer["url"] == "https://www.hegre.com/models/anna-l"
    assert performer["birthdate"] == "1995-07-01"
    assert performer["country"] == "Ukraine"
    assert performer["height"] == 178
    assert performer["weight"] == 53
    assert performer["image"].endswith("-poster-image-640x.jpg?v=1743600737")
    assert performer["details"].startswith("ANNA L hails from Odessa")
    assert {"name": "Brunette"} in performer["tags"]


def test_parse_scene_search_results():
    results = hegre.parse_scene_list(fixture("search.html"), limit=3)
    assert len(results) == 3
    assert results[0]["title"] == (
        "Anna L The making of the 1 hour orgasm challenge")
    assert results[0]["url"] == (
        "https://www.hegre.com/films/"
        "anna-l-the-making-of-the-1-hour-orgasm-challenge")
    assert results[0]["date"] == "2026-07-21"
    assert results[0]["duration"] == 610
    assert results[0]["image"].endswith(
        "-board-image-640x.jpg?v=1786963010")


def test_parse_performer_search_results():
    results = hegre.parse_performer_list(fixture("model_search.html"))
    assert len(results) == 6
    assert {"name": "Anna L",
            "url": "https://www.hegre.com/models/anna-l"} in results
    assert all("image" not in row for row in results)


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(
        hegre, "http_text", lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        hegre, "_image_data_url",
        lambda url, page_url, cache: "data:image/jpeg;base64,abc")
    scene = hegre.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,abc"


def test_fetch_scene_drops_image_when_embed_fails(monkeypatch):
    monkeypatch.setattr(
        hegre, "http_text", lambda url, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        hegre, "_image_data_url", lambda url, page_url, cache: None)
    scene = hegre.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        hegre, "http_text", lambda url, **kwargs: fixture("model.html"))
    monkeypatch.setattr(
        hegre, "_image_data_url",
        lambda url, page_url, cache: "data:image/jpeg;base64,abc")
    performer = hegre.fetch_performer(MODEL_URL)
    assert performer["image"] == "data:image/jpeg;base64,abc"


def test_scene_by_name_does_not_embed_images(monkeypatch):
    monkeypatch.setattr(
        hegre, "http_text", lambda url, **kwargs: fixture("search.html"))

    def fail(*args, **kwargs):
        raise AssertionError("search results must not embed images")

    monkeypatch.setattr(hegre, "_image_data_url", fail)
    results = hegre.stash_action("sceneByName", {"name": "Anna"})
    assert isinstance(results, list)
    assert results
    assert all(not str(row.get("image", "")).startswith("data:")
               for row in results)


def test_performer_by_name_has_no_images(monkeypatch):
    monkeypatch.setattr(
        hegre, "http_text", lambda url, **kwargs: fixture("model_search.html"))
    results = hegre.stash_action("performerByName", {"name": "Anna"})
    assert results[0]["name"] == "Anna Del Arte"
    assert all("image" not in row for row in results)


def test_scene_urls_and_locale_normalisation():
    assert hegre.is_scene_url(
        "https://www.hegre.com/movies/anna-l-and-danny-sex-on-the-beach")
    assert hegre.is_scene_url(
        "https://hegre.com/films/some-film?locale=de")
    assert hegre.is_gallery_url("https://www.hegre.com/photos/a-gallery")
    assert hegre.is_performer_url("https://www.hegre.com/models/anna-l")
    assert not hegre.is_scene_url("https://www.hegre.com/models/anna-l")
    assert hegre._locale_url(
        "https://www.hegre.com/movies/x?locale=de") == (
            "https://www.hegre.com/movies/x?locale=en")


def test_stash_result_stringifies_height():
    assert hegre._stash_result({"height": 178})["height"] == "178"
