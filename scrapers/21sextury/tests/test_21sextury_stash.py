import hashlib
import importlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

tz = importlib.import_module("21sextury_scraper")

SCENE = {
    "clip_id": 291521,
    "title": "A Roommate's Duty",
    "description": (
        "Matty Mila Perez is on her hands and knees searching for her ring. "
        "Her helpful roommate, Lorenzo Viota, offers to help."
    ),
    "clip_length": "00:32:48",
    "length": 1968,
    "release_date": "2026-10-11",
    "sitename": "assholefever",
    "sitename_pretty": "Assholefever",
    "studio_name": "Asshole fever",
    "url_title": "A-Roommates-Duty",
    "pictures": {
        "1920x1080": "/164903/164903_01/previews/2/242/top_1_1920x1080/164903_01_01.jpg",
        "nsfw": {
            "top": {
                "1920x1080": (
                    "/164903/164903_01/previews/2/242/"
                    "top_1_1920x1080/164903_01_01.jpg"
                )
            }
        },
    },
    "actors": [
        {
            "actor_id": "97820",
            "name": "Lorenzo Viota",
            "gender": "male",
            "url_name": "Lorenzo-Viota",
        },
        {
            "actor_id": "124952",
            "name": "Matty Mila Perez",
            "gender": "female",
            "url_name": "Matty-Mila-Perez",
        },
    ],
    "categories": [
        {"category_id": "4273", "name": "Brunette", "url_name": "Brunette"},
        {"category_id": "4282", "name": "Anal", "url_name": "Anal"},
        {
            "category_id": "4320",
            "name": "Deepthroat",
            "url_name": "Deepthroat",
        },
    ],
    "content_tags": ["straight"],
}

PERFORMER = {
    "actor_id": 124952,
    "name": "Matty Mila Perez",
    "gender": "female",
    "url_name": "Matty-Mila-Perez",
    "description": "Matty Mila Perez is a performer.",
    "availableOnSite": ["assholefever"],
    "pictures": {
        "500x750": "/124952/124952_500x750.jpg",
    },
    "attributes": {
        "alternate_names": "Matty Perez",
        "eye_color": "Brown",
        "hair_color": "Brunette",
        "ethnicity": "Caucasian",
        "height": "5' 5\"",
        "weight": "120 lbs",
        "home": "United States",
    },
}


def test_scene_and_performer_ids_from_urls():
    assert tz.scene_id_from(
        "https://www.21sextury.com/en/video/assholefever/"
        "A-Roommates-Duty/291521"
    ) == "291521"
    assert tz.scene_id_from(
        "https://www.21sextury.com/en/video/291521") == "291521"
    assert tz.scene_id_from("291521") == "291521"
    assert tz.performer_id_from(
        "https://www.21sextury.com/en/pornstar/view/Matty-Mila-Perez/124952"
    ) == "124952"


def test_parse_scene():
    scene = tz.parse_scene(SCENE)
    assert scene["title"] == "A Roommate's Duty"
    assert scene["code"] == "291521"
    assert scene["url"] == (
        "https://www.21sextury.com/en/video/assholefever/"
        "A-Roommates-Duty/291521"
    )
    assert scene["date"] == "2026-10-11"
    assert scene["duration"] == 1968
    assert scene["studio"] == {"name": "Asshole fever"}
    assert scene["image"] == (
        "https://images03-fame.gammacdn.com/movies/164903/164903_01/"
        "previews/2/242/top_1_1920x1080/164903_01_01.jpg"
    )
    performers = {item["name"]: item for item in scene["performers"]}
    assert {"Lorenzo Viota", "Matty Mila Perez"} <= set(performers)
    assert performers["Matty Mila Perez"]["url"] == (
        "https://www.21sextury.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952"
    )
    assert {"name": "Deepthroat"} in scene["tags"]
    assert "ring" in scene["details"]


def test_parse_performer():
    performer = tz.parse_performer(PERFORMER)
    assert performer["name"] == "Matty Mila Perez"
    assert performer["url"] == (
        "https://www.21sextury.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952"
    )
    assert performer["image"] == (
        "https://images03-fame.gammacdn.com/actors/124952/124952_500x750.jpg"
    )
    assert performer["gender"] == "FEMALE"
    assert performer["height"] == "165"
    assert performer["weight"] == "54"
    assert performer["aliases"] == "Matty Perez"


def test_clean_title_strips_site_and_resolution():
    assert tz.clean_title(
        "A Roommates Duty - 21Sextury - 1080p.mp4"
    ) == "A Roommates Duty"
    assert tz.clean_title(
        "A Roommates Duty - 21 Sextury.com.mp4"
    ) == "A Roommates Duty"


def test_algolia_queries_are_limited_to_21sextury(monkeypatch):
    calls = []

    def fake_search(index, payload):
        calls.append((index, payload))
        return {"hits": []}

    monkeypatch.setattr(tz, "algolia_search", fake_search)
    tz.scene_search("Roommates Duty")
    tz.scene_by_id("291521")
    tz.performer_search("Matty Mila Perez")
    tz.performer_by_id("124952")

    assert calls[0][0] == "all_scenes"
    assert calls[0][1]["filters"] == "network_id:7"
    assert calls[1][0] == "all_scenes"
    assert calls[1][1]["filters"] == "clip_id:291521"
    assert calls[2][0] == "all_actors_latest_desc"
    assert calls[2][1]["filters"] == "network_id:7"
    assert calls[3][0] == "all_actors_latest_desc"
    assert calls[3][1]["filters"] == (
        "actor_id:124952 AND network_id:7")


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
