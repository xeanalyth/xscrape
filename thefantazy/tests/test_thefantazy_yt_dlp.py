import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "thefantazy.py"
)
SPEC = importlib.util.spec_from_file_location("thefantazy_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://thefantazy.com/video/5e836692fb59747046875e53")


def test_valid_url():
    assert re.match(plugin.TheFantazyIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.TheFantazyIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)

    calls = []

    def fake_json(url, video_id, *args, **kwargs):
        calls.append(url)
        if url.endswith("/pub/client-token"):
            return {"success": True}
        return {
            "error": None,
            "category": "free",
            "sources": [
                {
                    "type": "video/mp4",
                    "label": "360p",
                    "src": "https://cdn.example.test/video_360p.mp4?token=1",
                },
                {
                    "type": "video/mp4",
                    "label": "original",
                    "src": "blocked",
                    "blocked": True,
                },
            ],
        }

    monkeypatch.setattr(ie, "_download_json", fake_json)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "5e836692fb59747046875e53"
    assert info["title"] == (
        "Zefirka white - Unplanned Jerk off - Helping my Friend get Cum")
    assert info["duration"] == 112
    assert info["upload_date"] == "20200331"
    assert info["age_limit"] == 18
    assert [fmt["format_id"] for fmt in info["formats"]] == ["360p"]
    assert info["formats"][0]["url"].startswith(
        "https://cdn.example.test/video_360p.mp4")
    assert calls == [
        "https://api.thefantazy.com/pub/client-token",
        "https://api.thefantazy.com/pub/video-sources/"
        "5e836692fb59747046875e53",
    ]
