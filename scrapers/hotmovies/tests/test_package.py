"""Package wiring for the xscrape HotMovies package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "hotmovies_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
    "groupByURL",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def test_manifest_id_matches_directory():
    assert re.search(r"^id: hotmovies$", manifest_text(), re.M)
    assert re.search(r'^name: "HotMovies \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["hotmovies.yml", "hotmovies_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "hotmovies.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "hotmovies_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_clip_movie_and_performer_paths():
    text = (PACKAGE / "hotmovies.yml").read_text(encoding="utf-8")
    assert "hotmovies.com/adult-clips/" in text
    assert "hotmovies.com/" in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("hotmovies_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.hotmovies.com"
    assert module.is_scene_url(
        "https://www.hotmovies.com/adult-clips/123/example-clip")
    assert module.is_scene_url("https://hotmovies.com/adult-clips/123")
    assert not module.is_scene_url(
        "https://www.hotmovies.com/123/example-porn-video.html")
    assert module.is_group_url(
        "https://www.hotmovies.com/123/example-movie-porn-video.html")
    assert not module.is_group_url(
        "https://www.hotmovies.com/adult-clips/123/example-clip")
    assert module.is_performer_url(
        "https://www.hotmovies.com/456/example-name-pornstar.html")
    assert not module.is_performer_url(
        "https://www.hotmovies.com/porn-star/search?q=Example")
