import datetime as dt
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_scraper", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
NOW = dt.datetime(2026, 12, 2, 16, 0, tzinfo=dt.timezone.utc)

PORNTREX_URL = "https://www.porntrex.com/video/3427437/blonde-babe8"
XOZILLA_URL = (
    "https://www.xozilla.com/videos/847306/"
    "realityjunkies-my-naughty-stepsister-2-scene-1-"
    "wake-up-call-1-gianna-gem/"
)
SEXVID_URL = (
    "https://www.sexvid.xxx/"
    "hot-video-with-the-busty-arabian-porn-slut-mia-khalifa.html"
)

PORNTREX_MODEL_URL = "https://www.porntrex.com/models/abella-danger/"
XOZILLA_MODEL_URL = "https://www.xozilla.com/models/gianna-gem/"
SEXVID_MODEL_URL = "https://www.sexvid.xxx/pornstars/mia-khalifa/"

PORNICOM_URL = (
    "https://www.pornicom.com/videos/2751794/"
    "helping-step-mom-pay-the-mortgage/"
)
THREEMOVS_URL = (
    "https://www.3movs.com/videos/466541/"
    "i-wish-my-stepbro-would-give-it-to-me/"
)
VIKIPORN_URL = (
    "https://www.vikiporn.com/videos/4374279/"
    "disciplinary-stepdaughter-orgy/"
)
AVEXXX_URL = (
    "https://avexxx.com/video/61724/"
    "her-place-after-the-club-big-tits-ride-my-face-glasses-on/"
)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


SCENE_FIXTURES = {
    "porntrex": ("porntrex_scene.html", PORNTREX_URL),
    "xozilla": ("xozilla_scene.html", XOZILLA_URL),
    "sexvid": ("sexvid_scene.html", SEXVID_URL),
}
SEARCH_FIXTURES = {
    "porntrex": "porntrex_search.html",
    "xozilla": "xozilla_search.html",
    "sexvid": "sexvid_search.html",
}
MODEL_FIXTURES = {
    "porntrex": ("porntrex_model.html", PORNTREX_MODEL_URL),
    "xozilla": ("xozilla_model.html", XOZILLA_MODEL_URL),
    "sexvid": ("sexvid_model.html", SEXVID_MODEL_URL),
}
INDEX_FIXTURES = {
    "porntrex": "porntrex_models.html",
    "xozilla": "xozilla_models.html",
    "sexvid": "sexvid_models.html",
}


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(kvs, "_now", lambda: NOW)


def test_parse_porntrex_scene():
    scene = kvs.parse_scene(fixture("porntrex_scene.html"), PORNTREX_URL)

    assert scene["title"] == "blonde babe 6"
    assert scene["url"] == PORNTREX_URL
    assert scene["date"] == "2026-12-02"
    assert scene["image"] == (
        "https://ptx.cdntrex.com/contents/videos_screenshots/"
        "3427000/3427437/preview.jpg"
    )
    assert scene["duration"] == 2032
    assert scene["details"] == (
        "Sky Pierce - No toys No problem Found A Bigger One Down "
        "The Hall No batteries Required"
    )
    assert [item["name"] for item in scene["performers"]] == [
        "Abbie Cat", "Sky Pierce"]
    assert [item["name"] for item in scene["tags"]] == [
        "Blonde", "Babe", "Hardcore", "blonde babe", "sky pierce"]
    assert "studio" not in scene


def test_parse_xozilla_scene():
    scene = kvs.parse_scene(fixture("xozilla_scene.html"), XOZILLA_URL)

    assert scene["title"] == (
        "RealityJunkies - My Naughty Stepsister 2 Scene 1 - "
        "Wake Up Call! 1 - Gianna Gem"
    )
    assert scene["url"] == XOZILLA_URL
    assert scene["date"] == "2026-11-04"
    assert scene["image"] == (
        "https://i.xozilla.com/contents/videos_screenshots/"
        "847000/847306/preview.jpg"
    )
    assert scene["duration"] == 900
    assert scene["studio"] == {
        "name": "RealityJunkies",
        "url": "https://www.xozilla.com/channels/reality-junkies/",
    }
    assert [item["name"] for item in scene["performers"]] == [
        "Robby Echo", "Gianna Gem"]
    tag_names = [item["name"] for item in scene["tags"]]
    assert tag_names[:3] == ["Wake up", "Naughty", "Stepsister"]
    assert "Creampie" in tag_names
    assert "Stepsister" in tag_names
    assert "details" not in scene


