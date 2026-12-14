import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "tags", ROOT / "xscrape_common" / "tags.py")
tags = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tags)


def test_normalise_tag_name_title_cases_and_preserves_acronyms():
    assert tags.normalise_tag_name("ass fuck") == "Ass Fuck"
    assert tags.normalise_tag_name("big_ass") == "Big Ass"
    assert tags.normalise_tag_name("blow-job") == "Blow Job"
    assert tags.normalise_tag_name("18-25") == "18-25"
    assert tags.normalise_tag_name("hd porn") == "HD Porn"
    assert tags.normalise_tag_name("hq porn") == "HQ Porn"
    assert tags.normalise_tag_name("pov") == "POV"
    assert tags.normalise_tag_name("pov blowjob") == "POV Blowjob"
    assert tags.normalise_tag_name("bbc") == "BBC"
    assert tags.normalise_tag_name("bts") == "BTS"
    assert tags.normalise_tag_name("cheating with bbc") == "Cheating With BBC"
    assert tags.normalise_tag_name("milf") == "MILF"
    assert tags.normalise_tag_name("  Teen   ") == "Teen"
    assert tags.normalise_tag_name("OnlyFans") == "OnlyFans"
    assert tags.normalise_tag_name("60fps") == "60FPS"


def test_bbc_stays_uppercase_when_adjacent_to_another_word():
    assert tags.normalise_tag_name("bbcs") == "BBCs"
    assert tags.normalise_tag_name("8 bbcs") == "8 BBCs"
    assert tags.normalise_tag_name("bbcslut") == "BBCslut"
    assert tags.normalise_tag_name("bigbbc") == "BigBBC"
    assert tags.normalise_tag_name("OnlyFansbbc") == "OnlyFansBBC"
    assert tags.normalise_tag_name("bbc-addict") == "BBC Addict"
    # Short embedded acronyms must not corrupt ordinary words.
    assert tags.normalise_tag_name("poverty") == "Poverty"


def test_mmf_and_ffm_stay_uppercase_when_embedded():
    assert tags.normalise_tag_name("mmf") == "MMF"
    assert tags.normalise_tag_name("ffm") == "FFM"
    assert tags.normalise_tag_name("mmf threesome") == "MMF Threesome"
    assert tags.normalise_tag_name("ffm threesome") == "FFM Threesome"
    assert tags.normalise_tag_name("mmfthreesome") == "MMFthreesome"
    assert tags.normalise_tag_name("ffmfun") == "FFMfun"
    assert tags.normalise_tag_name("mmf/ffm") == "MMF/FFM"
    assert tags.normalise_tag_name("mmf-addict") == "MMF Addict"


def test_split_compound_tag_name_breaks_camel_case():
    assert tags.split_compound_tag_name("GroupSex") == "Group Sex"
    assert tags.split_compound_tag_name("HighDefinition") == "High Definition"
    assert tags.split_compound_tag_name("groupsex") == "groupsex"
    assert tags.split_compound_tag_name("POV") == "POV"
    # Opt-in only: sites with deliberate mixed-case names do not call this.
    assert tags.split_compound_tag_name("OnlyFans") == "Only Fans"


def test_dedupe_names_is_case_insensitive_after_normalisation():
    assert tags.dedupe_names(["Anal", "anal", "", " Big  Ass "]) == [
        "Anal",
        "Big Ass",
    ]


def test_normalise_tag_list_strips_urls_and_duplicates():
    result = tags.normalise_tag_list([
        {"name": "hd porn"},
        {"name": "HD Porn", "url": "https://example/tag"},
        {"name": "big_ass"},
        {"name": ""},
        "blow-job",
        {"name": "Blow Job"},
    ])
    assert result == [
        {"name": "HD Porn"},
        {"name": "Big Ass"},
        {"name": "Blow Job"},
    ]
