import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "roccosiffredifilms.py"
)
SPEC = importlib.util.spec_from_file_location(
    "roccosiffredifilms_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.roccosiffredifilms.com/watch/292641"


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://www.roccosiffredifilms.com/it/watch/292641",
        "https://roccosiffredi.fr/watch/292641",
    ):
        assert re.match(plugin.RoccoSiffrediFilmsIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.RoccoSiffrediFilmsIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "292641"
    assert info["title"] == "Rocco and Kelly's Budapest Adventure"
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 2616
    assert info["upload_date"] == "20261111"
    assert info["thumbnail"].endswith("165741_01/previews/2/123/top_1_1920x1080/165741_01_01.jpg")
    assert info["cast"] == [
        "Rocco Siffredi", "Kelly Stafford", "Victoria Nova", "Alleggra"]
    assert "Anal" in info["tags"]

    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "trailer"
    assert fmt["ext"] == "mp4"
    assert fmt["url"].startswith(
        "https://trailers-fame.gammacdn.com/1/4/7/5/6/c165741/trailers/"
        "165741_01/tr_165741_01_4k.mp4")
    assert fmt["http_headers"] == {"Referer": SCENE_URL}
