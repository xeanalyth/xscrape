import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import adulttime_scraper as at  # noqa: E402

SCENE = {
    "clip_id": 197448,
    "title": "Shadowbanned: Part 3",
    "description": "Cady investigates. </br></br>Jamie returns.",
    "clip_length": "00:32:12",
    "length": 1932,
    "release_date": "2021-11-14",
    "sitename": "burningangel",
    "sitename_pretty": "Burning Angel",
    "studio_name": "Burning Angel",
    "network_name": "Burning Angel",
    "network_id": "5",
    "availableOnSite": ["burningangel"],
    "url_title": "Shadowbanned-Part-3",
    "pictures": {
        "960x544": "/56637/56637_03/previews/2/174/top_1_960x544/56637_03_01.jpg",
        "nsfw": {
            "top": {
                "960x544": "/56637/56637_03/previews/2/174/top_1_960x544/56637_03_01.jpg"
            }
        },
    },
    "actors": [
        {
            "actor_id": "27577",
            "name": "Jessie Lee",
            "gender": "female",
            "url_name": "Jessie-Lee",
        },
        {
            "actor_id": "52116",
            "name": "Rocky Emerson",
            "gender": "female",
            "url_name": "Rocky-Emerson",
        },
    ],
    "categories": [
        {"category_id": "4273", "name": "Brunette", "url_name": "Brunette"},
        {"category_id": "4334", "name": "Lesbian", "url_name": "Lesbian"},
    ],
    "content_tags": ["lesbian"],
    "trailers": {
        "480p": "https://cdn.example/tr_480p.mp4",
        "1080p": "https://cdn.example/tr_1080p.mp4",
    },
}

PERFORMER = {
    "actor_id": 52116,
    "name": "Rocky Emerson",
    "gender": "female",
    "url_name": "Rocky-Emerson",
    "description": "Rocky Emerson is a performer.",
    "availableOnSite": ["burningangel"],
    "pictures": {
        "150x225": "/52116/52116_150x225.jpg",
        "500x750": "/52116/52116_500x750.jpg",
    },
    "attributes": {
        "alternate_names": "Rocky",
        "eye_color": "Hazel",
        "hair_color": "Brunette",
        "ethnicity": "Caucasian",
        "height": "5' 7\"",
        "weight": "130 lbs",
        "home": "United States",
    },
}

SCENE_URL = (
    "https://www.burningangel.com/en/video/burningangel/"
    "Shadowbanned-Part-3/197448"
)
PERFORMER_URL = (
    "https://www.burningangel.com/en/pornstar/view/Rocky-Emerson/52116"
)


def test_scene_ids_and_urls():
    assert at.scene_id_from(SCENE_URL) == "197448"
    assert at.scene_id_from("197448") == "197448"
    assert at.performer_id_from(PERFORMER_URL) == "52116"


def test_parse_scene():
    scene = at.parse_scene(SCENE)
    assert scene["title"] == "Shadowbanned: Part 3"
    assert scene["code"] == "197448"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2021-11-14"
    assert scene["duration"] == 1932
    assert scene["studio"] == {"name": "Burning Angel"}
    assert scene["image"].startswith(
        "https://images03-fame.gammacdn.com/movies/")
    performer_names = {item["name"] for item in scene["performers"]}
    assert {"Jessie Lee", "Rocky Emerson"} <= performer_names
    assert {"name": "Lesbian"} in scene["tags"]
    assert "\n" in scene["details"]


def test_parse_performer():
    performer = at.parse_performer(PERFORMER)
    assert performer["name"] == "Rocky Emerson"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://images03-fame.gammacdn.com/actors/52116/52116_500x750.jpg")
    assert performer["gender"] == "FEMALE"
    assert performer["height"] == "170"
    assert performer["weight"] == "59"
    assert performer["aliases"] == "Rocky"


def test_clean_title_strips_site_and_resolution():
    assert at.clean_title(
        "Shadowbanned Part 3 - Burning Angel - 1080p.mp4"
    ) == "Shadowbanned Part 3"
    assert at.clean_title(
        "Shadowbanned Part 3 - BurningAngel.com.mp4"
    ) == "Shadowbanned Part 3"


def test_burningangel_routes_through_adulttime_catalogue():
    assert at._source_for_url(SCENE_URL) == "adulttime"
    assert "burningangel" in at.PUBLIC_DOMAINS
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    actions = (ROOT / "adulttime.yml").read_text(encoding="utf-8")
    for pattern in (
        "burningangel.com/en/video/",
        "burningangel.com/en/pornstar/",
    ):
        assert pattern in manifest
        assert pattern in actions
    assert "burningangel" in at.SITE_STUDIO_MAP
