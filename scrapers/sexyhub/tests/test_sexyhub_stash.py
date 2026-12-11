import hashlib
import importlib.util
import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRAPER = ROOT / "sexyhub_scraper.py"


def test_search_does_not_use_sexyhub_token_domain():
    text = (ROOT / "sexyhub_scraper.py").read_text(encoding="utf-8")
    block = text.split("domains = [", 1)[1].split("]", 1)[0]
    assert '"danejones"' in block
    assert '"lesbea"' in block
    assert '"sexyhub"' not in block
    assert "aylo_domains.site_name = _site_name" in text


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def _load_scraper(monkeypatch):
    """Import the scraper with the community AyloAPI/py_common modules stubbed."""
    aylo = types.ModuleType("AyloAPI")
    domains = types.ModuleType("AyloAPI.domains")
    domains.site_name = lambda url: "danejones"
    scrape = types.ModuleType("AyloAPI.scrape")
    for name in (
            "gallery_from_fragment", "gallery_from_url",
            "performer_from_fragment", "performer_from_url",
            "performer_search", "scene_from_fragment", "scene_from_url",
            "scene_search"):
        setattr(scrape, name, lambda *args, **kwargs: None)
    aylo.domains = domains
    aylo.scrape = scrape

    py_common = types.ModuleType("py_common")
    log = types.ModuleType("py_common.log")
    log.error = lambda *args, **kwargs: None
    log.warning = lambda *args, **kwargs: None
    util = types.ModuleType("py_common.util")
    util.dig = lambda *args, **kwargs: None
    util.replace_all = lambda obj, *args, **kwargs: obj
    util.replace_at = lambda obj, *args, **kwargs: obj
    py_common.log = log
    py_common.util = util

    for name, module in (
            ("AyloAPI", aylo), ("AyloAPI.domains", domains),
            ("AyloAPI.scrape", scrape), ("py_common", py_common),
            ("py_common.log", log), ("py_common.util", util)):
        monkeypatch.setitem(sys.modules, name, module)

    spec = importlib.util.spec_from_file_location(
        "sexyhub_scraper_under_test", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_title_only_query_fragment_gets_an_empty_id(monkeypatch):
    module = _load_scraper(monkeypatch)
    captured = {}

    def fake_scene_from_fragment(payload, **kwargs):
        captured.update(payload)
        return {}

    monkeypatch.setattr(module, "scene_from_fragment", fake_scene_from_fragment)

    module.stash_action(
        "sceneByQueryFragment", {"title": "Eating Ass And Fucking In The Hallway"},
        ["danejones"])

    assert captured["title"] == "Eating Ass And Fucking In The Hallway"
    assert captured["id"] == ""


def test_url_fragment_keeps_its_id(monkeypatch):
    module = _load_scraper(monkeypatch)
    captured = {}

    def fake_scene_from_fragment(payload, **kwargs):
        captured.update(payload)
        return {}

    monkeypatch.setattr(module, "scene_from_fragment", fake_scene_from_fragment)

    module.stash_action(
        "sceneByFragment",
        {"id": "4218691", "url": "https://www.danejones.com/scene/4218691/x"},
        ["danejones"])

    assert captured["id"] == "4218691"
