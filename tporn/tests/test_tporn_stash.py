import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "tporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("tporn_scraper", SCRAPER)
tporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tporn)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://tporn.xxx/en/video/49291410/"
    "deliverance-hot-wife-interrogation-episode-872/"
)
MODEL_URL = (
    "https://tporn.xxx/en/pornstars/rocco-siffredi/popular-now/1/")


def test_parse_video():
    scene = tporn.parse_video(VIDEO_HTML, VIDEO_URL)
    assert scene["title"] == "Deliverance Hot Wife Interrogation Episode 87"
    assert scene["code"] == "49291410"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["date"] == "2026-12-07"
    assert scene["duration"] == 360
    assert scene["studio"] == {"name": "Dirty Games"}
    assert scene["tags"] == [{"name": "Cartoon"}]
    assert scene["image"].endswith("49291410_3.webp")


def test_parse_scene_list():
    scenes = tporn.parse_scene_list(SEARCH_HTML)
    assert len(scenes) == 2
    assert scenes[0]["code"] == "49291410"
    assert scenes[0]["title"] == "Deliverance Hot Wife Interrogation Episode 87"
    assert scenes[0]["duration"] == 360
    assert scenes[1]["code"] == "39256615"


def test_parse_performer():
    performer = tporn.parse_performer(MODEL_HTML, MODEL_URL)
    assert performer["name"] == "Rocco Siffredi"
    assert performer["url"] == MODEL_URL
    assert "4823" in performer["details"]


def test_scene_from_filename_uses_search(monkeypatch):
    monkeypatch.setattr(tporn, "http_text", lambda url, proxy=None: SEARCH_HTML)
    scene = tporn.stash_action("sceneByFragment", {
        "files": [{"path":
                   "/media/Deliverance Hot Wife Interrogation Episode 87.mp4"}],
    })
    assert scene["code"] == "49291410"
