import json
import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "adultfilmindex_scraper.py"
SPEC = importlib.util.spec_from_file_location("adultfilmindex_scraper", SCRAPER)
afi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(afi)

FIXTURES = Path(__file__).parent / "fixtures"
MOVIE_URL = (
    "https://www.adultfilmindex.com/movie/698585/"
    "swingers-party-14-swinging-bi-couples"
)
ACTOR_URL = "https://www.adultfilmindex.com/actor/14776/mike"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_movie_id_from():
    assert afi.movie_id_from(MOVIE_URL) == "698585"
    assert afi.movie_id_from("698585") == "698585"


def test_group_fragment():
    movie = json.loads(fixture("movie.json"))["data"]
    group = afi.group_fragment(movie)
    assert group["name"] == 'Swingers Party 14: "swinging Bi Couples"'
    assert group["duration"] == 5105
    assert group["date"] == "2010-11-29"
    assert group["studio"] == {"name": "Trix Productions"}
    assert group["front_image"].endswith("698585_front.jpg")
    assert group["back_image"].endswith("698585_back.jpg")
    assert group["url"] == MOVIE_URL


def test_parse_performer():
    performer = afi.parse_performer(fixture("actor.html"), ACTOR_URL)
    assert performer["name"] == "Mike"
    assert performer["url"] == ACTOR_URL
    assert performer["image"].endswith("/silhouette.png")
    assert performer["gender"] == "Male"
    assert performer["ethnicity"] == "Caucasian"


def test_clean_title():
    assert afi.clean_title(
        "Swingers Party 14 - AdultFilmIndex.com - XXX Videos [1080p].mp4"
    ) == "Swingers Party 14"


def test_embed_image_returns_data_uri(monkeypatch):
    monkeypatch.setattr(
        afi, "http_bytes",
        lambda url, **kwargs: b"\xff\xd8\xff\xe0fake-jpeg")
    value = afi.embed_image("https://cdn.example/actor.jpg")
    assert value.startswith("data:image/jpeg;base64,")


def test_group_action_embeds_cover_images(monkeypatch):
    movie = json.loads(fixture("movie.json"))["data"]
    monkeypatch.setattr(afi, "fetch_movie", lambda value: movie)
    monkeypatch.setattr(
        afi, "embed_image", lambda url: "data:image/jpeg;base64," + url)
    group = afi.stash_action("groupByURL", {"url": MOVIE_URL})
    assert group["front_image"].startswith("data:image/jpeg;base64,")
    assert group["back_image"].startswith("data:image/jpeg;base64,")


def test_embed_image_drops_failed_fetch(monkeypatch):
    def fail(url, **kwargs):
        raise afi.ScraperError("blocked")

    monkeypatch.setattr(afi, "http_bytes", fail)
    assert afi.embed_image("https://cdn.example/actor.jpg") is None


def test_fetch_performer_drops_failed_image(monkeypatch):
    monkeypatch.setattr(
        afi, "http_text", lambda url, **kwargs: fixture("actor.html"))
    monkeypatch.setattr(afi, "embed_image", lambda url: None)
    performer = afi.fetch_performer(ACTOR_URL)
    assert "image" not in performer


def test_stash_result_stringifies_duration():
    assert afi._stash_result({"duration": 5105})["duration"] == "5105"