def test_parse_sexvid_scene():
    scene = kvs.parse_scene(fixture("sexvid_scene.html"), SEXVID_URL)

    assert scene["title"] == (
        "Hot video with the busty Arabian porn slut Mia Khalifa")
    assert scene["url"] == SEXVID_URL
    assert scene["date"] == "2025-01-07"
    assert scene["image"] == (
        "https://cdn1.sexvid.xxx/contents/videos_screenshots/"
        "92000/92390/preview.jpg"
    )
    assert scene["duration"] == 424
    assert scene["details"].startswith(
        "This is one of thea earlier videos")
    assert scene["studio"] == {
        "name": "BangBros Network",
        "url": "https://www.sexvid.xxx/group/bangbros-network/",
    }
    assert [item["name"] for item in scene["performers"]] == ["Mia Khalifa"]
    assert [item["name"] for item in scene["tags"]] == [
        "Arab", "Babes", "Big Ass", "Big Boobs", "Blowjobs",
        "Brunettes", "Pornstars", "Pussy Licking", "Shaved",
    ]


def test_flashvars_parser_skips_js_expression():
    flashvars = kvs._find_flashvars(fixture("sexvid_scene.html"))

    assert flashvars is not None
    assert flashvars["video_id"] == "92390"
    assert flashvars["video_title"].startswith("Hot video")
    assert "adv_pre_vast" not in flashvars
    assert flashvars["adv_pre_vast_alt"] == "/orca/vast.php?sub=111111"


def test_parse_search_lists():
    porntrex = kvs.parse_scene_list(fixture("porntrex_search.html"), "porntrex")
    assert len(porntrex) == 2
    assert porntrex[0]["title"] == "blonde babe 6"
    assert porntrex[0]["url"] == PORNTREX_URL
    assert porntrex[0]["image"].startswith("https://ptx.cdntrex.com/")
    assert porntrex[0]["duration"] == 2032

    xozilla = kvs.parse_scene_list(fixture("xozilla_search.html"), "xozilla")
    assert len(xozilla) == 2
    assert xozilla[0]["title"].startswith("RealityJunkies")
    assert xozilla[0]["url"] == XOZILLA_URL
    assert xozilla[0]["image"] == (
        "https://i.xozilla.com/contents/videos_screenshots/"
        "847000/847306/300x169/6.jpg"
    )
    assert xozilla[0]["duration"] == 900

    sexvid = kvs.parse_scene_list(fixture("sexvid_search.html"), "sexvid")
    assert len(sexvid) == 2
    assert sexvid[0]["title"].startswith("Hot video")
    assert sexvid[0]["url"] == SEXVID_URL
    assert sexvid[0]["image"].endswith("/92000/92390/284x160/4.jpg")
    assert sexvid[0]["duration"] == 424


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_search_scenes(monkeypatch, site):
    search_html = fixture(SEARCH_FIXTURES[site])
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return search_html

    monkeypatch.setattr(kvs, "http_text", fake_http)

    results = kvs.search_scenes(site, "blonde babe 6", limit=2)

    assert results
    assert requested and requested[0].startswith("https://www.")
    assert requested[0].endswith("/")


def test_search_scenes_treats_404_as_no_results(monkeypatch):
    def missing(url, *args, **kwargs):
        raise kvs.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(kvs, "http_text", missing)

    assert kvs.search_scenes("xgroovy", "nothing matches this") == []


def test_search_scenes_clamps_long_query(monkeypatch):
    import urllib.parse

    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return ""

    monkeypatch.setattr(kvs, "http_text", fake_http)
    query = " ".join(["word%d" % index for index in range(40)])
    kvs.search_scenes("trahkino", query)
    encoded = urllib.parse.urlsplit(requested[0]).path
    decoded = urllib.parse.unquote(encoded.split("/search/", 1)[1]).strip("/")
    assert len(decoded) <= kvs.SEARCH_QUERY_MAX_CHARS
    assert query.startswith(decoded)
    assert decoded.endswith("word11")


def test_clean_title_and_pick_best():
    assert kvs._clean_title(
        "Threesome Scene - Porntrex.com - XXX Videos.mp4") == "Threesome Scene"
    assert kvs._clean_title(
        "RealityJunkies - Scene - Xozilla.com.mp4") == "RealityJunkies - Scene"
    assert kvs._clean_title(
        "Hot video - SexVid.xxx.mp4") == "Hot video"
    assert kvs._clean_title("Scene [Porntrex]") == "Scene"
    assert kvs._clean_title("Scene.Name.XXX.1080p.mp4") == "Scene Name XXX"

    scenes = kvs.parse_scene_list(fixture("porntrex_search.html"), "porntrex")
    assert kvs.pick_best(scenes, "blonde babe 6") is scenes[0]
    assert kvs.pick_best(scenes, "blonde babe 6 extended") is scenes[0]
    assert kvs.pick_best([], "anything") is None


