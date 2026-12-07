import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SCRAPER = ROOT / "definebabe_scraper.py"
SPEC = importlib.util.spec_from_file_location("definebabe_scraper", SCRAPER)
definebabe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(definebabe)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.definebabe.com/video/2us2/"
    "Naughty-Blonde-Girl-Miley-Miles-Gets-Fucked-With-Her-Red-Stockings-On/"
)
PERFORMER_URL = "https://www.definebabe.com/models/lw32/Miley-Miles/"


# ---------------------------------------------------------------------------
# Script parser tests
# ---------------------------------------------------------------------------


def test_parse_scene():
    scene = definebabe.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Naughty blonde girl Miley Miles gets fucked with her red stockings on")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://s3.definebabe.com/t/6/407/"
        "30efde77b1c87378106682bc33db8a37_big.webp")
    assert scene["duration"] == 2694
    assert scene["studio"] == {
        "name": "MYLF",
        "url": "https://www.definebabe.com/reviews/Mylf/",
    }
    assert scene["performers"] == [{
        "name": "Miley Miles",
        "url": PERFORMER_URL,
    }]
    assert {"name": "cumshot"} in scene["tags"]
    assert {"name": "blowjob"} in scene["tags"]
    # The release date on this fixture is the site's 0000-00-00 placeholder.
    assert "date" not in scene


def test_parse_scene_requires_title():
    with pytest.raises(definebabe.ScraperError):
        definebabe.parse_scene("<html></html>", SCENE_URL)


def test_parse_scene_list():
    scenes = definebabe.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first["title"] == (
        "Naughty blonde girl Miley Miles gets fucked with her red stockings on")
    assert first["url"] == SCENE_URL
    assert first["duration"] == 2694
    assert first["image"] == (
        "https://s3.definebabe.com/t/6/407/"
        "30efde77b1c87378106682bc33db8a37_big.webp")
    assert first["performers"] == [{
        "name": "Miley Miles",
        "url": PERFORMER_URL,
    }]
    assert scenes[1]["duration"] == 605


def test_parse_performer():
    performer = definebabe.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Miley Miles"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://s3.definebabe.com/t/ps/1/83/1021358_normal.webp")
    assert performer["aliases"] == "Miley M"
    assert performer["country"] == "US"
    assert performer["height"] == "163"
    assert performer["weight"] == "54"
    assert performer["measurements"] == "34B-24-34"
    assert performer["details"] == "Miley Miles is a blonde model and performer."
    # The site's clearly-fake 1960-01-01 placeholder is not copied.
    assert "birthdate" not in performer


def test_parse_performer_list():
    entries = definebabe.parse_performer_list(SEARCH_HTML)

    assert entries == [{
        "name": "Miley Miles",
        "url": PERFORMER_URL,
        "image": "https://s3.definebabe.com/t/ps/1/83/1021358_ball.webp",
    }]


@pytest.mark.parametrize("raw,expected", [
    ("Naughty Scene - DefineBabe.com - XXX Videos.mp4", "Naughty Scene"),
    ("Naughty Scene / DefineBabe.com", "Naughty Scene"),
    ("Scene [DefineBabe].mp4", "Scene"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
])
def test_clean_title(raw, expected):
    assert definebabe.clean_title(raw) == expected


def test_video_helpers():
    assert definebabe.video_id_from(SCENE_URL) == "2us2"
    assert definebabe.video_id_from("2us2") == "2us2"
    assert definebabe.video_url_from(SCENE_URL) == SCENE_URL
    assert definebabe.video_url_from("2us2") == (
        "https://www.definebabe.com/video/2us2/x/")
    with pytest.raises(definebabe.ScraperError):
        definebabe.video_url_from("https://example.com/video/2us2/x/")


def test_performer_url_from():
    assert definebabe.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert definebabe.performer_url_from(
        "https://www.definebabe.com/models/lw32/Miley-Miles") == PERFORMER_URL
    assert definebabe.performer_url_from(
        "/models/lw32/Miley-Miles/") == PERFORMER_URL


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = definebabe.parse_scene_list(SEARCH_HTML)
    assert definebabe.pick_best_scene(
        scenes, "Naughty blonde girl Miley Miles gets fucked") is scenes[0]
    assert definebabe.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        definebabe, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        definebabe, "fetch_scene", lambda url: {"title": "Full", "url": url})
    assert definebabe.scene_for_title(
        "Naughty blonde girl Miley Miles gets fucked") == {
            "title": "Full", "url": SCENE_URL}


