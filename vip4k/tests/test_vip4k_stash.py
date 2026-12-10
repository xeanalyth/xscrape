import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "vip4k_scraper.py"
SPEC = importlib.util.spec_from_file_location("vip4k_scraper", SCRAPER)
vip = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vip)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
DENIED_HTML = (FIXTURES / "scene_denied.html").read_text(encoding="utf-8")
FULL_HTML = (FIXTURES / "scene_full.html").read_text(encoding="utf-8")
DETAILS_HTML = (FIXTURES / "scene_details.html").read_text(encoding="utf-8")
PLAYER_ITEM_HTML = (FIXTURES / "scene_player_item.html").read_text(
    encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")

SCENE_URL = "https://vip4k.com/en/videos/1469"
DENIED_URL = "https://black4k.com/en/videos/10"
FULL_URL = "https://bride4k.com/en/videos/1161"
DETAILS_URL = "https://mommy4k.com/en/videos/1409"
PLAYER_ITEM_URL = "https://fist4k.com/en/videos/516"


def test_parse_scene_vip_template():
    scene = vip.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Dreams cum true"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-19"
    assert scene["image"] == (
        "https://img.vip4k.com/albums/"
        "1d4045e2-5b4f-4740-8248-9c37ba0716a5/posters/"
        "vip4k_thumb_player.webp")
    assert scene["details"].startswith("A quiet evening")
    assert scene["studio"] == {"name": "Pie4K"}
    assert scene["performers"] == [
        {"name": "Kitty Wild"}, {"name": "Karman"}]
    assert {"name": "Blowjob"} in scene["tags"]
    assert {"name": "Pussy Licking"} in scene["tags"]
    assert "duration" not in scene


def test_parse_scene_denied_template():
    scene = vip.parse_scene(DENIED_HTML, DENIED_URL)

    assert scene["title"] == "The best selfie ever!"
    assert scene["duration"] == 1220
    assert scene["studio"] == {"name": "Black4K"}
    assert scene["performers"] == [
        {"name": "Nesty"}, {"name": "Antonio Black"}]
    assert scene["details"].startswith("Spending time")
    assert scene["image"].endswith(".jpg")


def test_parse_scene_full_template():
    scene = vip.parse_scene(FULL_HTML, FULL_URL)

    assert scene["title"] == "Intolerable Purity"
    assert scene["duration"] == 1440
    assert scene["studio"] == {"name": "Bride4K"}
    assert scene["performers"] == [
        {"name": "Vixi Rafi"}, {"name": "Neeo"}]
    assert scene["details"].endswith("refuse.")


def test_parse_scene_details_template():
    scene = vip.parse_scene(DETAILS_HTML, DETAILS_URL)

    assert scene["title"] == "Midnight Snack"
    assert scene["duration"] == 2191
    assert scene["studio"] == {"name": "Mommy4K"}
    assert [p["name"] for p in scene["performers"]] == [
        "Texas Patti", "Milan Rodriguez"]


def test_parse_scene_player_item_template():
    scene = vip.parse_scene(PLAYER_ITEM_HTML, PLAYER_ITEM_URL)

    assert scene["title"] == "My secret wish \u2013 fisting!"
    assert scene["duration"] == 1682
    assert [p["name"] for p in scene["performers"]] == [
        "Rayana Bang", "Tommy Gold"]


def test_parse_scene_list():
    scenes = vip.parse_scene_list(SEARCH_HTML, "https://vip4k.com", limit=2)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "Dreams cum true"
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 2782
    assert scenes[0]["date"] == "2026-11-19"
    assert scenes[0]["studio"] == {"name": "Pie4K"}
    assert scenes[0]["performers"] == [{"name": "Kitty Wild"}]
    assert scenes[1]["title"] == "Yieldren of Men"
    assert scenes[1]["duration"] == 2869


@pytest.mark.parametrize("value,expected", [
    ("46:22", 2782),
    ("1:02:03", 3723),
    ("24 mins", 1440),
    ("", None),
])
def test_parse_duration(value, expected):
    assert vip._parse_duration(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("2026-11-19", "2026-11-19"),
    ("2026/12/01", "2026-12-01"),
    ("nonsense", None),
])
def test_parse_date(value, expected):
    assert vip._date(value) == expected


@pytest.mark.parametrize("domain", sorted(vip.SITE_NAMES))
def test_scene_urls_for_every_network_domain(domain):
    url = f"https://{domain}/en/videos/123"
    assert vip.domain_from_url(url) == domain
    assert vip.is_scene_url(url)


