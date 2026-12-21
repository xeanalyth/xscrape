import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[1] / "sinx_scraper.py"
SPEC = importlib.util.spec_from_file_location("sinx_scraper", SCRAPER)
sinx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sinx)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.sinx.com/Bimaxx-Vol-6/movie/6586/"
    "painting-up-a-bi-masterpiece")
PERFORMER_URL = "https://www.sinx.com/girls/329-Adel-Sunshine"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    data = sinx.parse_scene(fixture("scene.html"), SCENE_URL)

    assert data["title"] == "Painting Up A Bi Masterpiece"
    assert data["code"] == "6586"
    assert data["url"] == SCENE_URL
    assert data["date"] == "2014-04-23"
    assert data["duration"] == 1500
    assert data["image"] == (
        "https://1896493691.rsc.cdn77.org/Fd2lfyU6cE6Q5fjh02DQ2Q==,"
        "1798156800/tainster/files/deal_preview/d3/9c/53/"
        "d39c538aae1d1cc79d546fab612be0e2ccbbea6489ae7465fb119f276e36fb8f/"
        "1920x/deals-importt4lsQf4803.webp")
    assert data["studio"] == {
        "name": "Bimaxx Vol.6",
        "url": "https://www.sinx.com/Bimaxx-Vol-6",
    }
    assert data["performers"] == [{
        "name": "Adel Sunshine",
        "url": PERFORMER_URL,
    }]
    assert [tag["name"] for tag in data["tags"]] == ["Bisexual"]


def test_parse_scene_description():
    markup = fixture("scene.html").replace(
        '<div id="accordion"',
        '<div id="read-more"><div id="accordion"', 1)
    data = sinx.parse_scene(markup, SCENE_URL)
    assert data["details"].startswith(
        "Two sexy painters were hard at work painting some walls")
    assert data["details"].endswith("Now that's a proper day's work!")


def test_parse_scene_list():
    scenes = sinx.parse_scene_list(fixture("search.html"))

    assert len(scenes) == 3
    first = scenes[0]
    assert first["title"] == "Painting Up A Bi Masterpiece"
    assert first["code"] == "6586"
    assert first["url"] == SCENE_URL
    assert first["image"].endswith("/510x290/deals-importt4lsQf4803.webp")
    assert first["studio"] == {
        "name": "Bimaxx Vol.6",
        "url": "https://www.sinx.com/Bimaxx-Vol-6",
    }
    assert [item["code"] for item in scenes] == ["6586", "6569", "6570"]


def test_parse_performer_and_directory():
    performer = sinx.parse_performer(
        fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Adel Sunshine"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"].endswith(
        "/294x297/actor-importYYol57.webp")

    listed = sinx.parse_performer_list(fixture("performers.html"))
    assert len(listed) == 7
    assert listed[0]["name"] == "Abbie Cat"
    assert listed[0]["url"] == (
        "https://www.sinx.com/girls/52712-Abbie-Cat")
    assert listed[1]["name"] == "Adel Sunshine"
    assert listed[1]["url"] == PERFORMER_URL
    assert listed[1]["image"].endswith(
        "/180x180/actor-importYYol57.webp")
    assert all(item["name"] for item in listed)


def test_clean_title_and_url_helpers():
    assert sinx.clean_title(
        "Painting.Up.A.Bi.Masterpiece.1080p.sinx.com.mp4"
    ) == "Painting Up A Bi Masterpiece"
    assert sinx.scene_url_from(
        "/Bimaxx-Vol-6/movie/6586/painting-up-a-bi-masterpiece"
    ) == SCENE_URL
    assert sinx.scene_url_from(
        "https://www.sinx.com/Bimaxx-Vol-6/movie/6586"
    ) == "https://www.sinx.com/Bimaxx-Vol-6/movie/6586"
    assert sinx.performer_url_from("/girls/329-Adel-Sunshine") == PERFORMER_URL
    assert sinx._performer_letter("Adel Sunshine") == "A"
    assert sinx._performer_letter("123") == "#"
    assert sinx._parse_date("23 Apr 2014") == "2014-04-23"
    assert sinx._parse_duration("25 minutes") == 1500
    assert sinx._parse_duration("1 hour 2 minutes") == 3720


