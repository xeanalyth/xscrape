import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SITE_PAGE_NAMES = [
    ("RK Prime", "RKPrime"),
    ("We Live Together", "WeLiveTogether"),
    ("Cum Fiesta", "CumFiesta"),
    ("Crazy College GFs", "CrazyCollegeGFs"),
    ("Look At Her Now", "LookAtHerNow"),
    ("Dare Dorm", "DareDorm"),
    ("Money Talks", "MoneyTalks"),
    ("Moms Lick Teens", "MomsLickTeens"),
    ("Moms Bang Teens", "MomsBangTeens"),
    ("Teens Love Huge Cocks", "TeensLoveHugeCocks"),
    ("Lil Humpers", "LilHumpers"),
    ("Reckless in Miami", "RecklessInMiami"),
    ("Sneaky Sex", "SneakySex"),
    ("In the VIP", "InTheVIP"),
    ("Work Me Harder", "WorkMeHarder"),
    ("Hot Girls Game", "HotGirlsGame"),
    ("Milf Hunter", "MilfHunter"),
    ("Big Naturals", "BigNaturals"),
    ("Monster Curves", "MonsterCurves"),
    ("rks", None),
    ("GF Leaks", "GFLeaks"),
    ("Bad Tow Truck", "BadTowTruck"),
    ("Captain Stabbin", "CaptainStabbin"),
    ("First Time Auditions", "FirstTimeAuditions"),
]
EXPECTED_TRIGGER_WORDS = ["RealityKings", "Reality Kings"]
for spaced, joined in SITE_PAGE_NAMES:
    EXPECTED_TRIGGER_WORDS.append(spaced)
    if joined:
        EXPECTED_TRIGGER_WORDS.append(joined)


def load_scraper():
    family = ROOT.parent / "_xscrape_aylo"
    if str(family) not in sys.path:
        sys.path.insert(0, str(family))
    spec = importlib.util.spec_from_file_location(
        "realitykings_scraper_test", ROOT / "realitykings_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_documents_metadata_only_package():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "Metadata-only" in manifest
    assert "no yt-dlp extractor" in manifest
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "realitykings.yml").read_text(encoding="utf-8")
    for action in (
        "galleryByURL",
        "galleryByFragment",
        "sceneByURL",
        "sceneByFragment",
        "sceneByName",
        "sceneByQueryFragment",
        "performerByURL",
        "performerByName",
        "performerByFragment",
    ):
        assert f"{action}:" in text
    assert "--stash" in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "realitykings_scraper.py").read_text(encoding="utf-8")
    assert 'main_for("realitykings", arguments)' in text


def test_trigger_words_cover_all_realitykings_sites():
    module = load_scraper()
    words = module.trigger_words()
    assert words == EXPECTED_TRIGGER_WORDS
    for spaced, joined in SITE_PAGE_NAMES:
        assert spaced in words
        if joined:
            assert joined in words
    assert len(words) == len({word.casefold() for word in words})


def test_trigger_words_cli_prints_json_without_network(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "realitykings_scraper.py"),
         "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == EXPECTED_TRIGGER_WORDS
