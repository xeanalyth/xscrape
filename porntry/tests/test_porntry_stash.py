import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "porntry_scraper.py"
SPEC = importlib.util.spec_from_file_location("porntry_scraper", SCRAPER)
porntry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(porntry)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
VIDEO_URL = (
    "https://www.porntry.com/videos/22561128/"
    "c39d75043ea15f3083897cb06bcc474f/")


def test_parse_video():
    scene = porntry.parse_video(VIDEO_HTML, VIDEO_URL)
    assert scene["title"] == "Lucianna & Tahnee - Rebel Girls pt1"
    assert scene["code"] == "22561128"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["image"] == (
        "https://img.porntry.com/22561000/22561128/medium@2x/1.jpg")
    assert scene["performers"] == [
        {"name": "Lucianna",
         "url": "https://www.porntry.com/models/lucianna/"},
        {"name": "Tahnee",
         "url": "https://www.porntry.com/models/tahnee/"},
    ]
    assert scene["tags"] == [{"name": "Girls Out West"}]
    assert "duration" not in scene


def test_parse_search():
    scenes = porntry.parse_scene_list(SEARCH_HTML)
    assert len(scenes) == 2
    first = scenes[0]
    assert first["code"] == "22528941"
    assert first["title"] == "Lucianna & Tahnee - Rebel Girls pt3"
    assert first["duration"] == 793
    assert [p["name"] for p in first["performers"]] == ["Lucianna", "Tahnee"]


def test_scene_by_fragment_uses_search(monkeypatch):
    monkeypatch.setattr(porntry, "http_text", lambda url, proxy=None: SEARCH_HTML)
    scene = porntry.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Lucianna & Tahnee - Rebel Girls pt3.mp4"}],
    })
    assert scene["code"] == "22528941"


MODEL_HTML = """
<html><head><link rel="canonical" href="/models/lucianna/"></head>
<body>
<h1 class="model-profile__title">Lucianna</h1>
<div class="model-profile__photo"><img src="/img/avatar.jpg"></div>
</body></html>
"""


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(porntry, "http_text",
                        lambda url, proxy=None: MODEL_HTML)
    performer = porntry.fetch_performer(
        "https://www.porntry.com/models/lucianna/")
    assert performer == {
        "name": "Lucianna",
        "urls": ["https://www.porntry.com/models/lucianna/"],
        "image": "https://www.porntry.com/img/avatar.jpg",
    }


def test_search_performers(monkeypatch):
    monkeypatch.setattr(porntry, "search_scenes", lambda name, limit=20: [{
        "performers": [
            {"name": "Lucianna",
             "url": "https://www.porntry.com/models/lucianna/"},
            {"name": "Tahnee",
             "url": "https://www.porntry.com/models/tahnee/"},
        ],
    }])
    assert porntry.search_performers("Lucianna") == [
        {"name": "Lucianna",
         "url": "https://www.porntry.com/models/lucianna/"},
        {"name": "Tahnee",
         "url": "https://www.porntry.com/models/tahnee/"}]
