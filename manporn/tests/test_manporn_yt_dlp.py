import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "manporn.py"
)
SPEC = importlib.util.spec_from_file_location("manporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://manporn.xxx/videos/3414133/"
    "a-personal-trainer-helps-his-client-get-in-shape-with-some-intense-action/"
)


def test_valid_url():
    assert re.match(plugin.ManPornIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.ManPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "3414133"
    assert info["title"] == (
        "A personal trainer helps his client get in shape with some intense action")
    assert info["duration"] == 415
    assert info["upload_date"] == "20261028"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith("/3414133/preview.mp4.jpg")
    assert info["tags"] == ["Twink", "Muscle", "Young (18-25)"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "1080p"]
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": SCENE_URL}
