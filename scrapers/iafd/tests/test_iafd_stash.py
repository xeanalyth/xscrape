import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "iafd_scraper.py"
SPEC = importlib.util.spec_from_file_location("iafd_scraper", SCRAPER)
iafd = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(iafd)

FIXTURES = Path(__file__).parent / "fixtures"
TITLE_URL = (
    "https://www.iafd.com/title.rme/id="
    "1eda0508-407c-4eaf-bf5b-ca4b5e4941e9"
)
PERSON_URL = (
    "https://www.iafd.com/person.rme/id="
    "28674aa8-bcb3-43da-a979-d30f6aa7ef13"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_title():
    data = iafd.parse_title(fixture("title.html"), TITLE_URL)
    assert data["name"] == "Swingers Party 14: Swinging BI Couples"
    assert data["date"] == "2010-01-01"
    assert data["duration"] == 5100
    assert data["studio"] == {"name": "Trix Video"}
    assert data["director"] == "Marvin Morgan"
    assert data["synopsis"].startswith("When this group gets together")
    assert [p["name"] for p in data["performers"]][:4] == [
        "Aaron True", "John", "Lilah Love", "Mike"]


def test_scene_fragment():
    scene = iafd.scene_fragment(
        iafd.parse_title(fixture("title.html"), TITLE_URL))
    assert scene["title"] == "Swingers Party 14: Swinging BI Couples"
    assert scene["duration"] == 5100
    assert scene["date"] == "2010-01-01"
    assert scene["studio"] == {"name": "Trix Video"}


def test_group_fragment_uses_movie_field_types():
    title = iafd.parse_title(fixture("title.html"), TITLE_URL)
    group = iafd.group_fragment(title)

    assert group["name"] == "Swingers Party 14: Swinging BI Couples"
    # ScrapedMovie.duration is a string and ScrapedGroup has no performers.
    assert group["duration"] == "5100"
    assert "performers" not in group
    assert iafd._stash_result(group)["urls"] == [TITLE_URL]


def test_parse_performer():
    performer = iafd.parse_performer(fixture("person.html"), PERSON_URL)
    assert performer["name"] == "Marvin Morgan"
    assert performer["url"] == PERSON_URL
    assert performer["gender"] == "Male"
    assert performer["image"].endswith("/nophoto340.jpg")


def test_clean_title():
    assert iafd.clean_title("Swingers Party 14 (2010).mp4") == "Swingers Party 14"


def test_embed_image_returns_data_uri(monkeypatch):
    monkeypatch.setattr(
        iafd, "http_bytes",
        lambda url, **kwargs: b"\xff\xd8\xff\xe0fake-jpeg")
    value = iafd.embed_image("https://www.iafd.com/graphics/headshots/x.jpg")
    assert value.startswith("data:image/jpeg;base64,")


def test_embed_image_drops_failed_fetch(monkeypatch):
    def fail(url, **kwargs):
        raise iafd.ScraperError("blocked")

    monkeypatch.setattr(iafd, "http_bytes", fail)
    assert iafd.embed_image(
        "https://www.iafd.com/graphics/headshots/x.jpg") is None


def test_fetch_performer_drops_failed_image(monkeypatch):
    monkeypatch.setattr(
        iafd, "http_text", lambda url, proxy=None: fixture("person.html"))
    monkeypatch.setattr(iafd, "embed_image", lambda url: None)
    performer = iafd.fetch_performer(PERSON_URL)
    assert "image" not in performer


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        iafd, "http_text", lambda url, proxy=None: fixture("person.html"))
    monkeypatch.setattr(
        iafd, "embed_image", lambda url: "data:image/jpeg;base64," + url)
    performer = iafd.fetch_performer(PERSON_URL)
    assert performer["image"].startswith("data:image/jpeg;base64,")


def test_parse_search_titles():
    html_text = (
        '<table><tr><td><a href="https://www.iafd.com/title.rme/id=abc">'
        'Big Booty Carmela Clutch Anal</a></td><td>2021</td>'
        '<td>Real Jam Network KFT</td></tr></table>')
    results = iafd.parse_search_titles(html_text)
    assert results == [{
        "title": "Big Booty Carmela Clutch Anal",
        "urls": ["https://www.iafd.com/title.rme/id=abc"],
        "date": "2021-01-01",
        "studio": {"name": "Real Jam Network KFT"},
    }]


def test_parse_search_performers():
    html_text = (
        "<h2>Performers</h2><table><tr><td>"
        '<a href="/person.rme/id=abc"><img src="x.jpg"></a></td><td>'
        '<a href="/person.rme/id=abc">Carmela Clutch</a></td></tr></table>'
        "<h2>Reviews</h2>")
    results = iafd.parse_search_performers(html_text)
    assert results == [{
        "name": "Carmela Clutch",
        "urls": ["https://www.iafd.com/person.rme/id=abc"],
    }]


def test_scene_from_fragment_uses_search(monkeypatch):
    monkeypatch.setattr(iafd, "search_titles", lambda query, limit=1: [{
        "title": "Swingers Party 14: Swinging BI Couples",
        "urls": [TITLE_URL],
    }])
    monkeypatch.setattr(
        iafd, "http_text", lambda url: fixture("title.html"))
    scene = iafd.stash_action(
        "sceneByFragment", {"title": "Swingers Party 14"})
    assert scene["title"] == "Swingers Party 14: Swinging BI Couples"


def test_stash_list_errors_return_empty_array(monkeypatch, capsys):
    import io
    import json

    def fail(action, payload):
        raise iafd.ScraperError("temporary TLS failure")

    monkeypatch.setattr(iafd, "stash_action", fail)
    for action in ("performerByName", "sceneByName"):
        monkeypatch.setattr(
            iafd.sys, "stdin", io.StringIO(json.dumps({"name": "x"})))
        assert iafd.main(["--stash", action]) == 0
        out, err = capsys.readouterr()
        assert json.loads(out) == []
        assert "temporary TLS failure" in err
