import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "vip4k.py"
)
SPEC = importlib.util.spec_from_file_location("vip4k_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"

VIP_URL = "https://vip4k.com/en/videos/1469"
FULL_URL = "https://bride4k.com/en/videos/1161"
PLAYER_ITEM_URL = "https://fist4k.com/en/videos/516"
DENIED_URL = "https://black4k.com/en/videos/10"


def make_ie(monkeypatch, fixture):
    ie = plugin.Vip4kIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / fixture).read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: page)
    return ie


@pytest.mark.parametrize("domain", sorted(plugin.SITE_NAMES))
def test_valid_url_for_every_network_domain(domain):
    assert re.match(plugin.Vip4kIE._VALID_URL, f"https://{domain}/en/videos/123")


@pytest.mark.parametrize("url", [
    VIP_URL,
    "https://vip4k.com/videos/1469",
    "https://www.vip4k.com/fr/videos/1469",
    "https://bufu.xxx/en/videos/1212",
    "https://sis.porn/en/videos/582",
])
def test_valid_url(url):
    assert re.match(plugin.Vip4kIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://vip4k.com/en/search/dreams",
    "https://vip4k.com/en/videos/",
    "https://vip4k.com/en/channels",
    "https://example.com/en/videos/1",
])
def test_invalid_url(url):
    assert not re.match(plugin.Vip4kIE._VALID_URL, url)


def test_helpers():
    assert plugin._parse_duration("46:22") == 2782
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2026-11-19") == "20261119"
    assert plugin._upload_date("nonsense") is None
    assert plugin._clean_text("<b>Dreams</b>  cum true") == "Dreams cum true"


def test_extract_vip_scene(monkeypatch):
    ie = make_ie(monkeypatch, "scene.html")

    info = ie._real_extract(VIP_URL)

    assert info["id"] == "1469"
    assert info["title"] == "Dreams cum true"
    assert info["webpage_url"] == VIP_URL
    assert info["age_limit"] == 18
    assert info["upload_date"] == "20261119"
    assert info["uploader"] == "Pie4K"
    assert info["cast"] == ["Kitty Wild", "Karman"]
    assert "Blowjob" in info["tags"]
    assert info["thumbnail"].endswith("vip4k_thumb_player.webp")
    assert info["description"].startswith("A quiet evening")

    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "4k", "1080p", "720p", "540p", "360p"]
    assert [fmt["height"] for fmt in info["formats"]] == [
        2160, 1080, 720, 540, 360]
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": VIP_URL}
        assert "/trailers/" in fmt["url"]


def test_extract_full_template(monkeypatch):
    ie = make_ie(monkeypatch, "scene_full.html")

    info = ie._real_extract(FULL_URL)

    assert info["id"] == "1161"
    assert info["title"] == "Intolerable Purity"
    assert info["duration"] == 1440
    assert info["uploader"] == "Bride4K"
    assert info["cast"] == ["Vixi Rafi", "Neeo"]
    assert info["description"].endswith("refuse.")
    assert [fmt["height"] for fmt in info["formats"]] == [
        2160, 1080, 720, 540, 360]


def test_extract_player_item_preview(monkeypatch):
    ie = make_ie(monkeypatch, "scene_player_item.html")

    info = ie._real_extract(PLAYER_ITEM_URL)

    assert info["title"] == "My secret wish \u2013 fisting!"
    assert info["duration"] == 1682
    assert info["cast"] == ["Rayana Bang", "Tommy Gold"]
    assert len(info["formats"]) == 1
    assert info["formats"][0]["format_id"] == "preview"
    assert info["formats"][0]["format_note"] == "preview"
    assert "/preview.mp4" in info["formats"][0]["url"]


def test_denied_template_has_no_free_formats(monkeypatch):
    ie = make_ie(monkeypatch, "scene_denied.html")

    with pytest.raises(yt_dlp.utils.ExtractorError):
        ie._real_extract(DENIED_URL)


def test_duration_from_search(monkeypatch):
    scene_html = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    search_html = (FIXTURES / "search.html").read_text(encoding="utf-8")
    ie = plugin.Vip4kIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download(url, *args, **kwargs):
        return search_html if "/search/" in url else scene_html

    monkeypatch.setattr(ie, "_download_webpage", fake_download)

    info = ie._real_extract(VIP_URL)

    assert info["duration"] == 2782
    assert info["upload_date"] == "20261119"
