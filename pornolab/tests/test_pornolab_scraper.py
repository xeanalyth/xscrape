import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pornolab_scraper as pl  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornolab.net/forum/viewtopic.php?t=1467640"
GROUP_URL = "https://pornolab.net/forum/viewtopic.php?t=3167154"


def scene_markup():
    return (FIXTURES / "scene.html").read_text(encoding="cp1251")


def group_markup():
    return (FIXTURES / "group.html").read_text(encoding="cp1251")


def test_scene_fields_parse():
    scene = pl.parse_scene(scene_markup(), SCENE_URL)

    assert scene["title"] == "Dogging Diaries 3"
    assert scene["date"] == "2005-01-01"
    assert scene["duration"] == 6131
    assert scene["studio"] == {"name": "Hot Rod"}
    assert scene["director"] == "Rob Stone"
    assert scene["image"].startswith("http://i38.fastpic.org/")
    assert scene["urls"] == [SCENE_URL]
    assert scene["details"].startswith("Jayne is a dirty Scouse slut")


def test_scene_tags_use_shared_normaliser():
    scene = pl.parse_scene(scene_markup(), SCENE_URL)

    assert [tag["name"] for tag in scene["tags"]] == [
        "Anal", "Facial", "DP", "CumSwap", "Swallow", "Creampie",
    ]


def test_performers_split_on_bracketed_attributes():
    scene = pl.parse_scene(scene_markup(), SCENE_URL)

    names = [performer["name"] for performer in scene["performers"]]
    assert names == [
        "Angel Long", "Janca", "Jane Berry", "Keira Farrell", "Lymara",
    ]
    aliases = {p["name"]: p.get("aliases") for p in scene["performers"]}
    assert aliases["Keira Farrell"] == "Keira"
    assert aliases["Angel Long"] is None


def test_group_fields_parse():
    group = pl.parse_group(group_markup(), GROUP_URL)

    assert group["name"] == "Tushy Raw"
    assert group["date"] == "2019-01-01"
    assert group["duration"] == "10293"
    assert group["studio"] == {"name": "Tushy Raw"}
    assert group["front_image"].startswith("https://images2.imgbox.com/")
    assert "performers" not in group


def test_non_release_page_returns_empty_fragment():
    markup = "<html><body><div class='post-user-message'></div></body></html>"

    assert pl.parse_scene(markup, SCENE_URL) == {}
    assert pl.parse_group(markup, GROUP_URL) == {}


def test_fragment_without_topic_url_returns_empty(monkeypatch):
    def fail(_url):
        raise AssertionError("no fetch expected without a topic URL")

    monkeypatch.setattr(pl, "fetch_page", fail)

    assert pl.scene_fragment({"title": "Dogging Diaries 3"}) == {}
    assert pl.group_fragment({"name": "Tushy Raw"}) == {}


def test_stash_scene_fragment_uses_payload_url(monkeypatch):
    monkeypatch.setattr(pl, "fetch_page", lambda url: scene_markup())

    result = pl.stash_action(
        "sceneByQueryFragment", {"urls": ["https://example.com/other", SCENE_URL]})

    assert result["title"] == "Dogging Diaries 3"
    assert result["urls"] == [SCENE_URL]


def test_stash_output_renames_deprecated_url_key():
    payload = {"url": SCENE_URL}

    result = pl._stash_result(pl.parse_scene(scene_markup(), SCENE_URL))

    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert pl._stash_result(payload) == {"urls": [SCENE_URL]}


def test_stash_scene_by_url_reads_stdin(monkeypatch):
    monkeypatch.setattr(pl, "fetch_page", lambda url: scene_markup())
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert pl._stash("sceneByURL") == 0

    result = json.loads(out.getvalue())
    assert result["title"] == "Dogging Diaries 3"
    assert result["urls"] == [SCENE_URL]


def test_stash_miss_prints_empty_object(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "unknown"}'))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert pl._stash("sceneByQueryFragment") == 0

    assert out.getvalue().strip() == "{}"


def test_topic_url_rejects_non_pornolab_urls():
    assert pl._topic_url("https://example.com/video/1") is None
    assert pl._topic_url(SCENE_URL) == SCENE_URL
