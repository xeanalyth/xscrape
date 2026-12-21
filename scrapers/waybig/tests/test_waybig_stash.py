import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "waybig_scraper.py"
SPEC = importlib.util.spec_from_file_location("waybig_scraper", SCRAPER)
wb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wb)

FIXTURES = Path(__file__).parent / "fixtures"
BLOG_URL = (
    "https://www.waybig.com/blog/2017/09/19/"
    "american-college-sex-galen-rockys-bi-three-way-bareback/"
)
VIDEO_URL = (
    "https://www.waybig.com/video/"
    "ander-gets-showered-rocky-tate-tops-noah-knox-corbin-fisher-496183.html"
)
PERFORMER_URL = "https://www.waybig.com/pornstars/rocky-tate-4826.html"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_blog_scene():
    scene = wb.parse_blog_page(fixture("scene_blog.html"), BLOG_URL)

    assert scene["title"] == (
        "American College Sex: Galen & Rocky’s Bi Three Way (Bareback)")
    assert scene["code"] == "108361"
    assert scene["url"] == BLOG_URL
    assert scene["date"] == "2017-09-19"
    assert scene["image"] == (
        "https://www.waybig.com/blog/wp-content/uploads/2017/09/"
        "galen-rocky-bi-threeway-ACS-gtmb.jpg")
    assert scene["details"].startswith(
        "Galen and Rocky were eager to put on a show")
    assert [p["name"] for p in scene["performers"]] == [
        "Galen (Corbin Fisher)",
        "Rocky (Corbin Fisher)",
        "Rocky Tate",
    ]
    assert [t["name"] for t in scene["tags"]] == [
        "Bareback Zone", "Bisexual Porn Report"]
    assert "studio" not in scene


def test_parse_blog_performer_links():
    scene = wb.parse_blog_page(fixture("scene_blog_new.html"), (
        "https://www.waybig.com/blog/2026/12/21/"
        "jockpacks-hung-fuckers-alex-kof-tops-oliver-lamb-"
        "rub-down-chapter-1/"))
    names = [p["name"] for p in scene["performers"]]
    assert "Oliver Lamb" in names
    assert "Alex Kof" in names
    alex = next(p for p in scene["performers"] if p["name"] == "Alex Kof")
    assert alex["url"] == (
        "https://www.waybig.com/pornstars/alex-kof-4627.html")
    tags = [t["name"] for t in scene["tags"]]
    assert "Bareback Zone" in tags
    assert "JockPack" in tags


def test_parse_video_scene():
    scene = wb.parse_video_page(fixture("scene_video.html"), VIDEO_URL)

    assert scene["title"] == (
        "Ander Gets Showered: Rocky Tate Tops Noah Knox")
    assert scene["code"] == "496183"
    assert scene["url"] == VIDEO_URL
    assert scene["date"] == "2026-09-08"
    assert scene["duration"] == 120
    assert scene["image"].endswith(
        "ander-gets-showered-hd-2min-teaser.mp4-1.jpg")
    assert scene["details"].startswith("Corbin Fisher studs Ander")
    assert scene["studio"] == {
        "name": "Corbin Fisher",
        "url": "https://www.waybig.com/studios/3/corbin-fisher/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Rocky Tate", "Noah Knoxx"]
    tags = [t["name"] for t in scene["tags"]]
    assert "Ass Rimming" in tags
    assert "Anal" in tags
    assert "Rimming" in tags


def test_parse_video_performer_and_search():
    performer = wb.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer["name"] == "Rocky Tate"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == "https://www.waybig.com/media/misc/model4826.jpg"
    assert performer["details"].startswith("Porn star Rocky Tate")
    assert performer["aliases"] == "Rocky (CF), Rocky (CorbinFisher)"
    assert performer["height"] == "183"
    assert performer["hair_color"] == "Brown"
    assert performer["eye_color"] == "Brown"
    assert performer["ethnicity"] == "White"

    from lxml import html
    videos = wb._video_cards(html.fromstring(fixture("search_videos.html")))
    assert len(videos) == 3
    assert videos[0]["title"] == "Rocky Tate Fucks Wyatt"
    assert videos[0]["url"].endswith("-481161.html")
    assert videos[0]["studio"] == {"name": "Corbin Fisher"}
    assert [p["name"] for p in videos[0]["performers"]] == [
        "Rocky Tate", "Kane Hardy"]

    blogs = wb._blog_cards(html.fromstring(fixture("search_blog.html")))
    assert len(blogs) == 1
    assert blogs[0]["title"].startswith("American College Sex: Galen")
    assert "/blog/2017/09/19/" in blogs[0]["url"]
    assert [p["name"] for p in blogs[0]["performers"]] == [
        "Galen (Corbin Fisher)", "Rocky (Corbin Fisher)", "Rocky Tate"]
    assert blogs[0]["tags"] == [
        {"name": "Bareback Zone"},
        {"name": "Bisexual Porn Report"},
    ]


def test_search_scenes_merges_video_and_blog(monkeypatch):
    def fake_http(url, proxy=None):
        if "/search/videos/" in url:
            return fixture("search_videos.html")
        if "/blog/" in url:
            return fixture("search_blog.html")
        raise AssertionError(url)

    monkeypatch.setattr(wb, "http_text", fake_http)
    results = wb.search_scenes("Rocky Tate", limit=4)
    assert len(results) == 4
    assert any("/video/" in item["url"] for item in results)
    assert any("/blog/" in item["url"] for item in results)


def test_search_performers(monkeypatch):
    monkeypatch.setattr(
        wb, "http_text", lambda url, proxy=None: fixture("search_models.html"))
    results = wb.search_performers("Rocky Tate", limit=3)
    assert len(results) == 1
    assert results[0]["name"] == "Rocky Tate"
    assert results[0]["url"] == PERFORMER_URL


