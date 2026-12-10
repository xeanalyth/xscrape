import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "wapbold_scraper.py"
SPEC = importlib.util.spec_from_file_location("wapbold_scraper", SCRAPER)
wb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://wapbold.com/download-sex-videos/olpfcdlf9cc/60221353/0/"
    "vem-de-um-relacionamento-safado-comecou-na-suruba-teve-o-video-do-"
    "sofa-e-quer-um-gang-bang-com-dez-homens-de-pau-duro-pra-comer-ela-"
    "e-gozar-muito-elo-cardone-watch-on-sheer-red"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = wb.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"].startswith("VEM DE UM RELACIONAMENTO SAFADO")
    assert scene["date"] == "2026-12-04"
    assert scene["duration"] == 788
    assert scene["url"].startswith("https://wapbold.net/download-sex-videos/")
    assert scene["image"].endswith("/xv_15_t.jpg")
    assert [t["name"] for t in scene["tags"]][:4] == [
        "latina", "amateur", "bdsm", "brazil"]


def test_parse_scene_list():
    scenes = wb.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Delicious Latina Fucked By Her Stepbrother"
    assert scenes[0]["url"] == (
        "https://wapbold.net/download-sex-videos/olocteb8b7a/"
        "delicious-latina-fucked-by-her-stepbrother")
    assert scenes[0]["duration"] == 660
    assert scenes[1]["title"].startswith("Chica")


def test_search_uses_live_net_host(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        return fixture("search.html")

    monkeypatch.setattr(wb, "http_text", fake_http)

    wb.search_scenes("latina")

    assert seen and seen[0].startswith(
        "https://wapbold.net/free-sex-videos?q=")


def test_fetch_scene_rewrites_legacy_com_host(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        return fixture("scene.html")

    monkeypatch.setattr(wb, "http_text", fake_http)

    wb.fetch_scene(SCENE_URL)

    assert seen and seen[0].startswith("https://wapbold.net/")


def test_clean_title():
    assert wb.clean_title(
        "Delicious Latina - WapBold.net - XXX Videos [1080p].mp4"
    ) == "Delicious Latina"


def test_pick_best():
    items = [{"title": "Delicious Latina 2"},
             {"title": "Delicious Latina"}]
    assert wb.pick_best(items, "Delicious Latina") is items[1]
