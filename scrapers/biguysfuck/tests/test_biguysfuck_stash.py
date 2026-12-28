import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_definition():
    return yaml.safe_load((ROOT / "biguysfuck.yml").read_text(encoding="utf-8"))


def test_all_actions_are_scripts():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert action in definition
    text = (ROOT / "biguysfuck.yml").read_text(encoding="utf-8")
    assert "scrapeJson" not in text
    assert "jsonScrapers" not in text
    assert "biguysfuck_scraper.py" in text
    assert "hgf_network_scraper.py" not in text
    assert "action: script" in text


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_trigger_words_function_and_cli():
    shared = ROOT.parent / "_xscrape_shared"
    if str(shared) not in sys.path:
        sys.path.insert(0, str(shared))
    spec = importlib.util.spec_from_file_location(
        "biguysfuck_scraper_test", ROOT / "biguysfuck_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.trigger_words() == ["BiGuysFuck", "Bi Guys Fuck"]

    result = subprocess.run(
        [sys.executable, str(ROOT / "biguysfuck_scraper.py"),
         "--trigger-words"],
        capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == ["BiGuysFuck", "Bi Guys Fuck"]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
