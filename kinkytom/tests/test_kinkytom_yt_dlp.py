import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "kinkytom.py"
)
SPEC = importlib.util.spec_from_file_location("kinkytom_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.kinkytom.com/20261201/"
    "early-christmas-gift-exchange-melia-avelin-dicked-down-by-enzo-east"
)


def test_valid_urls():
    for url in (
        SCENE_URL,
        SCENE_URL + "/videos/0001/auto",
        SCENE_URL + "/",
    ):
        assert re.match(plugin.KinkyTomIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.KinkyTomIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == (
        "20261201/early-christmas-gift-exchange-melia-avelin-dicked-down-"
        "by-enzo-east")
    assert info["title"] == (
        "Early Christmas Gift Exchange - Melia Avelin Dicked Down By "
        "Enzo East")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 115
    assert info["upload_date"] == "20261201"
    assert info["uploader"] == "Nubiles Porn"
    assert info["thumbnail"].endswith("/0001/poster70368429.jpg")
    assert info["cast"] == ["Enzo East", "Melia Avelin"]
    assert info["tags"] == ["XXX Hardcore"]

    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["url"].endswith("/0001/nonmobile.mp4")
    assert fmt["ext"] == "mp4"
    assert fmt["http_headers"] == {"Referer": SCENE_URL}