def test_search_scenes_and_performers(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        return SEARCH_HTML

    monkeypatch.setattr(definebabe, "http_text", fake_http)

    scenes = definebabe.search_scenes("Miley Miles", limit=1)
    assert len(scenes) == 1
    assert "search/?q=Miley+Miles" in seen[0]

    performers = definebabe.search_performers("Miley Miles")
    assert performers[0] == {
        "name": "Miley Miles",
        "url": PERFORMER_URL,
        "image": "https://s3.definebabe.com/t/ps/1/83/1021358_ball.webp",
    }


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(definebabe, "http_text", lambda *a, **k: SCENE_HTML)

    scene = definebabe.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"].startswith("Naughty blonde girl")
    assert scene["duration"] == 2694


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    calls = []

    def fake_scene_for_title(title):
        calls.append(title)
        return {"title": title}

    monkeypatch.setattr(definebabe, "scene_for_title", fake_scene_for_title)

    scene = definebabe.stash_action("sceneByFragment", {
        "files": [{
            "path": "/media/Naughty Scene - DefineBabe.com - XXX Videos.mp4",
        }],
    })

    assert scene == {"title": "Naughty Scene"}
    assert calls == ["Naughty Scene"]


def test_stash_scene_by_query_fragment_prefers_url(monkeypatch):
    monkeypatch.setattr(definebabe, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        definebabe, "scene_for_title",
        lambda title: pytest.fail("title search used"))

    scene = definebabe.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL})
    assert scene["url"] == SCENE_URL


def test_stash_performer_by_url_and_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "/search/" in url else PERFORMER_HTML

    monkeypatch.setattr(definebabe, "http_text", fake_http)

    performer = definebabe.stash_action(
        "performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Miley Miles"
    assert performer["country"] == "US"

    performers = definebabe.stash_action(
        "performerByName", {"name": "Miley Miles"})
    assert performers[0]["name"] == "Miley Miles"


def test_stash_performer_by_fragment(monkeypatch):
    monkeypatch.setattr(definebabe, "http_text", lambda *a, **k: PERFORMER_HTML)
    monkeypatch.setattr(definebabe, "search_performers", lambda name, limit=10: [{
        "name": "Miley Miles", "url": PERFORMER_URL,
    }])

    performer = definebabe.stash_action(
        "performerByFragment", {"name": "Miley Miles"})
    assert performer["name"] == "Miley Miles"

    performer = definebabe.stash_action(
        "performerByFragment", {"url": PERFORMER_URL})
    assert performer["url"] == PERFORMER_URL


def test_stash_unknown_action_raises():
    with pytest.raises(definebabe.ScraperError):
        definebabe.stash_action("somethingElse", {})


def test_stash_cli_reads_json(monkeypatch, capsys):
    monkeypatch.setattr(definebabe, "http_text", lambda *a, **k: SCENE_HTML)

    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert definebabe.main(["--stash", "sceneByURL"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["title"].startswith("Naughty blonde girl")


# ---------------------------------------------------------------------------
# Pure YAML tests (no PyYAML dependency)
# ---------------------------------------------------------------------------


YAML_TEXT = (ROOT / "definebabe.yml").read_text(encoding="utf-8")


def test_yaml_declares_expected_actions_and_urls():
    assert "sceneByURL:" in YAML_TEXT
    assert "sceneByName:" in YAML_TEXT
    assert "sceneByFragment:" in YAML_TEXT
    assert "sceneByQueryFragment:" in YAML_TEXT
    assert "performerByURL:" in YAML_TEXT
    assert "performerByName:" in YAML_TEXT
    assert "definebabe.com/video/" in YAML_TEXT
    assert "definebabe.com/models/" in YAML_TEXT
    assert "xPathScrapers:" in YAML_TEXT


def test_yaml_scene_selectors_are_present():
    for selector in (
        '//meta[@property="og:title"]/@content',
        '//meta[@property="og:image"]/@content',
        '//link[@rel="canonical"]/@href',
        '//li[.//b[contains(., "Paysite")]]/a[contains(@href, "/reviews/")]',
        '//li[.//b[contains(., "Pornstars")]]/a[contains(@href, "/models/")]',
        '//li[.//b[contains(., "Tags")]]/a[contains(@href, "/view/")]',
    ):
        assert selector in YAML_TEXT

    # Stash's YAML scene object does not support a Duration field; the optional
    # script scraper is the one that adds it.
    scene_block = YAML_TEXT.split("  sceneScraper:", 1)[1].split(
        "  sceneSearch:", 1)[0]
    assert "Duration:" not in scene_block


def test_yaml_filename_regexes_clean_downloader_noise():
    block = YAML_TEXT.split("queryURLReplace:", 1)[1].split(
        "  scraper: sceneFirst", 1)[0]
    pairs = re.findall(r"- regex: '([^']*)'\n\s+with: '([^']*)'", block)
    assert pairs

    value = "Naughty Scene - DefineBabe.com - XXX Videos.mp4"
    for pattern, replacement in pairs:
        value = re.sub(pattern, replacement, value)

    assert value == "Naughty%20Scene"

    # The placeholder must not remain in the built URL.
    assert "{filename}" in YAML_TEXT.split("      - regex:", 1)[0]


def test_script_alternative_is_clearly_marked():
    script_yaml = (ROOT / "definebabe-script.yml").read_text(encoding="utf-8")
    assert "Install only one" in script_yaml
    assert "definebabe_scraper.py" in script_yaml
    assert "performerByFragment:" in script_yaml
