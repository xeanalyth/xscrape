import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "steproleplay_scraper.py"
SPEC = importlib.util.spec_from_file_location("steproleplay_scraper", SCRAPER)
steproleplay = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(steproleplay)

SCENE_URL = (
    "https://steproleplay.com/videos/89glwc/"
    "pornbox-greta-foss-100-hellslowed-down-by-30-but-still-rough-with-"
    "tp-fisting-pee-tp-dp-porn-video/"
)
MODEL_URL = "https://steproleplay.com/models/89glwc/greta-foss/"

SCENE_HTML = """
<html><head><title>Pornbox Greta Foss | steproleplay.com</title></head>
<body>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"VideoObject",
 "name":"Pornbox Greta Foss | steproleplay.com",
 "description":"Video Duration: 1:06:17. Porn Star: Greta Foss. Tags: anal, dap.",
 "thumbnailUrl":["https://steproleplay.com/content/cover/22410p.jpg"],
 "duration":"PT1H06M17S","uploadDate":"2026-11-15T11:11:11+00:00",
 "embedUrl":"https://cdn1.steproleplay.com/ts/hash/ts.m3u8",
 "contentURL":"https://cdn1.steproleplay.com/ts/hash/ts.m3u8"}
</script>
<a href="/models/">Tags</a>
<div class="item">Porn Star: <a href="/models/89glwc/greta-foss/">Greta Foss</a></div>
<a href="/tags/89glwc/anal/">anal</a>
<a href="/tags/89glwc/dap/">dap</a>
</body></html>
"""

MODEL_HTML = """
<html><head><title>#Greta Foss - steproleplay.com</title></head>
<body><h1>Tag: #Greta Foss</h1></body></html>
"""


def test_scene_url_matching():
    assert steproleplay._is_scene_url(SCENE_URL)
    assert steproleplay._is_scene_url(SCENE_URL + "?utm=1")
    assert not steproleplay._is_scene_url(
        "https://steproleplay.com/models/89glwc/greta-foss/")


def test_parse_scene():
    scene = steproleplay.parse_scene(SCENE_HTML, SCENE_URL)
    assert scene["title"] == "Pornbox Greta Foss"
    assert scene["duration"] == 3977
    assert scene["date"] == "2026-11-15"
    assert scene["image"].endswith("22410p.jpg")
    assert scene["performers"] == [
        {"name": "Greta Foss", "url": MODEL_URL}]
    assert [tag["name"] for tag in scene["tags"]] == ["anal", "dap"]


def test_parse_performer():
    performer = steproleplay.parse_performer(MODEL_HTML, MODEL_URL)
    assert performer == {"name": "Greta Foss", "url": MODEL_URL}


def test_performer_url():
    assert steproleplay.performer_url("Greta Foss") == MODEL_URL


def test_stash_scene_by_url(monkeypatch, capsys):
    monkeypatch.setattr(steproleplay, "http_text", lambda url: SCENE_HTML)
    import io
    import json
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    steproleplay.stash_scene_by_url({"url": SCENE_URL})
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "Pornbox Greta Foss"


yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "steproleplay.py"
PLUGIN_SPEC = importlib.util.spec_from_file_location("steproleplay_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(PLUGIN_SPEC)
PLUGIN_SPEC.loader.exec_module(plugin)


def test_ytdlp_suitable():
    assert plugin.StepRoleplayIE.suitable(SCENE_URL)


def test_ytdlp_extract_with_direct_source(monkeypatch):
    page = SCENE_HTML.replace(
        '"embedUrl":"https://cdn1.steproleplay.com/ts/hash/ts.m3u8",\n'
        ' "contentURL":"https://cdn1.steproleplay.com/ts/hash/ts.m3u8"',
        '"contentURL":"https://cdn1.steproleplay.com/video/22410.mp4"',
    )
    ie = plugin.StepRoleplayIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: page)
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "89glwc"
    assert info["title"] == "Pornbox Greta Foss"
    assert info["duration"] == 3977
    assert info["formats"][0]["url"].endswith("22410.mp4")
