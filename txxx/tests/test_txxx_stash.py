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


def test_manifest_version_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"version: {digest.hexdigest()[:8]}" in manifest
