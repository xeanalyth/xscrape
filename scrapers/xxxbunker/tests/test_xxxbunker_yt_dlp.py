import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "xxxbunker.py"
)
SPEC = importlib.util.spec_from_file_location("xxxbunker_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xxxbunker.com/10612459"


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.xxxbunker.com/10612459",
        "https://xxxbunker.com/player/10612459",
        "https://xxxbunker.com/lovely_latina_fingers_her_sweet_pussy",
    ):
        assert re.match(plugin.XXXBunkerIE._VALID_URL, url)
    assert not re.match(
        plugin.XXXBunkerIE._VALID_URL, "https://xxxbunker.com/categories")


def test_extract(monkeypatch):
    ie = plugin.XXXBunkerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    scene = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    player = (FIXTURES / "player.html").read_text(encoding="utf-8")

    def fake_download(page_url, video_id, *args, **kwargs):
        return player if "/player/" in page_url else scene

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "10612459"
    assert info["title"] == (
        "Pregnant Latina MILF Wants Another Baby - "
        "Homemade Hotel Sex With Moodbo")
    assert info["duration"] == 639
    assert info["age_limit"] == 18
    assert info["thumbnail"] == "https://xxxbunker.com/10612459.jpg"
    assert info["tags"][:3] == ["Baby", "Homemade", "Hotel"]

    assert len(info["formats"]) == 2
    assert all(fmt["ext"] == "mp4" for fmt in info["formats"])
    assert info["formats"][0]["url"].startswith(
        "https://relay1.xxxbunker.com/videos/internal/")
    assert info["formats"][0]["http_headers"] == {
        "Referer": "https://xxxbunker.com/player/10612459",
        "Origin": "https://xxxbunker.com",
    }
