import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "analvids.py"
)
SPEC = importlib.util.spec_from_file_location("analvids_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene_analvids.html").read_text(encoding="utf-8")
BUSTY_HTML = (FIXTURES / "scene_bustyworld.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://www.analvids.com/watch/5608727/"
    "salacious_shalina_devine_initiates_an_ffm_threesome_with_her_cute_"
    "cleaner_and_handyman_gp3561"
)
BUSTY_URL = (
    "https://bustyworld.com/watch/5561008/"
    "big_boobed_bikini_babe_anissa_kate_tempts_the_pool_guy_into_steamy_"
    "anal_sex_gp3556"
)


def _extractor():
    return plugin.AnalVidsIE(YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    BUSTY_URL,
    "https://pissvids.com/watch/82360/big_gangbang_anastasia_mistress",
])
def test_valid_url(url):
    assert re.match(plugin.AnalVidsIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://www.analvids.com/model/319211/cherry_kiss_ls",
    "https://www.analvids.com/",
    "https://bustyworld.com/studios/porn-world",
])
def test_non_video_urls_do_not_match(url):
    assert re.match(plugin.AnalVidsIE._VALID_URL, url) is None


def test_title_and_formats():
    assert plugin._title(SCENE_HTML) == (
        "Salacious Shalina Devine Initiates An FFM Threesome With Her Cute "
        "Cleaner And Handyman GP3561"
    )
    formats = plugin._formats(SCENE_HTML, VIDEO_URL)
    assert {item["height"] for item in formats} == {360, 576, 720, 1080}
    assert all(item["url"].startswith("https://cdn77-video.gtflixtv.com/")
               for item in formats)


def test_extract(monkeypatch):
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "5608727"
    assert info["display_id"] == (
        "salacious_shalina_devine_initiates_an_ffm_threesome_with_her_cute_"
        "cleaner_and_handyman_gp3561"
    )
    assert info["title"] == (
        "Salacious Shalina Devine Initiates An FFM Threesome With Her Cute "
        "Cleaner And Handyman GP3561"
    )
    assert info["upload_date"] == "20261210"
    assert info["duration"] == 3625
    assert info["uploader"] == "Porn World"
    assert info["age_limit"] == 18
    assert info["thumbnail"].startswith("https://cdn77-image.gtflixtv.com/")
    assert "Sami Hayes" in info["description"]


def test_extract_bustyworld_without_studio(monkeypatch):
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: BUSTY_HTML)

    info = ie._real_extract(BUSTY_URL)

    assert info["id"] == "5561008"
    assert info["uploader"] is None
    assert info["upload_date"] == "20261201"
    assert info["formats"][0]["height"] == 360
