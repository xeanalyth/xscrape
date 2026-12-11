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


def test_title_query_variants_handle_tube_suffixes_and_long_titles():
    title = (
        "Well oiled hole, welle fucked hole | Redtube Free Anal Porn Videos, "
        "HD Movies & Gay Clips")
    variants = mv.title_query_variants(title)
    assert variants[0] == (
        "Well oiled hole welle fucked hole Redtube Free Anal Porn Videos "
        "HD Movies Gay Clips")
    assert "Well oiled hole welle fucked hole" in variants
    assert any(len(v.split()) <= 6 for v in variants)


def test_scene_for_title_falls_back_to_shorter_queries(monkeypatch):
    calls = []
    long_title = (
        "Well oiled hole, welle fucked hole | Redtube Free Anal Porn Videos, "
        "HD Movies & Gay Clips")

    def fake_search(query, limit=20):
        calls.append(query)
        if query == "Well oiled hole welle fucked hole":
            return [{"title": "Well oiled hole", "url": "https://x/video/1/"}]
        return []

    monkeypatch.setattr(mv, "search_scenes", fake_search)
    monkeypatch.setattr(
        mv, "fetch_scene",
        lambda url: {"title": "Well oiled hole", "url": url})

    scene = mv.scene_for_title(long_title)
    assert scene["title"] == "Well oiled hole"
    assert calls[0] != "Well oiled hole welle fucked hole"
    assert "Well oiled hole welle fucked hole" in calls


def test_loose_search_hits_are_rejected():
    assert not mv.title_matches(
        "Rough Love Spunk Mouth Ladyboy", "Well oiled hole")
    assert mv.title_matches(
        "Well oiled hole", "Well oiled hole, welle fucked hole")
    assert mv.title_matches(
        "MateoTomas Nude Leaks Big Orgies",
        "MateoTomas Nude Leaks Big Orgies Gangbangs")


def test_scene_by_name_returns_only_matching_hits(monkeypatch):
    monkeypatch.setattr(
        mv, "search_scenes",
        lambda query, limit=20: [
            {"title": "MateoTomas Nude Leaks", "url": "https://x/video/1/"},
            {"title": "Unrelated Rough Love", "url": "https://x/video/2/"},
        ])
    results = mv.stash_action("sceneByName", {"name": "MateoTomas"})
    assert [result["url"] for result in results] == ["https://x/video/1/"]


def test_yaml_declares_scene_by_name():
    text = (Path(__file__).parents[1] / "myvidster.yml").read_text(
        encoding="utf-8")
    assert "sceneByName:" in text
    assert "sceneByName" in text.split("sceneByName:", 1)[1]
    assert "performerByURL" not in text


def test_performer_limitation_is_documented():
    manifest = (Path(__file__).parents[1] / "manifest").read_text(
        encoding="utf-8")
    readme = (Path(__file__).parents[1] / "README.md").read_text(
        encoding="utf-8")
    assert "no performer actions" in manifest
    assert "no `performerByURL` action" in readme


def test_scene_for_title_returns_none_for_unrelated_hits(monkeypatch):
    long_title = "Well oiled hole, welle fucked hole"
    monkeypatch.setattr(
        mv, "search_scenes",
        lambda query, limit=20: [{
            "title": "Rough Love Spunk Mouth Ladyboy",
            "url": "https://www.myvidster.com/video/225465245/",
        }])
    assert mv.scene_for_title(long_title) is None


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
