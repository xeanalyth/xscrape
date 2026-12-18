import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PACKAGE = Path(__file__).resolve().parents[1]
PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "twobeeg.py"
SPEC = importlib.util.spec_from_file_location("twobeeg_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_URL = (
    "https://2beeg.me/video/260864/"
    "my-dirty-hobby-dirtytina-extremste-schwanzsucht.html"
)


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://2beeg.mobi/video/260864/my-dirty-hobby-dirtytina-extremste-"
    "schwanzsucht.html",
])
def test_valid_url(url):
    assert re.match(plugin.TwoBeegIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.TwoBeegIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: SCENE_HTML)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "260864"
    assert info["title"] == (
        "My Dirty Hobby DirtyTina Extremste Schwanzsucht")
    assert info["duration"] == 367
    assert info["tags"] == ["tattoo", "threesome", "group sex"]
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(
        "/pcz/7c/8a/ce/7c8acecb8abdde49f9307d2ce0b44f96.jpg")
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["ext"] == "mp4"
    assert fmt["url"].endswith("/260864_video.mp4")
    assert fmt["http_headers"]["Referer"] == SCENE_URL
    assert "description" not in info
