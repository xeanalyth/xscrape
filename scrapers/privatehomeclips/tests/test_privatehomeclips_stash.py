import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import privatehomeclips_scraper as phc  # noqa: E402

VIDEO = {
    "video_id": "7401995",
    "title": (
        "Cute babe in high heels Malena Morgan sucks and fucks "
        "Pepper Kesters strapon"
    ),
    "dir": "cute-babe-in-high-heels-malena-morgan",
    "description": "Malena Morgan,Pepper Kester",
    "post_date": "2020-02-13 00:05:03",
    "duration": "4:08",
    "thumbsrc": "https://cdn.example/preview.jpg",
    "categories": {
        "18": {"title": "Amateur", "dir": "amateur"},
        "11": {"title": "Lesbian", "dir": "lesbian"},
    },
    "tags": "strapon, foot fetish",
    "channel": {"title": "FULL VIDEO"},
    "csg_title": "mcprofits.com",
    "models": {"3084": {"title": "Pepper Kester"}},
    "models_suggested": ["Malena Morgan"],
}

SEARCH = {
    "videos": [
        {
            "video_id": "5736340",
            "title": "Malena Morgan Smoking Naked",
            "dir": "malena-morgan-smoking-naked",
            "post_date": "2019-07-23 00:00:00",
            "duration": "4:38",
            "scr": "https://cdn.example/1.jpg",
            "categories": "Amateur,Brunette,Fetish",
        },
        {
            "video_id": "6437156",
            "title": "Malena Morgan Solo Masturbation",
            "dir": "malena-morgan-solo-masturbation",
            "post_date": "2019-09-07 00:00:00",
            "duration": "21:45",
            "scr": "https://cdn.example/2.jpg",
            "categories": "Amateur,Brunette,HD",
            "content_source_name": "HClips Originals",
        },
    ]
}


def test_parse_video():
    scene = phc.parse_video(VIDEO)
    assert scene["title"] == VIDEO["title"]
    assert scene["code"] == "7401995"
    assert scene["date"] == "2020-02-13"
    assert scene["duration"] == 248
    assert scene["studio"] == {"name": "mcprofits.com"}
    assert {"name": "Pepper Kester"} in scene["performers"]
    assert {"name": "Malena Morgan"} in scene["performers"]
    assert {"name": "Amateur"} in scene["tags"]
    assert {"name": "foot fetish"} in scene["tags"]


def test_parse_video_dict_tags_use_titles():
    video = dict(VIDEO, tags={
        "199760": {"title": "Slim", "dir": "slim"},
        "191032": {"title": " Romantic ", "dir": "romantic"},
        "42": "Amateur",
    })
    scene = phc.parse_video(video)
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Amateur", "Lesbian", "Slim", "Romantic"]
    assert not any("{" in name or "}" in name or "'" in name for name in names)


def test_video_api_url():
    assert phc._video_api_url("7401995") == (
        "https://privatehomeclips.com/api/json/video/86400/"
        "7000000/7401000/7401995.json"
    )


def test_parse_scene_list():
    scenes = phc.parse_scene_list(SEARCH)
    assert scenes[0]["url"] == (
        "https://privatehomeclips.com/videos/5736340/"
        "malena-morgan-smoking-naked/"
    )
    assert scenes[0]["duration"] == 278
    assert scenes[1]["studio"] == {"name": "HClips Originals"}
    assert {"name": "HD"} in scenes[1]["tags"]


def test_clean_title_strips_site_and_resolution():
    assert phc.clean_title(
        "Malena Morgan Solo Masturbation - HClips.com - 1080p.mp4"
    ) == "Malena Morgan Solo Masturbation"


MODEL = {
    "model_id": "3084",
    "title": "Pepper Kester",
    "alias": "",
    "description": "A performer bio.",
    "screenshot1": "https://cdn.example/pepper.jpg",
    "height": "170",
    "weight": "55",
    "measurements": "34B-24-35",
    "birth_date": "23 June, 1991",
    "country": "us",
    "gender": "female",
    "dir": "pepper-kester",
}


def test_model_api_url():
    assert phc._model_api_url("pepper-kester") == (
        "https://privatehomeclips.com/api/json/model/86400/pe/pepper-kester.json")


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(phc, "http_json", lambda url: {"model": MODEL})
    performer = phc.fetch_performer(
        "https://privatehomeclips.com/models/pepper-kester/")
    assert performer["name"] == "Pepper Kester"
    assert performer["birthdate"] == "1991-06-23"
    assert performer["country"] == "US"
    assert performer["urls"] == [
        "https://privatehomeclips.com/models/pepper-kester/"]


def test_search_performers(monkeypatch):
    monkeypatch.setattr(phc, "_search_records", lambda query, limit=3: [{
        "video_id": "7401995",
    }])
    monkeypatch.setattr(phc, "http_json", lambda url: {
        "video": {"models": {"3084": {
            "title": "Pepper Kester",
            "dir": "pepper-kester",
            "img": "https://cdn.example/pepper.jpg",
        }}}
    })
    assert phc.search_performers("Pepper Kester") == [{
        "name": "Pepper Kester",
        "urls": ["https://privatehomeclips.com/models/pepper-kester/"],
        "image": "https://cdn.example/pepper.jpg",
    }]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