def test_pick_best_matches_a_middle_fragment_and_rejects_noise():
    scenes = [
        {"title": "Big Black Cock For Sexy Ebony September Reign"},
        {"title": "Big Black Cock For Kleio"},
    ]
    assert kvs.pick_best(scenes, "Cock For Kleio") is scenes[1]
    assert kvs.pick_best(
        [{"title": "Hot babe vibed and machine fucked"}], "Fuck Em Till") is None


def test_parse_porntrex_performer():
    performer = kvs.parse_performer(
        fixture("porntrex_model.html"), PORNTREX_MODEL_URL)

    assert performer["name"] == "Abella Danger"
    assert performer["url"] == PORNTREX_MODEL_URL
    assert performer["image"] == (
        "https://ptx.cdntrex.com/contents/models/62/s1_31.jpg")
    assert performer["country"] == "US"
    assert performer["height"] == "162"
    assert performer["weight"] == "59"


def test_parse_xozilla_performer():
    performer = kvs.parse_performer(
        fixture("xozilla_model.html"), XOZILLA_MODEL_URL)

    assert performer == {
        "name": "Gianna Gem",
        "url": XOZILLA_MODEL_URL,
    }


def test_parse_sexvid_performer():
    performer = kvs.parse_performer(
        fixture("sexvid_model.html"), SEXVID_MODEL_URL)

    assert performer["name"] == "Mia Khalifa"
    assert performer["url"] == SEXVID_MODEL_URL
    assert performer["image"] == (
        "https://cdn1.sexvid.xxx/contents/models/2364/"
        "s2_MIA%20KHALIFA.jpg"
    )
    assert performer["aliases"] == (
        "Sarah Chamone, Mia Khalista, Sarah Jo Chamone, Sarah Jo O'Brien")
    assert performer["gender"] == "Female"
    assert performer["birthdate"] == "1993-02-10"
    assert performer["country"] == "LB"
    assert performer["details"].startswith("Middle-Eastern eye candy")


@pytest.mark.parametrize("site,expected", [
    ("porntrex", ("Abella Danger",
                  "https://www.porntrex.com/models/abella-danger/")),
    ("xozilla", ("Gianna Gem",
                 "https://www.xozilla.com/models/gianna-gem/")),
    ("sexvid", ("Mia Khalifa",
                "https://www.sexvid.xxx/pornstars/mia-khalifa/")),
])
def test_parse_model_index(site, expected):
    entries = kvs._parse_model_index(fixture(INDEX_FIXTURES[site]), site)

    assert (expected[0], expected[1]) in [
        (entry["name"], entry["url"]) for entry in entries]


@pytest.mark.parametrize("site,name,expected", [
    ("porntrex", "abella", "Abella Danger"),
    ("xozilla", "gianna", "Gianna Gem"),
    ("sexvid", "mia", "Mia Khalifa"),
])
def test_search_performers(monkeypatch, site, name, expected):
    index_html = fixture(INDEX_FIXTURES[site])
    monkeypatch.setattr(kvs, "http_text", lambda *a, **k: index_html)

    results = kvs.search_performers(site, name)

    assert results[0]["name"] == expected
    assert results[0]["url"].startswith("https://")


def test_name_matches_possessive_suffix():
    assert kvs._name_matches("Alisa Ford's", "Alisa Ford")
    assert kvs._name_matches("Alisa Ford", "Alisa Ford")
    assert not kvs._name_matches("Alisa Ford", "Alisa Lane")
    assert not kvs._name_matches("", "Alisa Ford")


def test_search_performers_falls_back_to_possessive_page(monkeypatch):
    monkeypatch.setattr(kvs, "http_text", lambda *a, **k: "<html></html>")
    monkeypatch.setattr(kvs, "fetch_performer", lambda value, site=None: {
        "name": "Alisa Ford's",
        "url": "https://www.analdin.xxx/models/alisa-ford/",
    })

    results = kvs.search_performers("analdin", "Alisa Ford")

    assert results == [{
        "name": "Alisa Ford's",
        "url": "https://www.analdin.xxx/models/alisa-ford/",
    }]


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_stash_scene_by_url(monkeypatch, site):
    scene_html, url = SCENE_FIXTURES[site]
    monkeypatch.setattr(
        kvs, "http_text", lambda *a, **k: fixture(scene_html))

    scene = kvs.stash_action("sceneByURL", {"url": url})

    assert scene["url"] == url
    assert scene["title"]
    assert scene["duration"]


