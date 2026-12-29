import hashlib
import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    spec = importlib.util.spec_from_file_location(
        "hotguyshouse_scraper", ROOT / "hotguyshouse_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_definition():
    return yaml.safe_load((ROOT / "hotguyshouse.yml").read_text(encoding="utf-8"))


def test_all_actions_are_scripts():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert action in definition
    text = (ROOT / "hotguyshouse.yml").read_text(encoding="utf-8")
    assert "scrapeJson" not in text
    assert "jsonScrapers" not in text
    assert "hotguyshouse.com/video/" in text
    assert "hotguyshouse.com/model/" in text
    assert "hotguyshouse_scraper.py" in text
    assert "hgf_network_scraper.py" not in text
    assert "action: script" in text


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_wrapper_passes_hotguyshouse_site(monkeypatch):
    script = load_script()
    seen = {}

    def fake_main(argv):
        seen["argv"] = argv
        return 0

    monkeypatch.setattr(script, "_network_main", fake_main)
    assert script.main(["--stash", "sceneByURL"]) == 0
    assert seen["argv"][:2] == ["--site", "hotguyshouse"]
