import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "darknessporn.py"
)
SPEC = importlib.util.spec_from_file_location("darknessporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://darknessporn.com/123418-step-dad-punishes-in-dungeon/"
)


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.darknessporn.com/123418-step-dad-punishes-in-dungeon/",
        "https://darknessporn.com/embed/123418",
    ):
        assert re.match(plugin.DarknessPornIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.DarknessPornIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "123418"
    assert info["title"] == "Step Dad Punishes In Dungeon"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 837
    assert info["upload_date"] == "20230826"
    assert info["thumbnail"] == (
        "https://darknessporn.com/storage/2023/08/"
        "step-dad-punishes-in-dungeon.jpg")
    assert info["cast"] == [
        "Lydia Black", "Rocco Siffredi", "Sergeant Miles"]
    assert info["tags"] == [
        "hardcore", "rough", "humiliation", "deepthroat", "tattoo"]
    assert info["description"] == (
        "Behind closed doors: Step Dad Punishes In Dungeon. "
        "Featuring CNC, Humiliation, Dungeon.")

    assert len(info["formats"]) == 1
    content = info["formats"][0]
    assert content["url"] == (
        "https://xcdn1.nosofiles.com/6/8/e/9/2/"
        "output_67c84df5-156e-4468-9569-3a2f8dd29e86_high.mp4")
    assert content["ext"] == "mp4"
    assert content["http_headers"] == {"Referer": SCENE_URL}


def test_extract_uses_browser_impersonation(monkeypatch):
    ie = plugin.DarknessPornIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_download(page_url, video_id, *args, **kwargs):
        calls.append(kwargs)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    ie._real_extract(SCENE_URL)
    assert calls and calls[0].get("impersonate") is True
