import importlib.util
from pathlib import Path

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "rule34video.py"
)
SPEC = importlib.util.spec_from_file_location(
    "rule34video_ytdlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
FLASHVARS_HTML = (FIXTURES / "scene_flashvars.html").read_text(
    encoding="utf-8")


def test_plugin_matches_scene_urls():
    assert plugin.Rule34VideoIE.suitable(
        "https://rule34video.com/video/3065157/shot-it-mmd-hmv/")
    assert plugin.Rule34VideoIE.suitable(
        "https://rule34video.com/videos/3065296/lara-in-trouble/")


def test_reads_flashvars():
    values = plugin._flashvars(FLASHVARS_HTML)

    assert values["video_title"] == "Redesigned Scene"
    assert values["video_categories"] == "3D,MMD"
    assert values["video_tags"] == "blender,animation"


def test_collects_flashvars_formats():
    html = FLASHVARS_HTML.replace(
        "video_url: 'https://cdn.example.test/video.mp4'",
        "video_url: 'https://cdn.example.test/video_360.mp4',\n"
        "      video_url_text: '360p',\n"
        "      video_alt_url: 'https://cdn.example.test/video_720.mp4',\n"
        "      video_alt_url_text: '720p'",
    )
    flash = plugin._flashvars(html)
    formats = plugin._collect_formats(
        html, flash, "https://rule34video.com/video/123/scene/")

    assert [item["height"] for item in formats] == [360, 720]
    assert formats[1]["url"] == "https://cdn.example.test/video_720.mp4"
    assert formats[1]["http_headers"]["Referer"] == (
        "https://rule34video.com/video/123/scene/")
