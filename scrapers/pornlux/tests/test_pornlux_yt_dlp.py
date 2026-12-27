import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "pornlux.py")
SPEC = importlib.util.spec_from_file_location("pornlux_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornlux.com/video/phph5eb399e1e6b91"
XH_SCENE_URL = "https://pornlux.com/video/xhxhg6I61"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return plugin.PornLuxIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_urls():
    cases = [
        (SCENE_URL, {"id": "phph5eb399e1e6b91"}),
        ("https://www.pornlux.com/video/xhxhg6I61/", {"id": "xhxhg6I61"}),
        ("https://pornlux.com/video/ph63d913caa1bf3?utm_source=x",
         {"id": "ph63d913caa1bf3"}),
    ]
    for url, expected in cases:
        match = re.match(plugin.PornLuxIE._VALID_URL, url)
        assert match, url
        for key, value in expected.items():
            assert match.group(key) == value


def test_invalid_urls():
    for url in (
        "https://pornlux.com/",
        "https://pornlux.com/videos/hd-porn",
        "https://pornlux.com/pornstar/riley-reid",
        "https://example.com/video/phph5eb399e1e6b91",
    ):
        assert not re.match(plugin.PornLuxIE._VALID_URL, url), url


def test_pornhub_iframe_delegates_to_pornhub(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene_ph.html"))

    info = ie._real_extract(SCENE_URL)

    assert info["_type"] == "url_transparent"
    assert info["url"] == "https://www.pornhub.com/embed/ph5eb399e1e6b91"
    assert info["title"] == (
        "He Takes it up the Ass because thats what she wants")
    assert info["thumbnail"] == (
        "https://t.porniux.com/videos/phph5eb399e1e6b91.webp")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18


def test_xh_iframe_delegates_to_xhamster(monkeypatch):
    ie = make_extractor()
    markup = (
        '<title>Example - PornLUX.com</title>'
        '<div id="if_cont"><iframe src="https://xh.video/embed/xhfN6db">'
        '</iframe></div>')
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: markup)

    info = ie._real_extract("https://pornlux.com/video/xhxhfN6db")

    assert info["url"] == "https://xhamster.com/videos/xhfN6db"
    assert info["title"] == "Example"


def test_playerjs_videofile_delegates_to_xhamster(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture(
            "scene_xh_playerjs.html"))

    info = ie._real_extract(XH_SCENE_URL)

    assert info["url"] == "https://xhamster.com/videos/xhg6I61"
    assert info["title"] == (
        "Stepsister got seduced and started masturbating after seeing her "
        "step brother")
    assert info["thumbnail"] == (
        "https://t.porniux.com/videos/xhxhg6I61.webp")


def test_missing_source_raises(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: (
            "<title>Example - PornLUX.com</title><div>no player</div>"))

    with pytest.raises(ExtractorError, match="supported PornLUX source"):
        ie._real_extract(SCENE_URL)


def test_scene_only_classes():
    assert plugin.__all__ == ["PornLuxIE"]
