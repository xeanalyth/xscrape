import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import txxx_scraper as txxx  # noqa: E402

VIDEO = {
    "video_id": "16574965",
    "title": "Digital Desire - Malena Morgan",
    "dir": "digital-desire-malena-morgan",
    "description": "Malena Morgan",
    "post_date": "2020-08-03 03:31:23",
    "duration": "11:34",
    "thumbsrc": "https://tn.txxx.tube/preview.jpg",
    "categories": {
        "12": {"title": "Brunette", "dir": "brunette"},
        "56": {"title": "Solo Female", "dir": "solo-girl"},
    },
    "channel": {"title": "FULL VIDEO"},
    "csg_title": "InPlayerAD",
    "models": {
        "44272": {
            "title": "Malena Morgan",
            "dir": "malena-morgan",
            "img": "https://tn.txxx.tube/models/44272.jpg",
        }
    },
    "models_suggested": ["Malena Morgan"],
}

SEARCH = {
    "videos": [
        {
            "video_id": "16574965",
            "title": "Digital Desire - Malena Morgan",
            "dir": "digital-desire-malena-morgan",
            "post_date": "2020-08-03 03:31:23",
            "duration": "11:34",
            "scr": "https://tn.txxx.tube/1.jpg",
            "categories": "Brunette,HD",
        },
        {
            "video_id": "17976891",
            "title": "Extreme Gangbang",
            "dir": "extreme-gangbang",
            "post_date": "2026-11-30 00:00:00",
            "duration": "25:00",
            "scr": "https://tn.txxx.tube/2.jpg",
            "categories": "Gangbang,HD",
            "content_source_name": "Txxx Originals",
        },
    ]
}


def test_parse_video():
    scene = txxx.parse_video(VIDEO)
    assert scene["title"] == "Digital Desire - Malena Morgan"
    assert scene["code"] == "16574965"
    assert scene["date"] == "2020-08-03"
    assert scene["duration"] == 694
    assert "studio" not in scene
    assert scene["performers"] == [{"name": "Malena Morgan"}]
    assert {"name": "Brunette"} in scene["tags"]


def test_parse_video_dict_tags_use_titles():
    video = dict(VIDEO, tags={
        "199760": {"title": "Slim", "dir": "slim"},
        "191032": {"title": " Romantic ", "dir": "romantic"},
        "42": "Brunette",
    })
    scene = txxx.parse_video(video)
    names = [tag["name"] for tag in scene["tags"]]
    assert names == ["Brunette", "Solo Female", "Slim", "Romantic"]
    assert not any("{" in name or "}" in name or "'" in name for name in names)


def test_name_list_handles_kvs_shapes():
    assert txxx._name_list({
        "1": {"title": "Slim"},
        "2": {"title": "Romantic"},
        "3": "Latina",
    }) == ["Slim", "Romantic", "Latina"]
    assert txxx._name_list([
        {"title": "Slim"},
        "Romantic",
        {"title": " Slim "},
    ]) == ["Slim", "Romantic"]
    assert txxx._name_list("Slim, Romantic, Slim") == ["Slim", "Romantic"]
    assert txxx._name_list(None) == []


def test_video_api_url():
    assert txxx._video_api_url("16574965") == (
        "https://txxx.com/api/json/video/86400/"
        "16000000/16574000/16574965.json"
    )
    assert txxx._video_api_url(
        "16574965", base="https://txxx.tube") == (
        "https://txxx.tube/api/json/video/86400/"
        "16000000/16574000/16574965.json"
    )


def test_video_id_and_base_for_embed2_mirrors():
    url = "https://txxx.me/embed2/18779549/?promo=33991"
    assert txxx.video_id_from(url) == "18779549"
    assert txxx._base_from(url) == "https://txxx.me"
    assert txxx._base_from("https://txxx.tube/embed2/18779549/") == (
        "https://txxx.tube")


def test_parse_scene_list():
    scenes = txxx.parse_scene_list(SEARCH)
    assert scenes[0]["url"] == (
        "https://txxx.com/videos/16574965/"
        "digital-desire-malena-morgan/"
    )
    assert scenes[0]["duration"] == 694
    assert scenes[1]["studio"] == {"name": "Txxx Originals"}
    assert {"name": "HD"} in scenes[1]["tags"]


def test_clean_title_strips_site_and_resolution():
    assert txxx.clean_title(
        "Digital Desire - Malena Morgan - Txxx.com - 1080p.mp4"
    ) == "Digital Desire - Malena Morgan"


MODEL = {
    "model_id": "44272",
    "title": "Malena Morgan",
    "alias": "Carly Morrison",
    "description": "A performer bio.",
    "screenshot1": "https://cdn.example/malena.jpg",
    "height": "170",
    "weight": "51",
    "measurements": "34C-60 cm-88 cm",
    "birth_date": "23 June, 1991",
    "country": "us",
    "gender": "female",
    "dir": "malena-morgan",
}


def test_model_api_url():
    assert txxx._model_api_url("malena-morgan") == (
        "https://txxx.com/api/json/model/86400/ma/malena-morgan.json")


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(txxx, "http_json", lambda url: {"model": MODEL})
    performer = txxx.fetch_performer(
        "https://txxx.com/models/malena-morgan/")
    assert performer["name"] == "Malena Morgan"
    assert performer["birthdate"] == "1991-06-23"
    assert performer["country"] == "US"
    assert performer["height"] == "170"
    assert performer["aliases"] == "Carly Morrison"
    assert performer["urls"] == ["https://txxx.com/models/malena-morgan/"]


def test_search_performers(monkeypatch):
    monkeypatch.setattr(txxx, "_search_records", lambda query, limit=8: [{
        "video_id": "16574965",
    }])
    monkeypatch.setattr(txxx, "http_json", lambda url: {
        "video": {"models": {"44272": {
            "title": "Malena Morgan",
            "dir": "malena-morgan",
            "img": "https://cdn.example/malena.jpg",
        }}}
    })
    assert txxx.search_performers("Malena Morgan") == [{
        "name": "Malena Morgan",
        "urls": ["https://txxx.com/models/malena-morgan/"],
        "image": "https://cdn.example/malena.jpg",
    }]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