def test_fetch_scene_embeds_image(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return fixture("scene.html")

    monkeypatch.setattr(sinx, "http_text", fake_http)
    monkeypatch.setattr(
        sinx, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/webp;base64,AAA")
    scene = sinx.fetch_scene(SCENE_URL)

    assert scene["image"] == "data:image/webp;base64,AAA"
    assert requested == [SCENE_URL]


def test_fetch_scene_drops_failed_image(monkeypatch):
    monkeypatch.setattr(
        sinx, "http_text",
        lambda url, proxy=None, referer=None: fixture("scene.html"))
    monkeypatch.setattr(
        sinx, "_image_data_url",
        lambda url, page_url, cache=None: None)
    scene = sinx.fetch_scene(SCENE_URL)
    assert "image" not in scene


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        sinx, "http_text",
        lambda url, proxy=None, referer=None: fixture("performer.html"))
    monkeypatch.setattr(
        sinx, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/webp;base64,BBB")
    performer = sinx.fetch_performer(PERFORMER_URL)
    assert performer["image"] == "data:image/webp;base64,BBB"


def test_search_scenes_combines_orientations(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(sinx, "http_text", fake_http)
    results = sinx.search_scenes("Paint Me Pretty Pussy Spreader", limit=2)

    assert len(results) == 2
    assert all("/videos/all?" in url for url in requested)
    assert {url.split("sexualOrientation=")[1].split("&")[0]
            for url in requested} == {"0", "1", "2"}


def test_scene_for_title_fetches_best_match(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        if "/movie/" in url:
            return fixture("scene.html")
        return fixture("search.html")

    monkeypatch.setattr(sinx, "http_text", fake_http)
    monkeypatch.setattr(
        sinx, "_image_data_url",
        lambda url, page_url, cache=None: None)
    scene = sinx.scene_for_title("Painting Up A Bi Masterpiece")

    assert scene["url"] == SCENE_URL
    assert requested[-1] == SCENE_URL


def test_search_performers_uses_directory(monkeypatch):
    requested = []

    def fake_http(url, proxy=None, referer=None):
        requested.append(url)
        return fixture("performers.html")

    monkeypatch.setattr(sinx, "http_text", fake_http)
    results = sinx.search_performers("Adel Sunshine", limit=5)
    performer = sinx.performer_for_name("Adel Sunshine")

    assert requested[0] == "https://www.sinx.com/performer/A"
    assert results == [{
        "name": "Adel Sunshine",
        "url": PERFORMER_URL,
    }]
    assert performer["name"] == "Adel Sunshine"
    assert performer["url"] == PERFORMER_URL


def test_stash_actions_and_output_conversion(monkeypatch):
    def fake_http(url, proxy=None, referer=None):
        if "/performer/" in url:
            return fixture("performers.html")
        if "/girls/" in url:
            return fixture("performer.html")
        if "/movie/" in url:
            return fixture("scene.html")
        return fixture("search.html")

    monkeypatch.setattr(sinx, "http_text", fake_http)
    monkeypatch.setattr(
        sinx, "_image_data_url",
        lambda url, page_url, cache=None: None)

    scene = sinx.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "Painting Up A Bi Masterpiece"
    assert scene["duration"] == 1500

    results = sinx.stash_action("sceneByName", {
        "name": "Painting Up A Bi Masterpiece"})
    assert results[0]["url"] == SCENE_URL

    fragment = sinx.stash_action("sceneByFragment", {
        "title": "Painting Up A Bi Masterpiece"})
    assert fragment["code"] == "6586"

    query_fragment = sinx.stash_action("sceneByQueryFragment", {
        "url": SCENE_URL})
    assert query_fragment["code"] == "6586"

    performer = sinx.stash_action("performerByURL", {
        "url": PERFORMER_URL})
    assert performer["name"] == "Adel Sunshine"

    performers = sinx.stash_action("performerByName", {
        "name": "Adel Sunshine"})
    assert performers == [{"name": "Adel Sunshine", "url": PERFORMER_URL}]

    performer_fragment = sinx.stash_action("performerByFragment", {
        "name": "Adel Sunshine"})
    assert performer_fragment["name"] == "Adel Sunshine"

    converted = sinx._stash_result({"name": "Adel Sunshine", "url": PERFORMER_URL})
    assert converted == {
        "name": "Adel Sunshine", "urls": [PERFORMER_URL]}


def test_stash_cli_returns_empty_on_error(monkeypatch, capsys):
    monkeypatch.setattr(
        sinx, "fetch_scene",
        lambda url: (_ for _ in ()).throw(sinx.ScraperError("boom")))
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(
        json.dumps({"url": SCENE_URL})))
    code = sinx.main(["--stash", "sceneByURL"])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out) == {}
    assert "boom" in captured.err
