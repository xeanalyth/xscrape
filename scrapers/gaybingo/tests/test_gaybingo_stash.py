import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[1] / "gaybingo_scraper.py"
SPEC = importlib.util.spec_from_file_location("gaybingo_scraper", SCRAPER)
gb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://gay.bingo/video/2834755"
MODEL_SCENE_URL = "https://gay.bingo/video/31530499"
MODEL_URL = "https://gay.bingo/model/Alex%20Adams"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_target_scene():
    scene = gb.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Tino bisexual teens, 18 year old first time, erste mal bi")
    assert scene["code"] == "2834755"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2021-09-16"
    assert scene["duration"] == 395
    assert scene["image"] == (
        "https://nlt05.gay.bingo/3/3/5/"
        "335a9aa5170f4aa8fcb52a4a41751f56/thumbs/480x270/1.jpeg")
    assert "performers" not in scene
    assert "details" not in scene
    names = [tag["name"] for tag in scene["tags"]]
    for expected in (
            "Teens", "Bisex", "Youthfull", "3 Way", "First Time",
            "Teenager", "Threesome Teens", "Firstime", "3some", "Bi",
            "Twink", "Young"):
        assert expected in names
    assert len(names) == len(set(name.casefold() for name in names))


def test_parse_scene_with_models_and_tags():
    scene = gb.parse_scene(fixture("scene_models.html"), MODEL_SCENE_URL)

    assert scene["title"] == (
        "Full movie double presentation, cum eating full movie, "
        "son loves eating cum")
    assert scene["code"] == "31530499"
    assert scene["date"] == "2019-05-02"
    assert scene["duration"] == 1100
    assert scene["performers"] == [{
        "name": "Alex Adams",
        "url": MODEL_URL,
    }]
    names = [tag["name"] for tag in scene["tags"]]
    for expected in (
            "Young", "Gay Cumshot", "Jizz", "BJ", "Cock Sucking",
            "Orgasm", "Twink", "Cumshot", "Jizz Eating"):
        assert expected in names
    assert names.count("Twink") == 1


def test_scene_url_helpers_and_embed_fetch(monkeypatch):
    assert gb.scene_url_from("gay.bingo/video/2834755?x=1") == SCENE_URL
    assert gb.scene_url_from("https://de.gay.bingo/embed/2834755") == SCENE_URL
    assert gb.scene_url_from("2834755") == SCENE_URL

    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("scene.html")

    monkeypatch.setattr(gb, "http_text", fake_http)
    scene = gb.fetch_scene("https://gay.bingo/embed/2834755")
    assert scene["code"] == "2834755"
    assert requested == [SCENE_URL]


def test_parse_scene_list():
    scenes = gb.parse_scene_list(fixture("search.html"))

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Tino bisexual teens, bi teens tino, bisexual teens")
    assert first["url"] == "https://gay.bingo/video/244742498"
    assert first["duration"] == 427
    assert first["image"].endswith("/1.jpeg")
    assert first["tags"] == [{"name": "Bi"}]
    second = scenes[1]
    assert second["url"] == SCENE_URL
    assert second["duration"] == 395
    assert [tag["name"] for tag in second["tags"]] == ["Twink", "Young"]