def test_url_helpers_reject_non_scene_pages():
    assert not vip.is_scene_url("https://vip4k.com/en/search/dreams")
    assert not vip.is_scene_url("https://vip4k.com/en/videos/")
    with pytest.raises(vip.ScraperError):
        vip.domain_from_url("https://example.com/en/videos/1")


def test_proxy_normalization():
    assert vip._normalize_proxy("socks5://127.0.0.1:1080") == (
        "socks5h://127.0.0.1:1080")
    assert vip._normalize_proxy("https://proxy:8080") == (
        "https://proxy:8080")


def test_fetch_scene_enriches_duration_from_search(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            return SEARCH_HTML
        return SCENE_HTML

    monkeypatch.setattr(vip, "http_text", fake_http)

    scene = vip.fetch_scene(SCENE_URL)

    assert scene["title"] == "Dreams cum true"
    assert scene["duration"] == 2782


def test_stash_scene_by_url(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            return SEARCH_HTML
        return SCENE_HTML

    monkeypatch.setattr(vip, "http_text", fake_http)

    scene = vip.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Dreams cum true"
    assert scene["date"] == "2026-11-19"
    assert scene["duration"] == 2782


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        vip, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = vip.stash_action("sceneByName", {"name": "dreams cum true"})

    assert scenes[0]["title"] == "Dreams cum true"
    assert scenes[0]["url"] == SCENE_URL


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/search/" in url:
            return SEARCH_HTML
        return SCENE_HTML

    monkeypatch.setattr(vip, "http_text", fake_http)

    scene = vip.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Dreams cum true.mp4"}],
    })

    assert scene["title"] == "Dreams cum true"
    assert scene["duration"] == 2782


def test_parse_model_index():
    models = vip.parse_model_index(
        (FIXTURES / "models.html").read_text(encoding="utf-8"))

    assert models == [
        {
            "name": "Alexia Anders",
            "image": (
                "https://cdn.black4k.com/content/models/aaa/formats/pinned.jpg"),
        },
        {
            "name": "Aaliyah Love",
            "image": (
                "https://cdn.black4k.com/content/models/bbb/formats/aaliyah.jpg"),
        },
    ]


def test_performer_for_name_searches_sorted_pages(monkeypatch):
    pages = {
        "https://vip4k.com/en/models/name": (
            '<div class="section__grid" data-thumbs-pages="3"></div>'
            '<a class="actor-item"><div class="actor-item__pic">'
            '<img src="//cdn.black4k.com/pinned.jpg"></div>'
            '<div class="actor-item__text">Alexia Anders</div></a>'),
        "https://vip4k.com/en/models/name/2": (
            '<a class="actor-item"><div class="actor-item__pic">'
            '<img src="//cdn.black4k.com/bob.jpg"></div>'
            '<div class="actor-item__text">Bob Smith</div></a>'),
        "https://vip4k.com/en/models/name/3": (
            '<a class="actor-item"><div class="actor-item__pic">'
            '<img src="//cdn.black4k.com/zoe.jpg"></div>'
            '<div class="actor-item__text">Zoe Doll</div></a>'),
    }
    monkeypatch.setattr(vip, "http_text", lambda url, *a, **k: pages[url])

    performer = vip.performer_for_name("Zoe Doll")

    assert performer == {
        "name": "Zoe Doll",
        "image": "https://cdn.black4k.com/zoe.jpg",
    }


def test_performer_for_name_scans_pinned_first_card(monkeypatch):
    monkeypatch.setattr(
        vip, "http_text",
        lambda *a, **k: (
            '<div class="section__grid" data-thumbs-pages="1"></div>'
            '<a class="actor-item"><div class="actor-item__pic">'
            '<img src="//cdn.black4k.com/aaliyah.jpg"></div>'
            '<div class="actor-item__text">Aaliyah Love</div></a>'))

    assert vip.performer_for_name("Aaliyah Love") == {
        "name": "Aaliyah Love",
        "image": "https://cdn.black4k.com/aaliyah.jpg",
    }


def test_performer_actions(monkeypatch):
    monkeypatch.setattr(
        vip, "performer_for_name",
        lambda name, domain="vip4k.com": {"name": name})

    assert vip.stash_action("performerByName", {"name": "Mad Bundy"}) == [
        {"name": "Mad Bundy"}]
    assert vip.stash_action(
        "performerByFragment", {"name": "Mad Bundy"}) == {"name": "Mad Bundy"}
    with pytest.raises(vip.ScraperError):
        vip.stash_action("performerByURL", {"url": "https://vip4k.com/"})