@pytest.mark.parametrize("site,filename,expected_title", [
    ("porntrex", "blonde babe 6 - Porntrex.com.mp4", "blonde babe 6"),
    ("xozilla",
     "RealityJunkies - My Naughty Stepsister 2 Scene 1 - "
     "Wake Up Call! 1 - Gianna Gem - Xozilla.com.mp4",
     "RealityJunkies - My Naughty Stepsister 2 Scene 1 - "
     "Wake Up Call! 1 - Gianna Gem"),
    ("sexvid",
     "Hot video with the busty Arabian porn slut Mia Khalifa - "
     "SexVid.xxx.mp4",
     "Hot video with the busty Arabian porn slut Mia Khalifa"),
])
def test_stash_scene_by_fragment(monkeypatch, site, filename, expected_title):
    scene_html, scene_url = SCENE_FIXTURES[site]
    search_html = fixture(SEARCH_FIXTURES[site])

    def fake_http(url, *args, **kwargs):
        if "/search/" in url or "/s/" in url:
            return search_html
        return scene_html

    monkeypatch.setattr(kvs, "http_text", fake_http)

    scene = kvs.stash_action(
        "sceneByFragment",
        {"site": site, "files": [{"path": "/media/" + filename}]},
    )

    assert scene["title"] == expected_title
    assert scene["url"] == scene_url


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_stash_scene_by_query_fragment(monkeypatch, site):
    scene_html, url = SCENE_FIXTURES[site]
    monkeypatch.setattr(
        kvs, "http_text", lambda *a, **k: fixture(scene_html))

    scene = kvs.stash_action(
        "sceneByQueryFragment", {"url": url, "site": site})

    assert scene["url"] == url


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_stash_scene_by_name(monkeypatch, site):
    search_html = fixture(SEARCH_FIXTURES[site])
    monkeypatch.setattr(kvs, "http_text", lambda *a, **k: search_html)

    results = kvs.stash_action(
        "sceneByName", {"site": site, "name": "test query"})

    assert isinstance(results, list)
    assert results
    assert results[0]["title"]


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_stash_performer_by_url(monkeypatch, site):
    model_html, url = MODEL_FIXTURES[site]
    monkeypatch.setattr(
        kvs, "http_text", lambda *a, **k: fixture(model_html))

    performer = kvs.stash_action("performerByURL", {"url": url})

    assert performer["url"] == url
    assert performer["name"]


@pytest.mark.parametrize("site", ["porntrex", "xozilla", "sexvid"])
def test_stash_performer_by_name_and_fragment(monkeypatch, site):
    index_html = fixture(INDEX_FIXTURES[site])
    model_html, model_url = MODEL_FIXTURES[site]

    def fake_http(url, *args, **kwargs):
        if url.rstrip("/").endswith(("models", "pornstars")):
            return index_html
        return fixture(model_html)

    monkeypatch.setattr(kvs, "http_text", fake_http)

    name = {
        "porntrex": "Abella Danger",
        "xozilla": "Gianna Gem",
        "sexvid": "Mia Khalifa",
    }[site]

    results = kvs.stash_action(
        "performerByName", {"site": site, "name": name})
    assert results[0]["name"] == name

    performer = kvs.stash_action(
        "performerByFragment", {"site": site, "name": name})
    assert performer["name"] == name
    assert performer["url"] == model_url


def test_performer_url_from():
    assert kvs.performer_url_from(
        "porntrex", "Abella Danger") == (
        "https://www.porntrex.com/models/abella-danger/")
    assert kvs.performer_url_from(
        "sexvid", "Mia Khalifa") == (
        "https://www.sexvid.xxx/pornstars/mia-khalifa/")
    assert kvs.performer_url_from(
        "xozilla", XOZILLA_MODEL_URL) == XOZILLA_MODEL_URL

    with pytest.raises(kvs.ScraperError):
        kvs.performer_url_from(
            "porntrex", "https://www.xozilla.com/models/gianna-gem/")


def test_stash_cli_uses_site_hint(monkeypatch, capsys):
    search_html = fixture(SEARCH_FIXTURES["porntrex"])
    monkeypatch.setattr(kvs, "http_text", lambda *a, **k: search_html)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"name": "blonde babe 6"})))

    assert kvs.main([
        "--stash", "sceneByName", "--site", "porntrex"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["title"] == "blonde babe 6"


def test_duration_and_date_helpers():
    assert kvs._parse_duration("08:00") == 480
    assert kvs._parse_duration("1:02:03") == 3723
    assert kvs._parse_duration("33min 52sec") == 2032
    assert kvs._parse_duration("15min 00sec") == 900
    assert kvs._parse_duration("40m:53s") == 2453
    assert kvs._parse_duration("900") == 900
    assert kvs._parse_duration("") is None

    assert kvs._date("2025-01-07 22:40:01") == "2025-01-07"
    assert kvs._date("10.02.1993") == "1993-02-10"
    assert kvs._date("5 hours ago") == "2026-12-02"
    assert kvs._date("4 weeks ago") == "2026-11-04"
    assert kvs._date("N/A") is None


def test_url_helpers_reject_unknown_site():
    assert kvs.site_from_url(PORNTREX_URL) == "porntrex"
    assert kvs.site_from_url(XOZILLA_URL) == "xozilla"
    assert kvs.site_from_url(SEXVID_URL) == "sexvid"
    assert kvs.is_scene_url("sexvid", SEXVID_URL)
    assert not kvs.is_scene_url("sexvid", SEXVID_MODEL_URL)

    with pytest.raises(kvs.ScraperError):
        kvs.site_from_url("https://example.com/video/1/")

    with pytest.raises(kvs.ScraperError):
        kvs.fetch_scene("https://www.porntrex.com/models/abella-danger/")


@pytest.mark.parametrize("site,url", [
    ("pornicom", PORNICOM_URL),
    ("3movs", THREEMOVS_URL),
    ("vikiporn", VIKIPORN_URL),
    ("avexxx", AVEXXX_URL),
])
def test_new_site_url_helpers(site, url):
    assert kvs.site_from_url(url) == site
    assert kvs.is_scene_url(site, url)
    assert not kvs.is_model_url(site, url)
    assert kvs.performer_url_from(site, "Test Model").startswith("https://")


def _flashvars_page(models="", categories="Category A", tags="Tag A"):
    return (
        "<html><head>"
        '<meta property="og:image" content="https://cdn.example/preview.jpg">'
        "</head><body><script>"
        "var flashvars = {"
        "video_id: '1', "
        "video_title: 'Test Scene', "
        f"video_models: '{models}', "
        f"video_categories: '{categories}', "
        f"video_tags: '{tags}', "
        "preview_url: 'https://cdn.example/preview.jpg'"
        "};</script></body></html>"
    )


@pytest.mark.parametrize("site,url,performers", [
    ("pornicom", PORNICOM_URL, ["Model One"]),
    ("3movs", THREEMOVS_URL, []),
    ("vikiporn", VIKIPORN_URL, []),
    ("avexxx", AVEXXX_URL, []),
])
def test_parse_flashvars_sites(site, url, performers):
    html_text = _flashvars_page(
        models="Model One" if performers else "")

    scene = kvs.parse_scene(html_text, url, site)

    assert scene["title"] == "Test Scene"
    assert scene["url"] == url
    assert scene["image"] == "https://cdn.example/preview.jpg"
    assert [item["name"] for item in scene["tags"]] == [
        "Category A", "Tag A"]
    assert [item["name"] for item in scene.get("performers", [])] == performers


@pytest.mark.parametrize("site,title,expected", [
    ("pornicom", "Most Recent Beata Undine Porn Videos", "Beata Undine"),
    ("vikiporn", "Most Recent Ania Kinski Porn Videos", "Ania Kinski"),
    ("3movs", "Gianna Gem's Porn Videos - 3Movs", "Gianna Gem"),
])
def test_new_site_performer_name(site, title, expected):
    html_text = f"<html><head><title>{title}</title></head></html>"

    assert kvs._performer_name(site, html_text) == expected


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = ["kvs_scraper.py"]

    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())

    assert "content_hash: " + digest.hexdigest() in manifest
    for name in files:
        assert "- " + name in manifest


def test_every_site_has_a_sibling_package():
    packages = Path(__file__).resolve().parents[2]

    for site in kvs.SITES:
        assert (packages / site / "manifest").is_file(), site
        assert (packages / site / f"{site}.yml").is_file(), site


def test_solver_text_uses_named_session(monkeypatch):
    calls = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        calls.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(kvs, "FLARESOLVERR_URL", "http://solver/v1")
    monkeypatch.setattr(kvs, "request_with_session", fake_request)
    assert kvs.solver_text(PORNTREX_URL, "http://proxy:3128") == "<html/>"
    assert calls["kwargs"]["session"] == kvs.FLARESOLVERR_SESSION
    assert calls["kwargs"]["proxy"] == "http://proxy:3128"