def test_search_scenes_requests_search_url(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(gb, "http_text", fake_http)
    results = gb.search_scenes("Tino bisexual teens", limit=2)

    assert requested == [
        "https://gay.bingo/search/Tino%20bisexual%20teens"]
    assert len(results) == 2


def test_scene_for_title_fetches_best_match(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        if "/search/" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(gb, "http_text", fake_http)
    scene = gb.scene_for_title(
        "Tino bisexual teens, 18 year old first time, erste mal bi")

    assert scene["url"] == SCENE_URL
    assert any(url.startswith("https://gay.bingo/search/")
               for url in requested)
    assert requested[-1] == SCENE_URL


def test_parse_performer_and_search():
    performer = gb.parse_performer(fixture("model.html"), MODEL_URL)

    assert performer["name"] == "Alex Adams"
    assert performer["url"] == MODEL_URL
    assert performer["details"].startswith(
        "Alex Adams started at Pride Studios in 2012")
    assert "Age: 39" in performer["details"]
    assert "Career Status: Active" in performer["details"]
    assert "image" not in performer
    assert performer["gender"] == "Male"
    assert performer["country"] == "United States"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Blond"
    assert performer["eye_color"] == "Blue"
    assert performer["height"] == "178"
    assert performer["weight"] == "84"
    assert performer["circumcised"] is True
    assert "tattoos" not in performer
    assert "piercings" not in performer

    results = gb.parse_performer_list(fixture("model_search.html"))
    assert len(results) == 2
    assert results[0]["name"] == "Alex Adams"
    assert results[0]["url"] == MODEL_URL
    assert results[0]["image"].endswith("/1.jpeg")


def test_fetch_performer_adds_listing_image(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        if "/models/search/" in url:
            return fixture("model_search.html")
        return fixture("model.html")

    monkeypatch.setattr(gb, "http_text", fake_http)
    performer = gb.fetch_performer(MODEL_URL)

    assert performer["name"] == "Alex Adams"
    assert performer["image"] == (
        "https://nlt01.gay.bingo/6/5/0/"
        "6508d37054b0f199b427cb4492a88668/thumbs/480x270/1.jpeg")
    assert requested == [
        MODEL_URL,
        "https://gay.bingo/models/search/Alex%20Adams",
    ]


def test_search_performers(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("model_search.html")

    monkeypatch.setattr(gb, "http_text", fake_http)
    results = gb.search_performers("Alex Adams", limit=1)

    assert requested == [
        "https://gay.bingo/models/search/Alex%20Adams"]
    assert results == [{
        "name": "Alex Adams",
        "image": (
            "https://nlt01.gay.bingo/6/5/0/"
            "6508d37054b0f199b427cb4492a88668/thumbs/480x270/1.jpeg"),
        "urls": [MODEL_URL],
    }]


def test_stash_actions_and_output_conversion(monkeypatch):
    def fake_http(url, proxy=None):
        if "/models/search/" in url:
            return fixture("model_search.html")
        if "/search/" in url:
            return fixture("search.html")
        if "/model/" in url:
            return fixture("model.html")
        if "/video/31530499" in url:
            return fixture("scene_models.html")
        return fixture("scene.html")

    monkeypatch.setattr(gb, "http_text", fake_http)

    scene = gb.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == (
        "Tino bisexual teens, 18 year old first time, erste mal bi")

    results = gb.stash_action("sceneByName", {
        "name": "Tino bisexual teens, 18 year old first time, erste mal bi"})
    assert results[0]["url"] == "https://gay.bingo/video/244742498"
    assert results[1]["url"] == SCENE_URL

    fragment = gb.stash_action("sceneByQueryFragment", {
        "url": MODEL_SCENE_URL})
    assert fragment["performers"][0]["name"] == "Alex Adams"

    by_title = gb.stash_action("sceneByFragment", {
        "title": "Tino bisexual teens, 18 year old first time, erste mal bi"})
    assert by_title["url"] == SCENE_URL

    performer = gb.stash_action("performerByURL", {"url": MODEL_URL})
    assert performer["name"] == "Alex Adams"

    models = gb.stash_action("performerByName", {"name": "Alex Adams"})
    assert models[0]["name"] == "Alex Adams"
    assert models[0]["urls"] == [MODEL_URL]

    by_fragment = gb.stash_action(
        "performerByFragment", {"name": "Alex Adams"})
    assert by_fragment["name"] == "Alex Adams"

    converted = gb._stash_result({
        "performers": [{"name": "Alex Adams", "url": MODEL_URL}],
        "tags": [{"name": "first-time"}],
    })
    assert converted == {
        "performers": [{"name": "Alex Adams", "urls": [MODEL_URL]}],
        "tags": [{"name": "First Time"}],
    }


def test_scene_fragment_miss_returns_empty(monkeypatch):
    def fake_http(url, proxy=None):
        return '<html><body><h1>No results</h1></body></html>'

    monkeypatch.setattr(gb, "http_text", fake_http)
    assert gb.stash_action("sceneByFragment", {
        "title": "Nonexistent scene title"}) == {}


def test_date_and_duration_helpers():
    assert gb._parse_date("2021-09-16T04:31:06+0000") == "2021-09-16"
    assert gb._date_from_created({"seconds": 1631766666}) == "2021-09-16"
    assert gb._parse_duration("PT00H6M35S") == 395
    assert gb._parse_duration("06:35") == 395
    assert gb._parse_duration(395) == 395
    assert gb.clean_title(
        "Tino bisexual teens - Gay.Bingo - 1080p.mp4") == (
            "Tino bisexual teens")


def test_stash_result_stringifies_performer_fields():
    result = gb._stash_result({"height": 178, "circumcised": True})
    assert result["height"] == "178"
    assert result["circumcised"] == "Cut"
