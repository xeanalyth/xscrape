import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "wapbold.py"
)
SPEC = importlib.util.spec_from_file_location("wapbold_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://wapbold.com/download-sex-videos/olpfcdlf9cc/60221353/0/"
    "vem-de-um-relacionamento-safado-comecou-na-suruba-teve-o-video-do-"
    "sofa-e-quer-um-gang-bang-com-dez-homens-de-pau-duro-pra-comer-ela-"
    "e-gozar-muito-elo-cardone-watch-on-sheer-red"
)


def test_valid_url():
    assert re.match(plugin.WapBoldIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.WapBoldIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    seen = []

    def fake_download(page_url, video_id, *args, **kwargs):
        seen.append(page_url)
        return page

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    info = ie._real_extract(SCENE_URL)

    assert seen == [SCENE_URL.replace("wapbold.com", "wapbold.net")]

    assert info["id"] == "olpfcdlf9cc"
    assert info["title"].startswith("VEM DE UM RELACIONAMENTO SAFADO")
    assert info["duration"] == 788
    assert info["upload_date"] == "20261204"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith("/xv_15_t.jpg")
    assert [t for t in info["tags"]][:4] == [
        "latina", "amateur", "bdsm", "brazil"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert formats["mp4"]["url"].startswith(
        "https://mp4-cdn77.xvideos-cdn.com/")
    assert formats["hls"]["ext"] == "m3u8"
    for fmt in info["formats"]:
        assert fmt["http_headers"] == {"Referer": info["webpage_url"]}
