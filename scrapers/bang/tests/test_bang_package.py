"""Package wiring for the xscrape Bang package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "bang_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
    "groupByURL",
    "galleryByURL",
    "galleryByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def manifest_files():
    text = manifest_text().split("files:", 1)[1]
    return re.findall(r"^- (.+)$", text, re.M)


def test_manifest_id_matches_directory():
    assert re.search(r"^id: bang$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["bang.yml", "bang_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "bang.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "bang_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_all_site_domains():
    text = (PACKAGE / "bang.yml").read_text(encoding="utf-8")
    for domain in ("bang.com", "bangpremium.com", "yngr.com"):
        for path in ("video/", "pornstar/", "dvd/", "photos/"):
            assert f"{domain}/{path}" in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("bang_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.bang.com"
    assert module.is_scene_url(
        "https://www.bang.com/video/VrVHwUWK3kBdi0WG/slug")
    assert module.is_scene_url(
        "https://bangpremium.com/video/VrVHwUWK3kBdi0WG/slug")
    assert module.is_scene_url(
        "https://www.yngr.com/video/VrVHwUWK3kBdi0WG/slug")
    assert module.is_performer_url(
        "https://www.bang.com/pornstar/VrF44rrRn8NVi0Vo/melania")
    assert module.is_group_url(
        "https://www.bang.com/dvd/VrVHTkWK3kBdi0Vn/slug")
    assert module.is_gallery_url(
        "https://www.bang.com/photos/avJFeN44IECbB_TD/slug")
    assert not module.is_scene_url(
        "https://www.bang.com/search?term=melania")
