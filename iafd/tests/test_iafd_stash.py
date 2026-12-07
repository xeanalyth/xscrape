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


def test_parse_performer():
    performer = iafd.parse_performer(fixture("person.html"), PERSON_URL)
    assert performer["name"] == "Marvin Morgan"
    assert performer["url"] == PERSON_URL
    assert performer["gender"] == "Male"
    assert performer["image"].endswith("/nophoto340.jpg")


def test_clean_title():
    assert iafd.clean_title("Swingers Party 14 (2010).mp4") == "Swingers Party 14"
