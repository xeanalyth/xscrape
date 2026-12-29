import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "xscrape_common"
SPEC = importlib.util.spec_from_file_location("stash", ROOT / "stash.py")
stash = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stash)
apply_field_aliases = stash.apply_field_aliases
coerce_stash_field = stash.coerce_stash_field



def test_scene_duration_stays_integer():
    assert coerce_stash_field("duration", 5105) == 5105
    assert coerce_stash_field("duration", "5105") == 5105
    assert coerce_stash_field("duration", 5105.0) == 5105
    assert coerce_stash_field("duration", "5105", movie=True) == "5105"
    assert coerce_stash_field("duration", 5105, movie=True) == "5105"


def test_performer_numeric_fields_become_strings():
    assert coerce_stash_field("height", 178) == "178"
    assert coerce_stash_field("weight", 53.0) == "53"


def test_circumcised_bool_becomes_label():
    assert coerce_stash_field("circumcised", True) == "Cut"
    assert coerce_stash_field("circumcised", False) == "Uncut"
    assert coerce_stash_field("circumcised", "Cut") == "Cut"


def test_other_fields_unchanged():
    assert coerce_stash_field("title", 42) == 42
    assert coerce_stash_field("duration", None) is None


def test_normalise_stash_result_keeps_scene_duration_integer():
    scene = stash.normalise_stash_result({
        "title": "Example",
        "duration": "5105",
        "performers": [{"name": "One", "height": 178, "weight": 53.0}],
    })
    assert scene["duration"] == 5105
    assert scene["performers"][0]["height"] == "178"
    assert scene["performers"][0]["weight"] == "53"


def test_normalise_stash_result_stringifies_movie_duration():
    group = stash.normalise_stash_result({
        "name": "Example Movie",
        "duration": 7380,
    })
    assert group["duration"] == "7380"


def test_field_aliases():
    assert apply_field_aliases("description", "x", {"description": "details"}) == (
        "details", "x")
    assert apply_field_aliases("rating", 7, {"rating": None}) == (None, None)
    assert apply_field_aliases("title", "x", {}) == ("title", "x")
