import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "myvidster_scraper.py"
SPEC = importlib.util.spec_from_file_location("myvidster_scraper", SCRAPER)
mv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mv)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.myvidster.com/video/798488811/"
    "MateoTomas_Nude_Leaks_Big_Orgies_Gangbangs_And_Group_Fucks_"
    "Slutty_Insatiable_Facials_And_Dick_Sucking_Spermy_Fills_Handsome_"
    "Masculine_DILFs_Love_Fucking_19"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = mv.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "MateoTomas Nude Leaks, Big Orgies Gangbangs And Group Fucks, "
        "Slutty Insatiable Facials And Dick Sucking Spermy Fills, "
        "Handsome Masculine DILFs Love Fucking (19)")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-12-07"
    assert scene["code"] == "798488811"
    assert scene["image"].startswith(
        "https://cdn2.myvidster.com/user/thumbs/")
    assert scene["details"] == (
        "Bookmarked by VikingStudFucker. Source: giptqbn.com.")


def test_parse_search_results():
    scenes = mv.parse_scene_list(fixture("search.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"].startswith("mateotomas nude leaks")
    assert scenes[0]["url"] == (
        "https://www.myvidster.com/video/798427607/"
        "mateotomas_nude_leaks_big_orgies_gangbangs_and_group_fucks_slutty_"
        "insatiable_facials_and_dick_sucking_spermy_fills_handsome_"
        "masculine_dilfs_love_fucking_10")
    assert scenes[0]["image"].startswith(
        "https://cdn2.myvidster.com/user/thumbs/")


def test_vsearch_url_is_supported():
    url = SCENE_URL.replace("/video/", "/vsearch/", 1)
    scene = mv.parse_scene(fixture("scene.html"), url)
    assert scene["url"] == SCENE_URL


def test_clean_title_removes_site_noise():
    assert mv.clean_title(
        "Some Scene - MyVidster.com.mp4") == "Some Scene"
    assert mv.clean_title(
        "Some Scene video bookmark - MyVidster") == "Some Scene"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(mv, "_proxy_override", None)
    monkeypatch.setenv("MYVIDSTER_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert mv._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("MYVIDSTER_PROXY")
    assert mv._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(mv, "_proxy_override", None)
    monkeypatch.delenv("MYVIDSTER_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(mv.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(mv, "_curl_text", fake_curl)
    assert mv.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"
