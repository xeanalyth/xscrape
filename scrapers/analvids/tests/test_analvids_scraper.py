import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import analvids_scraper as av  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.analvids.com/watch/5608727/"
    "salacious_shalina_devine_initiates_an_ffm_threesome_with_her_cute_"
    "cleaner_and_handyman_gp3561"
)
BUSTY_URL = (
    "https://bustyworld.com/watch/5561008/"
    "big_boobed_bikini_babe_anissa_kate_tempts_the_pool_guy_into_steamy_"
    "anal_sex_gp3556"
)
MODEL_URL = "https://www.analvids.com/model/319211/cherry_kiss_ls"


def page(name):
    return av.parse_page((FIXTURES / name).read_text(encoding="utf-8"))


def test_scene_fragment_analvids():
    fragment = av.scene_fragment_from_page(page("scene_analvids.html"), SCENE_URL)

    assert fragment["title"] == (
        "Salacious Shalina Devine Initiates An FFM Threesome With Her Cute "
        "Cleaner And Handyman"
    )
    assert fragment["code"] == "GP3561"
    assert fragment["date"] == "2026-12-10"
    assert fragment["urls"] == [SCENE_URL]
    assert fragment["studio"] == {"name": "Porn World"}
    assert [item["name"] for item in fragment["performers"]] == [
        "Shalina Devine",
        "Lorenzo Viota",
        "Sami Hayes",
    ]
    assert fragment["performers"][0]["urls"] == [
        "https://www.analvids.com/model/228717/shalina_devine"
    ]
    assert "Sami Hayes" in fragment["details"]
    assert fragment["image"].startswith("https://cdn77-image.gtflixtv.com/")
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "BBC" not in tag_names
    assert "Anal" in tag_names
    assert "Facial Cumshot" in tag_names


def test_scene_fragment_bustyworld_uses_default_studio():
    fragment = av.scene_fragment_from_page(page("scene_bustyworld.html"), BUSTY_URL)

    assert fragment["code"] == "GP3556"
    assert fragment["studio"] == {"name": "DDF Busty"}
    assert [item["name"] for item in fragment["performers"]] == [
        "Anissa Kate",
        "Jay Snakes",
    ]


def test_performer_fragment():
    fragment = av.performer_fragment_from_page(page("performer.html"), MODEL_URL)

    assert fragment["name"] == "Cherry Kiss Ls"
    assert fragment["gender"] == "Female"
    assert fragment["country"] == "Colombian"
    assert fragment["urls"] == [MODEL_URL]
    assert fragment["image"].startswith("https://cdn77-image.gtflixtv.com/")
    assert "aliases" not in fragment


@pytest.mark.parametrize("title,expected", [
    ("Handyman GP3561", ("Handyman", "GP3561")),
    ("Cuck ... Curves Dtw 3128", ("Cuck ... Curves", "DTW3128")),
    ("Nathalie Kitten Sz239", ("Nathalie Kitten", "SZ239")),
    ("Anal 18", ("Anal 18", None)),
    ("Part 12", ("Part 12", None)),
    ("Scene 12", ("Scene 12", None)),
    ("No code here", ("No code here", None)),
])
def test_split_title_code(title, expected):
    assert av.split_title_code(title) == expected


def test_clean_title_strips_noise():
    assert av.clean_title(
        "Some_Scene.Title_720p.AnalVids.mp4") == "Some Scene Title"
    assert av.clean_title("Scene - PissVids") == "Scene"


def test_pick_best_prefers_code_match():
    terms = json.loads(
        (FIXTURES / "search_code.json").read_text(encoding="utf-8"))["terms"]
    best = av.pick_best(terms, "Something unrelated", "GP3561")

    assert best is not None
    assert best["name"].endswith("GP3561")


def test_scene_for_title_uses_search(monkeypatch):
    terms = json.loads(
        (FIXTURES / "search_code.json").read_text(encoding="utf-8"))["terms"]
    fragment = {"title": "Resolved scene", "code": "GP3561"}
    monkeypatch.setattr(av, "search_scenes", lambda query, limit=20: terms)
    monkeypatch.setattr(av, "scene_fragment", lambda url: fragment)

    assert av.scene_for_title("Handyman GP3561") == fragment


def test_stash_action_scene_url(monkeypatch):
    fragment = {"title": "Scene", "urls": [SCENE_URL]}
    monkeypatch.setattr(av, "scene_fragment", lambda url: fragment)

    assert av.stash_action("sceneByURL", {"url": SCENE_URL}) == fragment


def test_stash_action_fragment_uses_file_path(monkeypatch):
    fragment = {"title": "Scene", "urls": [SCENE_URL]}
    monkeypatch.setattr(av, "scene_for_title", lambda title: fragment)

    result = av.stash_action("sceneByQueryFragment", {
        "files": [{"path": "/data/media/Handyman GP3561.mp4"}],
    })

    assert result == fragment


def test_stash_result_normalises_tags():
    result = av._stash_result({"tags": ["bbc", "big_ass", {"name": "pov"}]})

    assert result["tags"] == [
        {"name": "BBC"},
        {"name": "Big Ass"},
        {"name": "POV"},
    ]


def test_scene_id_and_model_id():
    assert av.scene_id_from(SCENE_URL) == "5608727"
    assert av.model_id_from(MODEL_URL) == "319211"
    assert av.scene_id_from(MODEL_URL) is None
