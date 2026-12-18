import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "eros_scraper.py"
SPEC = importlib.util.spec_from_file_location("eros_scraper", SCRAPER)
eros = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(eros)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://eros.ws/pee-compilation/2026-11-22/"
METART_URL = "https://eros.ws/morning-lust-francheska/2022-12-18/"
MODEL_URL = "https://eros.ws/model/francheska/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    data = eros.parse_scene(fixture("scene.html"), SCENE_URL)
    assert data["title"] == "Pee Compilation"
    assert data["url"] == SCENE_URL
    assert data["date"] == "2026-11-22"
    assert data["duration"] == 686
    assert data["studio"] == {"name": "Hispaniola Studio"}
    assert data["performers"] == [{"name": "Francheska", "url": MODEL_URL}]
    assert [tag["name"] for tag in data["tags"]] == [
        "Anal", "Latina", "Close Up", "Water Sports"]
    assert data["image"] == (
        "https://thumb-cdn77.others-cdn.com/8b3fe39f/6/xv_15_t.jpg")
    assert "free preview by Hispaniola Studio" in data["details"]


def test_parse_scene_metart_uses_poster_and_description():
    data = eros.parse_scene(fixture("scene_metart.html"), METART_URL)
    assert data["title"] == "Morning Lust - Francheska"
    assert data["date"] == "2022-12-18"
    assert data["studio"] == {"name": "MetArt"}
    assert data["details"] == "Gorgeous blonde Francheska awakens in a sensual mood."
    assert data["image"] == (
        "https://thumb-cdn77.others-cdn.com/abc/0/xv_15_t.jpg")
    assert "duration" not in data


def test_parse_scene_blocked_has_no_image_and_uses_clock_duration():
    data = eros.parse_scene(fixture("scene_blocked.html"), SCENE_URL)
    assert data["title"] == "Pee Compilation"
    assert data["duration"] == 686
    assert data["tags"] == [{"name": "Anal"}, {"name": "Close Up"}]
    assert "image" not in data


def test_parse_model():
    data = eros.parse_model(fixture("model.html"), MODEL_URL)
    assert data == {"name": "Francheska", "url": MODEL_URL}


def test_parse_scene_cards_filters_external_and_parses_metadata():
    results = eros.parse_scene_cards(fixture("search.html"))
    assert [item["title"] for item in results] == [
        "Pee Compilation", "Creampie her Asshole"]
    first = results[0]
    assert first["urls"] == [SCENE_URL]
    assert first["date"] == "2026-11-22"
    assert first["duration"] == 686
    assert first["studio"] == {"name": "Hispaniola Studio"}
    assert first["performers"] == [{"name": "Francheska"}]
    assert first["image"].endswith("/xv_15_t.jpg")
    second = results[1]
    assert second["performers"] == [{"name": "Stephan"}, {"name": "Francheska"}]
    assert "image" not in second


def test_parse_model_cards():
    results = eros.parse_model_cards(fixture("models_search.html"))
    assert results == [
        {"name": "Francheska", "urls": [MODEL_URL]},
        {"name": "Francheska Rose",
         "urls": ["https://eros.ws/model/francheska-rose/"]},
    ]


def test_url_detection():
    assert eros.is_scene_url(SCENE_URL)
    assert eros.is_scene_url(SCENE_URL.rstrip("/"))
    assert not eros.is_scene_url(MODEL_URL)
    assert eros.is_model_url(MODEL_URL)
    assert not eros.is_model_url(SCENE_URL)


def test_clean_title():
    assert eros.clean_title(
        "Pee.Compilation.720p.mp4") == "Pee Compilation 720p"
    assert eros.clean_title(
        "Morning Lust - Francheska eros.ws.mp4") == "Morning Lust Francheska"


def test_stash_actions(monkeypatch):
    pages = {
        SCENE_URL: fixture("scene.html"),
        METART_URL: fixture("scene_metart.html"),
        MODEL_URL: fixture("model.html"),
        "https://eros.ws/?s=Pee+Compilation": fixture("search.html"),
        "https://eros.ws/models/?name=Francheska": fixture("models_search.html"),
    }

    def fake_http(url, proxy=None):
        if url not in pages:
            raise AssertionError(f"unexpected URL {url}")
        return pages[url]

    monkeypatch.setattr(eros, "http_text", fake_http)

    scene = eros.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "Pee Compilation"
    assert scene["duration"] == 686

    results = eros.stash_action("sceneByName", {"name": "Pee Compilation"})
    assert [item["urls"][0] for item in results] == [
        SCENE_URL, "https://eros.ws/creampie-her-asshole/2026-11-09/"]

    fragment = eros.stash_action(
        "sceneByFragment", {"title": "Pee Compilation"})
    assert fragment["title"] == "Pee Compilation"

    by_url = eros.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})
    assert by_url["title"] == "Pee Compilation"

    performer = eros.stash_action("performerByURL", {"url": MODEL_URL})
    assert performer == {"name": "Francheska", "url": MODEL_URL}

    performer_results = eros.stash_action(
        "performerByName", {"name": "Francheska"})
    assert performer_results[0]["name"] == "Francheska"

    performer_fragment = eros.stash_action(
        "performerByFragment", {"name": "Francheska"})
    assert performer_fragment == {"name": "Francheska", "url": MODEL_URL}


def test_scene_fragment_miss_returns_empty(monkeypatch):
    monkeypatch.setattr(eros, "http_text", lambda url, proxy=None: (
        '<main><div class="grid"></div></main>'))
    assert eros.stash_action("sceneByFragment", {"title": "unknown"}) == {}
    assert eros.stash_action("performerByFragment", {"name": "unknown"}) == {}


def test_stash_result_converts_url_and_normalises_tags():
    result = eros._stash_result({
        "url": SCENE_URL,
        "tags": [{"name": "close-up"}, {"name": "water-sports"}],
        "performers": [{"name": "Francheska", "url": MODEL_URL}],
    })
    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert [tag["name"] for tag in result["tags"]] == [
        "Close Up", "Water Sports"]
    assert result["performers"][0]["urls"] == [MODEL_URL]


def test_cli_scene(monkeypatch, capsys):
    monkeypatch.setattr(
        eros, "fetch_scene", lambda url: {"title": "Pee Compilation"})
    assert eros.main(["scene", SCENE_URL]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Pee Compilation"
