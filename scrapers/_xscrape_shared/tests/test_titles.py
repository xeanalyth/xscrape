import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "titles", ROOT / "xscrape_common" / "titles.py")
titles = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(titles)


def test_normalise_title_folds_case_accents_and_punctuation():
    assert titles.normalise_title("  Antonio Peña - Handjob  ") == (
        "antonio pena handjob")
    assert titles.normalise_title("ROCK & ROLL") == "rock and roll"
    assert titles.normalise_title("VEM DE UM, SAFADO!") == "vem de um safado"
    assert titles.normalise_title("") == ""


def test_pick_best_prefers_exact_then_prefix():
    items = [
        {"title": "Mila Pie - Blonde Babe In White Shirt 2"},
        {"title": "Mila Pie"},
        {"title": "Mila Pie - Blonde Babe In White Shirt"},
    ]
    wanted = "Mila Pie - Blonde Babe In White Shirt"
    assert titles.pick_best(items, wanted) is items[2]
    assert titles.pick_best(items, "Mila Pie") is items[1]


def test_pick_best_matches_partial_and_reordered_titles():
    items = [
        {"title": "I surprise my little stepsister with my shirt on"},
        {"title": "Stepbrother's Shower Surprise: Bellatrix Taboo Encounter"},
    ]
    wanted = items[1]
    assert titles.pick_best(items, "stepbrother shower surprise") is wanted
    assert titles.pick_best(items, "shower surprise bellatrix") is wanted
    assert titles.pick_best(items, "bellatrix taboo encounter") is wanted


def test_pick_best_matches_a_middle_fragment():
    items = [
        {"title": "Big Black Cock For Sexy Ebony September Reign"},
        {"title": "Big Black Cock For Kleio"},
    ]
    assert titles.pick_best(items, "Cock For Kleio") is items[1]


def test_pick_best_rejects_unrelated_results():
    items = [
        {"title": "Cumming inside my wife's hot friend, every day"},
        {"title": "Son's Best Friend Cums Inside Busty Mom"},
    ]
    assert titles.pick_best(items, "bellatrix taboo encounter") is None


def test_pick_best_rejects_a_generic_word_overlap():
    items = [
        {"title": "Hot babe vibed and machine fucked"},
        {"title": "Amateur brunette slut with big naturals and big ass"},
    ]
    # Two of three shared words sounds close, but the rest of the result
    # contradicts the query, so the hit is not trustworthy.
    assert titles.pick_best(items, "Hot Babe Wild") is None


def test_pick_best_handles_empty_inputs():
    assert titles.pick_best([], "anything") is None
    item = {"title": "Anything"}
    assert titles.pick_best([item], "") is item


def test_pick_best_accepts_name_key_and_custom_normaliser():
    items = [{"name": "Lana Rhoades"}, {"name": "Lana Rhoades Webcam"}]
    assert titles.pick_best(items, "lana rhoades") is items[0]

    def strip_site(value):
        return titles.normalise_title(str(value).replace("- Site", ""))

    items = [{"title": "Scene - Site"}, {"title": "Scene Two - Site"}]
    assert titles.pick_best(items, "Scene", normalise=strip_site) is items[0]


def test_pick_best_threshold_override_can_accept_weaker_matches():
    items = [{"title": "Unrelated Long Title About Nothing"}]
    wanted = "unrelated tonight"
    assert titles.pick_best(items, wanted) is None
    assert titles.pick_best(items, wanted, threshold=0.4) is items[0]
