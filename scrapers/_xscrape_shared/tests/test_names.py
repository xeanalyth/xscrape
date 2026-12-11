import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "names", ROOT / "xscrape_common" / "names.py")
names = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(names)


def test_normalise_performer_name_converts_separators_and_camel_case():
    assert names.normalise_performer_name("Harley-Brown") == "Harley Brown"
    assert names.normalise_performer_name("Harley_Brown") == "Harley Brown"
    assert names.normalise_performer_name("HarleyBrown") == "Harley Brown"
    assert names.normalise_performer_name("  Harley   Brown  ") == "Harley Brown"
    assert names.normalise_performer_name("Jordi ENP") == "Jordi ENP"
    assert names.normalise_performer_name("JordiENP") == "Jordi ENP"


def test_dedupe_performer_names_is_case_insensitive_after_normalisation():
    assert names.dedupe_performer_names([
        "Harley Brown", "harley-brown", "HARLEY_BROWN", "", "Ainara",
    ]) == ["Harley Brown", "Ainara"]


def test_sanitise_performer_names_removes_redundant_single_words():
    assert names.sanitise_performer_names([
        "Harley Brown", "Harley", "Brown", "Ainara",
    ]) == ["Harley Brown", "Ainara"]


def test_sanitise_performer_names_keeps_single_words_without_full_name():
    assert names.sanitise_performer_names([
        "Harley Brown", "Harley", "Sugar",
    ]) == ["Harley Brown", "Harley", "Sugar"]
