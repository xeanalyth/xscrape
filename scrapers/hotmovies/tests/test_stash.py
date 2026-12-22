"""Stash protocol tests for the HotMovies scraper."""

import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[1] / "hotmovies_scraper.py"
SPEC = importlib.util.spec_from_file_location("hotmovies_scraper", SCRAPER)
hotmovies = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hotmovies)

FIXTURES = Path(__file__).parent / "fixtures"
CLIP_URL = (
    "https://www.hotmovies.com/adult-clips/686350/"
    "katy-rose-enjoys-a-bisexual-threesome-with-two-studs")
MOVIE_URL = (
    "https://www.hotmovies.com/2723901/bi-curious-6-porn-video.html")
PERFORMER_URL = "https://www.hotmovies.com/666880/katy-rose-pornstar.html"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_stash_result_renames_url_and_normalises_tags():
    result = hotmovies._stash_result({
        "url": CLIP_URL,
        "tags": [{"name": "blowjob"}, {"name": "BlowJob"}],
        "studio": {"url": "https://www.hotmovies.com/studios/94763/bi-empire"},
    })

    assert result["urls"] == [CLIP_URL]
    assert "url" not in result
    assert result["tags"] == [{"name": "Blowjob"}]
    assert result["studio"]["urls"] == [
        "https://www.hotmovies.com/studios/94763/bi-empire"]


def test_stash_actions_route_to_parsers(monkeypatch):
    pages = {
        "clip": fixture("clip.html"),
        "movie": fixture("movie.html"),
        "performer": fixture("performer.html"),
        "search": fixture("clip_search.html"),
        "performers": fixture("performer_search.html"),
    }

    def fake_http_text(url, proxy=None, referer=None):
        if "/adult-clips/search" in url:
            return pages["search"]
        if "/porn-star/search" in url:
            return pages["performers"]
        if "/adult-clips/" in url:
            return pages["clip"]
        if "-porn-video" in url:
            return pages["movie"]
        return pages["performer"]

    monkeypatch.setattr(hotmovies, "http_text", fake_http_text)
    monkeypatch.setattr(
        hotmovies, "_image_data_url", lambda *args, **kwargs: None)

    scene = hotmovies.stash_action("sceneByURL", {"url": CLIP_URL})
    assert scene["title"].startswith("Katy Rose Enjoys")
    group = hotmovies.stash_action("groupByURL", {"url": MOVIE_URL})
    assert group["name"] == "Bi Curious 6"
    performer = hotmovies.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Katy Rose"
    results = hotmovies.stash_action(
        "sceneByName", {"name": "Katy Rose Enjoys a Bisexual Threesome"})
    assert isinstance(results, list) and results
    performers = hotmovies.stash_action(
        "performerByName", {"name": "Katy Rose"})
    assert performers == [{"name": "Katy Rose", "url": PERFORMER_URL}]


def test_fragment_lookups(monkeypatch):
    monkeypatch.setattr(
        hotmovies, "fetch_scene", lambda url: {"title": "clip", "url": url})
    monkeypatch.setattr(
        hotmovies, "fetch_performer",
        lambda url: {"name": "Katy Rose", "url": url})

    scene = hotmovies.stash_action(
        "sceneByFragment", {"urls": [CLIP_URL]})
    assert scene == {"title": "clip", "url": CLIP_URL}
    performer = hotmovies.stash_action(
        "performerByFragment", {"urls": [PERFORMER_URL]})
    assert performer == {"name": "Katy Rose", "url": PERFORMER_URL}
