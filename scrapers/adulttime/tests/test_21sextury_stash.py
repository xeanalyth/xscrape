import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import adulttime_scraper as at  # noqa: E402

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

SCENE_URL = (
    "https://www.21sextury.com/en/video/assholefever/"
    "A-Roommates-Duty/291521"
)
PERFORMER_URL = (
    "https://www.21sextury.com/en/pornstar/view/Matty-Mila-Perez/124952"
)


def test_scene_and_performer_ids_from_urls():
    assert at.scene_id_from(SCENE_URL) == "291521"
    assert at.scene_id_from(
        "https://www.21sextury.com/en/video/291521") == "291521"
    assert at.scene_id_from("291521") == "291521"
    assert at.performer_id_from(PERFORMER_URL) == "124952"


def test_parse_scene_uses_21sextury_source_url():
    scene = at.parse_scene(SCENE, SCENE_URL)
    assert scene["title"] == "A Roommate's Duty"
    assert scene["code"] == "291521"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-10-11"
    assert scene["duration"] == 1968
    assert scene["studio"] == {"name": "Asshole fever"}
    assert scene["image"] == (
        "https://images03-fame.gammacdn.com/movies/164903/164903_01/"
        "previews/2/242/top_1_1920x1080/164903_01_01.jpg"
    )
    performers = {item["name"]: item for item in scene["performers"]}
    assert {"Lorenzo Viota", "Matty Mila Perez"} <= set(performers)
    assert performers["Matty Mila Perez"]["url"] == PERFORMER_URL
    assert {"name": "Deepthroat"} in scene["tags"]
    assert "ring" in scene["details"]


def test_parse_scene_maps_21sextury_network_studio():
    hit = {
        **SCENE,
        "availableOnSite": ["assholefever"],
        "network_id": "7",
        "network_name": "21 Sextury",
        "mainChannel": {
            "id": "assholefever", "name": "Asshole Fever", "type": "channel"},
    }
    scene = at.parse_scene(hit)
    assert scene["url"] == (
        "https://www.assholefever.com/en/video/assholefever/"
        "A-Roommates-Duty/291521"
    )
    assert scene["studio"] == {
        "name": "Asshole Fever",
        "parent": {"name": "21 Sextury (Network)"},
    }


def test_parse_performer():
    performer = at.parse_performer(PERFORMER, PERFORMER_URL)
    assert performer["name"] == "Matty Mila Perez"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://images03-fame.gammacdn.com/actors/124952/124952_500x750.jpg"
    )
    assert performer["gender"] == "FEMALE"
    assert performer["height"] == "165"
    assert performer["weight"] == "54"
    assert performer["aliases"] == "Matty Perez"


def test_clean_title_strips_site_and_resolution():
    assert at.clean_title(
        "A Roommates Duty - 21Sextury - 1080p.mp4"
    ) == "A Roommates Duty"
    assert at.clean_title(
        "A Roommates Duty - 21 Sextury.com.mp4"
    ) == "A Roommates Duty"


def test_21sextury_routes_through_adulttime_catalogue():
    assert at._source_for_url(SCENE_URL) == "adulttime"
    assert "21sextury" in at.PUBLIC_DOMAINS
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    actions = (ROOT / "adulttime.yml").read_text(encoding="utf-8")
    for pattern in (
        "21sextury.com/en/video/",
        "21sextury.com/en/pornstar/",
    ):
        assert pattern in manifest
        assert pattern in actions