def test_performer_for_name_fetches_profile(monkeypatch):
    def fake_http(url, proxy=None):
        if "/pornstars/" in url and url.endswith("/"):
            return fixture("search_models.html")
        return fixture("performer.html")

    monkeypatch.setattr(wb, "http_text", fake_http)
    performer = wb.performer_for_name("Rocky Tate")
    assert performer["name"] == "Rocky Tate"
    assert performer["height"] == "183"


def test_scene_for_title_fetches_blog(monkeypatch):
    def fake_http(url, proxy=None):
        if "/search/videos/" in url:
            return fixture("search_videos.html")
        if "/blog/?" in url:
            return fixture("search_blog.html")
        return fixture("scene_blog.html")

    monkeypatch.setattr(wb, "http_text", fake_http)
    scene = wb.scene_for_title("American College Sex Galen Rocky")
    assert scene["code"] == "108361"
    assert scene["performers"][0]["name"] == "Galen (Corbin Fisher)"


def test_url_helpers():
    for url in (
        BLOG_URL,
        VIDEO_URL,
        "https://www.waybig.com/embed/496183",
        "https://waybig.com/video/foo-123.html",
        "https://www.waybig.com/blog/2026/12/21/slug/",
    ):
        assert wb.is_scene_url(url)
    assert not wb.is_scene_url("https://www.waybig.com/blog/category/corbinfisher/")
    assert not wb.is_scene_url("https://www.waybig.com/pornstars/rocky-tate-4826.html")
    assert wb.is_performer_url(PERFORMER_URL)
    assert not wb.is_performer_url(VIDEO_URL)
    assert wb.scene_url_from(
        BLOG_URL + "?utm_medium=organic&utm_source=yasmartcamera") == BLOG_URL
    assert wb.scene_url_from("www.waybig.com/embed/496183") == (
        "https://www.waybig.com/embed/496183")
    assert wb.performer_url_from(PERFORMER_URL + "?x=1") == PERFORMER_URL


def test_parse_embed_page():
    markup = """
    <html><head><title>Embed Video</title></head><body>
    <video poster="https://cdn.example/poster.jpg">
      <source src="https://cdn.example/v.mp4" type="video/mp4">
    </video></body></html>
    """
    scene = wb.parse_embed_page(markup, "https://www.waybig.com/embed/496183")
    assert scene == {
        "title": "WAYBIG video 496183",
        "code": "496183",
        "url": "https://www.waybig.com/embed/496183",
        "image": "https://cdn.example/poster.jpg",
    }


def test_duration_date_and_title_helpers():
    assert wb._parse_duration("PT120S") == 120
    assert wb._parse_duration("02:00") == 120
    assert wb._parse_duration("1 h 2 min") == 3720
    assert wb._parse_date("Sep 8, 2026") == "2026-09-08"
    assert wb._parse_date("2026-09-08T04:51:43-04:00") == "2026-09-08"
    assert wb.clean_title(
        "American College Sex - WAYBIG - 1080p.mp4") == "American College Sex"
    assert wb._height_to_cm("6.0") == "183"
    assert wb._height_to_cm("6'0") == "183"
    assert wb._height_to_cm("175") == "175"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(wb, "_proxy_override", None)
    monkeypatch.setenv("WAYBIG_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert wb._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("WAYBIG_PROXY")
    assert wb._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(wb, "_proxy_override", None)
    monkeypatch.delenv("WAYBIG_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(wb.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(wb, "_curl_text", fake_curl)
    assert wb.http_text(VIDEO_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


def test_stash_actions_and_result_shapes(monkeypatch):
    def fake_http(url, proxy=None):
        if "waybig.com/blog/2017/" in url:
            return fixture("scene_blog.html")
        if "waybig.com/pornstars/rocky-tate" in url:
            return fixture("performer.html")
        if "waybig.com/pornstars/" in url:
            return fixture("search_models.html")
        if "/search/videos/" in url:
            return fixture("search_videos.html")
        if "/blog/?" in url:
            return fixture("search_blog.html")
        raise AssertionError(url)

    monkeypatch.setattr(wb, "http_text", fake_http)

    scene = wb.stash_action("sceneByURL", {"url": BLOG_URL + "?utm_source=x"})
    wrapped = wb._stash_result(scene)
    assert wrapped["urls"] == [BLOG_URL]
    assert wrapped["tags"] == [
        {"name": "Bareback Zone"},
        {"name": "Bisexual Porn Report"},
    ]
    assert "url" not in wrapped["performers"][0]

    performer = wb.stash_action("performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Rocky Tate"

    by_name = wb.stash_action("sceneByName", {"name": "Rocky Tate"})
    assert isinstance(by_name, list) and by_name

    perfs = wb.stash_action("performerByName", {"name": "Rocky Tate"})
    assert isinstance(perfs, list) and perfs[0]["url"] == PERFORMER_URL

    frag = wb.stash_action("sceneByFragment", {"url": BLOG_URL})
    assert frag["code"] == "108361"

    perf_frag = wb.stash_action(
        "performerByFragment", {"name": "Rocky Tate"})
    assert perf_frag["name"] == "Rocky Tate"


def test_main_returns_empty_on_scene_by_name_error(monkeypatch, capsys):
    monkeypatch.setattr(
        wb, "http_text", lambda *a, **k: (_ for _ in ()).throw(
            wb.ScraperError("boom")))
    monkeypatch.setattr(
        wb.sys, "stdin",
        type("In", (), {"read": staticmethod(lambda: json.dumps(
            {"name": "anything"}))})())
    assert wb.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []
