import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PACKAGE = Path(__file__).resolve().parents[1]
PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "bigfuck.py"
SPEC = importlib.util.spec_from_file_location("bigfuck_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
SCENE_URL = (
    "https://bigfuck.tv/video/352600/"
    "punishgals-fetish-hard-ramming-in-company-with-sydney-cole/"
)
EMBED_URL = (
    "https://bigfuck.tv/embed/352600/"
    "punishgals-fetish-hard-ramming-in-company-with-sydney-cole"
)


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://www.bigfuck.tv/video/352600/x",
    EMBED_URL,
    "https://bigfuck.tv/embed/352600",
])
def test_valid_url(url):
    assert re.match(plugin.BigFuckIE._VALID_URL, url)


def test_extract_scene(monkeypatch):
    ie = plugin.BigFuckIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: SCENE_HTML)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "352600"
    assert info["title"] == (
        "PunishGals - Fetish hard ramming in company with Sydney Cole")
    assert info["duration"] == 480
    assert info["upload_date"] == "20180706"
    assert info["cast"] == ["Sydney Cole"]
    assert info["categories"] == ["Hardcore", "Threesome", "HD Porn"]
    assert info["tags"] == ["fucking", "girl", "porn", "destroyed", "18", "sex"]
    assert info["channel"] == "TeamSkeet"
    assert info["webpage_url"] == SCENE_URL
    assert [fmt["format_id"] for fmt in info["formats"]] == ["mp4", "hls"]
    assert info["formats"][0]["url"].startswith("https://vcdn02.bigfuck.tv/")
    assert info["formats"][1]["protocol"] == "m3u8_native"
    assert "description" not in info


def test_extract_embed(monkeypatch):
    ie = plugin.BigFuckIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: EMBED_HTML)
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "352600"
    assert info["title"].startswith("PunishGals - Fetish")
    assert info["duration"] == 480
    assert info["webpage_url"] == SCENE_URL
    assert len(info["formats"]) == 2
