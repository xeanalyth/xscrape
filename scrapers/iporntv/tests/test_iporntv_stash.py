import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "iporntv_scraper.py"
SPEC = importlib.util.spec_from_file_location("iporntv_scraper", SCRAPER)
iporntv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(iporntv)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_URL = (
    "https://iporntv.net/video/735215/"
    "slim-brunette-natalie-brooks-pegs-her-sissy-hubby-then-brings-two-bbc-guys-in-front-of-him/"
)
PERFORMER_URL = "https://iporntv.net/pornstar/natalie-brooks/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = iporntv.parse_scene(fixture("scene.html"), VIDEO_URL)
    assert scene["title"] == (
        "Slim brunette Natalie Brooks pegs her sissy hubby then brings two BBC guys in front of him")
    assert scene["code"] == "735215"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["date"] == "2026-12-03"
    assert scene["duration"] == 416
    assert scene["image"].endswith("/735215/preview.jpg")
    assert scene["studio"] == {"name": "iPornTV"}
    assert {"name": "brunette"} in scene["tags"]
    assert {"name": "blowjob"} in scene["tags"]
    names = [item["name"] for item in scene["performers"]]
    assert names == ["Boswell Black", "Natalie Brooks"]
    natalie = scene["performers"][1]
    assert natalie["url"] == PERFORMER_URL
    assert natalie["image"].endswith("s2_natalie-brooks.jpg")
    assert "image" not in scene["performers"][0]


def test_parse_search():
    results = iporntv.parse_search(fixture("search.html"))
    assert len(results) == 2
    assert results[0]["title"] == (
        "Russian teen Nataly tries anal for the first time")
    assert results[0]["urls"] == [
        "https://iporntv.net/video/616555/"
        "russian-teen-nataly-tries-anal-for-the-first-time/"
    ]
    assert results[0]["image"].endswith("/616555/640x360/3.jpg")


def test_parse_performer():
    performer = iporntv.parse_performer(
        fixture("performer.html"), PERFORMER_URL)
    assert performer == {
        "name": "Natalie Brooks",
        "urls": [PERFORMER_URL],
    }


def test_stash_actions_declared():
    text = (Path(__file__).parents[1] / "iporntv.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "performerByURL", "performerByName"):
        assert f"{action}:" in text
    assert "iporntv_scraper.py" in text


def test_duration_and_date_helpers():
    assert iporntv._duration("PT0H6M56S") == 416
    assert iporntv._duration("416") == 416
    assert iporntv._date("2026-12-03T11:16:07Z") == "2026-12-03"


def test_search_scenes_treats_404_as_no_results(monkeypatch):
    def missing(url, proxy=None):
        raise iporntv.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(iporntv, "http_text", missing)
    assert iporntv.search_scenes("nothing matches this") == []


def test_stash_emits_empty_json_when_action_raises(monkeypatch, capsys):
    def boom(action, payload):
        raise iporntv.ScraperError("HTTP 404")

    monkeypatch.setattr(iporntv, "stash_action", boom)
    monkeypatch.setattr(iporntv, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO('{"title": "x"}'))
    assert iporntv.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"
    assert "HTTP 404" in captured.err


def test_stash_emits_empty_list_when_name_search_raises(monkeypatch, capsys):
    def boom(action, payload):
        raise iporntv.ScraperError("HTTP 404")

    monkeypatch.setattr(iporntv, "stash_action", boom)
    monkeypatch.setattr(iporntv, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO('{"name": "x"}'))
    assert iporntv.main(["--stash", "sceneByName"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "[]"

