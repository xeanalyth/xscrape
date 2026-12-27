import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "prnvids_scraper.py"
SPEC = importlib.util.spec_from_file_location("prnvids_scraper", SCRAPER)
pv = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pv)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://prnvids.com/anal-intercourse/"
    "he-is-fucking-my-ass-close-up-cum-in-my-ass/"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = pv.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "He is fucking my ass close up Cum in my ass"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2023-08-18"
    assert scene["duration"] == 603
    assert scene["code"] == "112344"
    assert scene["image"].endswith(
        "/2023/08/he-is-fucking-my-ass-close-up-cum-in-my-ass.jpg")
    assert scene["studio"] == {
        "name": "PRNVIDS",
        "url": "https://prnvids.com/",
    }
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:2] == ["Anal Intercourse", "Ass"]
    assert "Fucking" in tags


def test_parse_search_results():
    scenes = pv._scene_cards(fixture("search.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == (
        "Two Sexy Girlfriends Group Fuck Having Anal Sex 2")
    assert scenes[0]["url"] == (
        "https://prnvids.com/sex-orgy/"
        "two-sexy-girlfriends-group-fuck-having-anal-sex-2-2/")
    assert scenes[0]["image"].endswith(".jpg")


def test_scene_url_rejects_category_page():
    try:
        pv._scene_url_from("https://prnvids.com/porn-niches/anal-intercourse/")
    except pv.ScraperError:
        pass
    else:
        raise AssertionError("category page should not be a scene URL")


def test_clean_title_removes_site_noise():
    assert pv.clean_title("Some Scene - PRNVIDS.com.mp4") == "Some Scene"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(pv, "_proxy_override", None)
    monkeypatch.setenv("PRNVIDS_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert pv._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("PRNVIDS_PROXY")
    assert pv._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(pv, "_proxy_override", None)
    monkeypatch.delenv("PRNVIDS_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(pv.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(pv, "_curl_text", fake_curl)
    assert pv.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


ACTOR_HTML = """
<html><head><link rel="canonical" href="https://prnvids.com/actor/aaliyah-love/"></head>
<body><h1 class="widget-title"><i class="fa fa-star"></i>Video Actor:
<span>Aaliyah Love</span></h1></body></html>
"""


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(pv, "http_text", lambda url, proxy=None: ACTOR_HTML)
    performer = pv.fetch_performer("https://prnvids.com/actor/aaliyah-love/")
    assert performer == {
        "name": "Aaliyah Love",
        "urls": ["https://prnvids.com/actor/aaliyah-love/"],
    }


def test_search_performers(monkeypatch):
    payload = [{
        "name": "Aaliyah Love",
        "link": "https://prnvids.com/actor/aaliyah-love/",
        "description": "An actor bio.",
    }]
    monkeypatch.setattr(pv, "http_text",
                        lambda url, proxy=None: json.dumps(payload))
    assert pv.search_performers("Aaliyah") == [{
        "name": "Aaliyah Love",
        "urls": ["https://prnvids.com/actor/aaliyah-love/"],
        "details": "An actor bio.",
    }]


def test_parse_scene_accepts_itemtype_without_itemprop_video():
    html = """
    <article id="post-42" class="post-42" itemprop="video" itemscope
      itemtype="https://schema.org/VideoObject">
      <meta itemprop="name" content="Itemtype Scene">
      <meta itemprop="duration" content="PT2M0S">
    </article>
    """
    html = html.replace('itemprop="video" ', "")
    scene = pv.parse_scene(html, "https://prnvids.com/anal/actor-scene/")
    assert scene["title"] == "Itemtype Scene"
    assert scene["duration"] == 120
    assert scene["code"] == "42"


def test_parse_scene_prefers_last_itemprop_name():
    html = """
    <article id="post-252" itemscope
      itemtype="https://schema.org/VideoObject">
      <meta itemprop="name" content="PRNVIDS">
      <meta itemprop="name" content="Arab Babe Mia Khalifa Gives Us The Girlfriend Experience in POV">
      <meta itemprop="duration" content="P0DT0H11M53S">
    </article>
    """
    scene = pv.parse_scene(html, "https://prnvids.com/arab-porn/arab-babe/")
    assert scene["title"] == (
        "Arab Babe Mia Khalifa Gives Us The Girlfriend Experience in POV")
    assert scene["duration"] == 713
