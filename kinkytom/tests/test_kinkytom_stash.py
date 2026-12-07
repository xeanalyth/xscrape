import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kinkytom_scraper.py"
SPEC = importlib.util.spec_from_file_location("kinkytom_scraper", SCRAPER)
kt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kt)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.kinkytom.com/20261201/"
    "early-christmas-gift-exchange-melia-avelin-dicked-down-by-enzo-east"
)
MODEL_URL = "https://www.kinkytom.com/model/mhkmlfkkxg/melia-avelin"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kt.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Early Christmas Gift Exchange - Melia Avelin Dicked Down By "
        "Enzo East")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-12-01"
    assert scene["duration"] == 115
    assert scene["image"].endswith("/0001/poster70368429.jpg")
    assert scene["details"].startswith("Enzo gets to enjoy Melia")
    assert scene["studio"] == {
        "name": "Nubiles Porn",
        "url": "https://www.kinkytom.com/channel/nubilesporn",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Enzo East", "Melia Avelin"]
    assert scene["performers"][1]["url"] == MODEL_URL
    assert [t["name"] for t in scene["tags"]] == ["XXX Hardcore"]


def test_parse_performer():
    performer = kt.parse_performer(fixture("model.html"), MODEL_URL)

    assert performer["name"] == "Melia Avelin"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/cdn-material/93009249.jpg")
    assert performer["details"].startswith(
        "Melia Avelin is an adult performer")


def test_parse_update_cards():
    scenes = kt._scene_cards(fixture("updates.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == (
        "Vaginal Is Nice, Anal Is Better - Summer Prefers It In The Ass")
    assert scenes[0]["url"].startswith("https://www.kinkytom.com/2026")
    assert scenes[0]["image"].endswith(".jpg")


def test_model_index():
    entries = kt._model_entries(fixture("models.html"))

    assert entries[0] == {
        "name": "Summer",
        "url": "https://www.kinkytom.com/model/koqsppngsz/summer",
    }


def test_scene_url_from_sitemap_style_url():
    url = SCENE_URL + "/videos/0001/auto"
    assert kt._scene_url_from(url) == SCENE_URL


def test_clean_title_removes_site_noise():
    assert kt.clean_title(
        "Some Scene - KinkyTom.com.mp4") == "Some Scene"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(kt, "_proxy_override", None)
    monkeypatch.setenv("KINKYTOM_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert kt._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("KINKYTOM_PROXY")
    assert kt._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(kt, "_proxy_override", None)
    monkeypatch.delenv("KINKYTOM_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(kt.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(kt, "_curl_text", fake_curl)
    assert kt.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"
