import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_trahkino", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://trahkino.cc/video/469406/"
MODEL_URL = "https://trahkino.cc/models/vanessa-teen/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("trahkino_scene.html"), SCENE_URL)
    assert scene["title"] == (
        "The table held up, but she didn't—she came a minute later")
    assert scene["date"] == "2026-07-02"
    assert scene["duration"] == 2159
    assert scene["image"].endswith("/469406/preview.jpg")
    assert scene["performers"] == [{"name": "Vanessa Teen"}]
    assert [t["name"] for t in scene["tags"]] == ["Brunettes", "2026"]


def test_parse_scene_list():
    scenes = kvs.parse_scene_list(fixture("trahkino_search.html"), "trahkino")
    assert scenes[0]["title"] == (
        "Latina Step Moms get Naughty in Nylon Pantyhose")
    assert scenes[0]["duration"] == 1117


def test_tokenized_scene_url_and_search_cards():
    tokenized = "https://trahkino.cc/video/TF3tApeZ/128316/"
    assert kvs.is_scene_url("trahkino", tokenized)
    markup = """
    <div class="item ">
      <a href="https://trahkino.cc/video/TF3tApeZ/128316/"
         title="Tokenized Example">
        <div class="img"><img data-original="https://cdn.example/1.jpg"></div>
        <strong class="title">Tokenized Example</strong>
        <div class="duration">12:34</div>
      </a>
    </div>
    """
    scenes = kvs.parse_scene_list(markup, "trahkino")
    assert scenes == [{
        "title": "Tokenized Example",
        "url": tokenized,
        "image": "https://cdn.example/1.jpg",
        "duration": 754,
    }]


def test_parse_performer():
    performer = kvs.parse_performer(fixture("trahkino_model.html"), MODEL_URL)
    assert performer["name"] == "Vanessa Teen"
    assert performer["url"] in {
        "https://trahkino.cc/models/vanessa-teen/",
        "https://trahkino.net/models/vanessa-teen/",
    }


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_trahkino_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    assert plugin.TrahKinoIE.suitable(
        "https://trahkino.cc/video/TF3tApeZ/128316/")
    assert plugin.TrahKinoIE.suitable(
        "https://trahkino.cc/video/469406/")

    ie = plugin.TrahKinoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture(
        "trahkino_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "469406"
    assert info["duration"] == 2159
    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "240", "480", "720"]
