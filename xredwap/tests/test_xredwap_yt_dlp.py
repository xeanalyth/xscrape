import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xredwap.py"
)
SPEC = importlib.util.spec_from_file_location("xredwap_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xredwap.com/xvid/video/.akedvm702f/lesbian_2"


def test_valid_url():
    assert re.match(plugin.XRedWapIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.XRedWapIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == ".akedvm702f"
    assert info["title"] == "Lesbian 2"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(".30.jpg")
    assert len(info["formats"]) == 2
    assert [fmt["format_id"] for fmt in info["formats"]] == ["3gp", "mp4"]
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": SCENE_URL}
