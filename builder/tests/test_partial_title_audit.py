import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import partial_title_audit as audit  # noqa: E402


def test_variants_split_a_title_into_distinct_fragments():
    variants = audit.variants("Big Black Cock For Kleio")
    assert len(variants) == 4
    assert len(set(variants)) == len(variants)
    assert variants[0].startswith("Big Black")
    assert variants[-1] == "Big Black"
    assert all(variant != "Big Black Cock For Kleio" for variant in variants)


def test_variants_short_title_is_too_short():
    assert audit.variants("Booty For Days") == []


def test_norm_url_and_title_ignore_scheme_www_and_punctuation():
    assert audit.norm_url(
        "https://www.example.test/video/One/?x=1") == (
            "example.test/video/one")
    assert audit.norm_title("Fiance's Fumble - Part 1") == (
        "fiance s fumble part 1")


def test_title_score_prefers_split_friendly_titles():
    assert audit.title_score("One Two Three Four Five Six") < (
        audit.title_score("Short"))
    assert audit.title_score("One Two Three Four Five Six") < (
        audit.title_score(" ".join(str(i) for i in range(25))))


def test_matrix_value_maps_audit_statuses():
    assert audit.matrix_value("PASS") is True
    for status in ("PARTIAL", "WRONG", "NO_RESULTS"):
        assert audit.matrix_value(status) is False
    for status in ("TOO_SHORT", "NO_TARGET", "CRASH", None):
        assert audit.matrix_value(status) is None
