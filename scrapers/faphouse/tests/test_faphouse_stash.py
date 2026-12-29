import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "faphouse_scraper.py"
SPEC = importlib.util.spec_from_file_location("faphouse_scraper", SCRAPER)
faphouse = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(faphouse)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
PERFORMERS_HTML = (FIXTURES / "performers.html").read_text(encoding="utf-8")

SCENE_URL = "https://faphouse.com/videos/wrong-cum-stepsister-jWz804"
ID_ONLY_URL = "https://faphouse.com/videos/GqWNMY"
FHCHANNEL_URL = "https://fhchannel.com/videos/wrong-cum-stepsister-jWz804"
PERFORMER_URL = "https://faphouse.com/pornstars/brianna-beach"


def test_parse_scene():
    scene = faphouse.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-09-23"
    assert scene["duration"] == 1595
    assert scene["image"].startswith("https://ic-nss.flixcdn.com/")
    assert scene["studio"] == {
        "name": "Xev Bellringer",
        "url": "https://faphouse.com/models/xev-bellringer",
    }
    assert scene["performers"] == [{
        "name": "Xev Bellringer",
        "url": "https://faphouse.com/models/xev-bellringer",
    }]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert {"Babe", "Cumshot", "Creampie", "POV", "Taboo"} <= tag_names
    assert scene["details"].startswith("Your stepsister deserved")


def test_parse_scene_accepts_fhchannel_input_but_keeps_canonical_url():
    scene = faphouse.parse_scene(SCENE_HTML, FHCHANNEL_URL)

    assert scene["url"] == SCENE_URL
    assert scene["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")


def test_fetch_scene_requests_the_given_domain(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(faphouse, "http_text", fake_http)

    scene = faphouse.fetch_scene(FHCHANNEL_URL)

    assert requested == [FHCHANNEL_URL]
    assert scene["url"] == SCENE_URL


def test_fetch_scene_accepts_id_only_url(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(faphouse, "http_text", fake_http)

    scene = faphouse.fetch_scene(ID_ONLY_URL)

    assert requested == [ID_ONLY_URL]
    assert scene["tags"]


def test_parse_scene_id_only_canonical_url_keeps_tags():
    markup = """
    <html><head>
      <link rel="canonical" href="https://faphouse.com/videos/GqWNMY">
    </head><body>
      <h1>Surprise her with a double fuck</h1>
      <div class="video-info-details__categories related-tags-container">
        <a class="vid-c" href="/c/amateur/videos">Amateur</a>
        <a class="vid-c" href="/c/teen/videos">Teen (18+)</a>
      </div>
    </body></html>
    """
    scene = faphouse.parse_scene(markup, ID_ONLY_URL)

    assert scene["url"] == ID_ONLY_URL
    assert scene["tags"] == [{"name": "Amateur"}, {"name": "Teen (18+)"}]


def test_extract_signed_trailer_url():
    trailer = faphouse._scene_trailer(SCENE_HTML)

    assert trailer is not None
    assert trailer.endswith("/jW/jWz804/trailer/720.mp4")
    assert "/jWz804/trailer/720.mp4" in trailer
    assert trailer.startswith("https://video-")


def test_extract_trailer_via_xhcdn_form():
    markup = (
        '<link href="https://video-pr.xhcdn.com/key=abc+def,end=1/data=1/'
        'jW/jWz804/trailer/1080.mp4" rel="preload" as="fetch">')
    assert faphouse._scene_trailer(markup) == (
        "https://video-pr.xhcdn.com/key=abc+def,end=1/data=1/"
        "jW/jWz804/trailer/1080.mp4")


def test_parse_scene_html_fallback():
    markup = """
    <html><head>
      <meta property="og:title" content="Fallback Scene on FapHouse.com">
      <meta property="og:description" content="A fallback description.">
      <meta property="og:image" content="//ic-nss.flixcdn.com/fallback.jpg">
      <link rel="canonical" href="https://faphouse.com/videos/fallback-abc123">
    </head><body>
      <h1 class="video__title">Fallback Scene</h1>
      <span class="video-info-details__video-duration">26:35</span>
      <span class="video-publish-date">Published: 23.09.2026</span>
      <div class="video-info-details__studio">
        <a class="video-info-details__studio-link"
           href="/studios/fallback-studio">Fallback Studio</a>
      </div>
      <div class="video-info-details__categories related-tags-container">
        <a class="vid-c" href="/c/milf/videos">MILF</a>
        <a class="vid-c" href="/pornstars/jane-doe">Jane Doe</a>
      </div>
    </body></html>
    """
    scene = faphouse.parse_scene(
        markup, "https://faphouse.com/videos/fallback-abc123")

    assert scene["title"] == "Fallback Scene"
    assert scene["details"] == "A fallback description."
    assert scene["date"] == "2026-09-23"
    assert scene["duration"] == 1595
    assert scene["image"] == "https://ic-nss.flixcdn.com/fallback.jpg"
    assert scene["studio"] == {
        "name": "Fallback Studio",
        "url": "https://faphouse.com/studios/fallback-studio",
    }
    assert scene["performers"] == [{
        "name": "Jane Doe",
        "url": "https://faphouse.com/pornstars/jane-doe",
    }]
    assert scene["tags"] == [{"name": "MILF"}]


def test_parse_scene_without_title_raises():
    with pytest.raises(faphouse.ScraperError):
        faphouse.parse_scene("<html></html>", SCENE_URL)


def test_parse_scene_list():
    scenes = faphouse.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 4
    first = scenes[0]
    assert first["title"] == "Daydreaming About My Little Step"
    assert first["url"] == (
        "https://faphouse.com/videos/daydreaming-little-step-SM3k5U")
    assert first["duration"] == 1682
    assert first["image"].startswith("https://ic-nss.flixcdn.com/")
    assert first["studio"] == {
        "name": "Danny Dirt",
        "url": "https://faphouse.com/models/danny-dirt",
    }
    assert scenes[1]["title"] == (
        "Stay with Me - Arabella Rose - Family Therapy")
    assert scenes[2]["title"] == (
        "Don't Scream! Petite Stepsis Gets Creampie After Hot Sex")


@pytest.mark.parametrize("raw,expected", [
    ("Its Not Wrong - FapHouse.com.mp4", "Its Not Wrong"),
    ("Title (FHChannel) - XXX Videos.mp4", "Title"),
    ("Scene.Name.XXX.1080p.mp4", "Scene Name XXX 1080p"),
    ("Some Scene [FapHouse]", "Some Scene"),
    ("18videoz - Dania - Girlfriend-fucking contract.mp4",
     "Dania - Girlfriend-fucking contract"),
    ("[18videoz.com] Title", "Title"),
    ("Sell Your GF - Girlfriend-fucking contract",
     "Girlfriend-fucking contract"),
    ("Teeny Lovers - Scene", "Scene"),
])
def test_clean_title(raw, expected):
    assert faphouse.clean_title(raw) == expected


def test_parse_scene_studio_only_does_not_add_studio_as_performer():
    markup = """
    <html><head>
      <link rel="canonical" href="https://faphouse.com/videos/Girlfriend-8XQrOG">
      <script id="view-state-data" type="application/json">{
        "video": {
          "title": "Girlfriend-fucking contract",
          "studioName": "Sell Your GF",
          "studioUrl": "/studios/sell-your-girlfriend",
          "pornstarNames": ["Sell Your GF"],
          "duration": 1319
        }
      }</script>
    </head><body></body></html>
    """
    scene = faphouse.parse_scene(
        markup, "https://faphouse.com/videos/8XQrOG")

    assert scene["studio"] == {
        "name": "Sell Your GF",
        "url": "https://faphouse.com/studios/sell-your-girlfriend",
    }
    assert "performers" not in scene


def test_scene_for_title_falls_back_to_suffix_segments(monkeypatch):
    queries = []

    def fake_search(title, limit=20):
        queries.append(title)
        if title != "Girlfriend-fucking contract":
            return []
        return [{
            "title": "Girlfriend-fucking contract",
            "url": "https://faphouse.com/videos/8XQrOG",
        }]

    monkeypatch.setattr(faphouse, "search_scenes", fake_search)
    monkeypatch.setattr(
        faphouse, "fetch_scene", lambda url: {"title": "Full", "url": url})

    result = faphouse.scene_for_title(
        "18videoz - Dania - Girlfriend-fucking contract")

    assert result == {
        "title": "Full", "url": "https://faphouse.com/videos/8XQrOG"}
    assert queries == [
        "Dania - Girlfriend-fucking contract",
        "Girlfriend-fucking contract",
    ]


def test_pick_best_scene_and_scene_for_title(monkeypatch):
    scenes = faphouse.parse_scene_list(SEARCH_HTML)
    assert faphouse.pick_best_scene(
        scenes, "daydreaming about my little step") is scenes[0]
    assert faphouse.pick_best_scene([], "anything") is None

    monkeypatch.setattr(
        faphouse, "search_scenes", lambda title, limit=20: scenes)
    monkeypatch.setattr(
        faphouse, "fetch_scene",
        lambda url: {"title": "Full", "url": url})
    assert faphouse.scene_for_title("Daydreaming About My Little Step") == {
        "title": "Full", "url": scenes[0]["url"]}


def test_parse_performer():
    performer = faphouse.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Brianna Beach"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://ic-tt-nss.xhcdn.com/a/N2I3NjUwNzdmYmVhODFiM2QyYzU1OTAy"
        "YjBlZTViNWE/jpeg/000/007/946/avatar1.jpg.v1610547048")
    assert performer["aliases"] == (
        "Briana Beach, Brianna Beech, Mistress Brianna, Goddess Brianna, "
        "Ms Beach, BriannaBeach")
    assert performer["details"] == (
        "Full time step mom and lifesryle domme. Your favorite goddess")


def test_parse_performer_excludes_awards_from_details():
    markup = """
    <html><head>
      <meta property="og:image" content="https://example.com/avatar.jpg">
      <link rel="canonical" href="https://faphouse.com/models/someone">
    </head><body>
      <h1>Someone Porn Videos</h1>
      <div class="details-block__content">
        <p class="fh-studio-header__subtitles">Creator Pornstar</p>
        <p>Sensual roleplay extraordinaire</p>
        <p><b>Awards in creator video contests:</b><br>#1 Global video</p>
      </div>
    </details></body></html>
    """
    performer = faphouse.parse_performer(
        markup, "https://faphouse.com/models/someone")

    assert performer["details"] == "Sensual roleplay extraordinaire"


def test_parse_performer_uses_og_description_when_no_profile_text():
    markup = """
    <html><head>
      <meta property="og:description" content="Short tagline">
      <meta property="og:image" content="https://example.com/avatar.jpg">
      <link rel="canonical" href="https://faphouse.com/models/someone">
    </head><body><h1>Someone Porn Videos</h1></body></html>
    """
    performer = faphouse.parse_performer(
        markup, "https://faphouse.com/models/someone")

    assert performer["name"] == "Someone"
    assert performer["details"] == "Short tagline"
    assert performer["image"] == "https://example.com/avatar.jpg"


def test_parse_performer_list():
    entries = faphouse.parse_performer_list(PERFORMERS_HTML)

    assert entries == [{
        "name": "Xev Bellringer",
        "url": "https://faphouse.com/models/xev-bellringer",
        "image": (
            "https://ic-tt-nss.xhcdn.com/a/ZmNhMjVmODU2NjliNDg5ZTVjNjZj"
            "ZWEwMjBjYjIzM2U/jpeg/000/035/458/avatar2.jpg.v1563198109"),
    }, {
        "name": "Xevan",
        "url": "https://faphouse.com/models/xevan",
        "image": (
            "https://ic-tt-nss.xhcdn.com/a/NTZjMWVjZGFkMTQ2YjNlYTczZDMy"
            "YzdlMDcwOTUyMmE/jpeg/000/418/853/avatar2.jpg.v1792158560"),
    }]


def test_scene_url_helpers():
    assert faphouse.scene_url_from(SCENE_URL) == SCENE_URL
    assert faphouse.scene_url_from(FHCHANNEL_URL) == FHCHANNEL_URL
    assert faphouse.scene_url_from(
        "https://www.faphouse.com/videos/wrong-cum-stepsister-jWz804/") == (
            SCENE_URL)
    assert faphouse.scene_url_from(
        "/videos/wrong-cum-stepsister-jWz804") == SCENE_URL
    assert faphouse.scene_url_from(ID_ONLY_URL) == ID_ONLY_URL
    assert faphouse.scene_url_from("/videos/GqWNMY") == ID_ONLY_URL
    assert faphouse.scene_url_from(
        "https://fhchannel.com/videos/GqWNMY/") == (
            "https://fhchannel.com/videos/GqWNMY")
    assert faphouse.video_id_from(SCENE_URL) == "jWz804"
    assert faphouse.video_id_from("jWz804") == "jWz804"
    assert faphouse.video_id_from(ID_ONLY_URL) == "GqWNMY"
    assert faphouse.video_id_from(
        "https://fhchannel.com/videos/wrong-cum-stepsister-jWz804") == (
            "jWz804")
    assert faphouse.scene_url_from(
        "https://fhgte.com/videos/XiC11G") == (
            "https://fhchannel.com/videos/XiC11G")
    assert faphouse.is_site_url("https://fhgte.com/videos/XiC11G")

    with pytest.raises(faphouse.ScraperError):
        faphouse.scene_url_from("https://example.com/videos/x-abc123")


def test_performer_url_helpers():
    assert faphouse.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert faphouse.performer_url_from(
        "https://fhchannel.com/pornstars/brianna-beach") == (
            "https://fhchannel.com/pornstars/brianna-beach")
    assert faphouse.performer_url_from(
        "https://faphouse.com/models/xev-bellringer") == (
            "https://faphouse.com/models/xev-bellringer")
    assert faphouse.performer_url_from("Brianna Beach") == (
        "https://faphouse.com/pornstars/brianna-beach")
    assert faphouse.is_site_url(SCENE_URL)
    assert faphouse.is_site_url(FHCHANNEL_URL)
    assert not faphouse.is_site_url("https://example.com/videos/x-abc123")


def test_search_scenes(monkeypatch):
    seen = {}

    def fake_http(url, *args, **kwargs):
        seen["url"] = url
        return SEARCH_HTML

    monkeypatch.setattr(faphouse, "http_text", fake_http)

    results = faphouse.search_scenes("Daydreaming About My Little Step", limit=2)

    assert len(results) == 2
    assert results[0]["title"] == "Daydreaming About My Little Step"
    assert seen["url"] == (
        "https://faphouse.com/search/videos?"
        "q=Daydreaming+About+My+Little+Step")


def test_search_scenes_falls_back_to_fhchannel(monkeypatch):
    seen = []

    def fake_http(url, *args, **kwargs):
        seen.append(url)
        if "faphouse.com" in url:
            raise faphouse.ScraperError("blocked")
        return SEARCH_HTML

    monkeypatch.setattr(faphouse, "http_text", fake_http)

    results = faphouse.search_scenes("stepsister", limit=1)

    assert results
    assert len(seen) == 2
    assert seen[0].startswith("https://faphouse.com/")
    assert seen[1].startswith("https://fhchannel.com/")


def test_search_performers(monkeypatch):
    seen = {}

    def fake_http(url, *args, **kwargs):
        seen["url"] = url
        return PERFORMERS_HTML

    monkeypatch.setattr(faphouse, "http_text", fake_http)

    results = faphouse.search_performers("xev", limit=1)

    assert results == [{
        "name": "Xev Bellringer",
        "url": "https://faphouse.com/models/xev-bellringer",
        "image": (
            "https://ic-tt-nss.xhcdn.com/a/ZmNhMjVmODU2NjliNDg5ZTVjNjZj"
            "ZWEwMjBjYjIzM2U/jpeg/000/035/458/avatar2.jpg.v1563198109"),
    }]
    assert seen["url"] == "https://faphouse.com/pornstars?q=xev"


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: SCENE_HTML)

    scene = faphouse.stash_action("sceneByURL", {"url": FHCHANNEL_URL})

    assert scene["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")
    assert scene["url"] == SCENE_URL
    assert scene["performers"][0]["name"] == "Xev Bellringer"


def test_stash_scene_by_id_only_url_returns_tags(monkeypatch):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: SCENE_HTML)

    scene = faphouse.stash_action("sceneByURL", {"url": ID_ONLY_URL})

    assert scene["url"] == SCENE_URL
    assert {"Babe", "POV"} <= {tag["name"] for tag in scene["tags"]}


def test_stash_scene_by_fragment_uses_file_path(monkeypatch):
    calls = []

    def fake_scene_for_title(title):
        calls.append(title)
        return {"title": title}

    monkeypatch.setattr(faphouse, "scene_for_title", fake_scene_for_title)

    scene = faphouse.stash_action("sceneByFragment", {
        "files": [{
            "path": ("/media/Its Not Wrong - "
                     "FapHouse.com.mp4"),
        }],
    })

    assert scene == {"title": "Its Not Wrong"}
    assert calls == ["Its Not Wrong"]


def test_stash_scene_by_fragment_prefers_scene_url(monkeypatch):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        faphouse, "scene_for_title",
        lambda title: pytest.fail("title search used"))

    scene = faphouse.stash_action("sceneByFragment", {"url": SCENE_URL})
    assert scene["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: SEARCH_HTML)

    scenes = faphouse.stash_action(
        "sceneByName", {"name": "Daydreaming About My Little Step"})

    assert scenes[0]["title"] == "Daydreaming About My Little Step"
    assert scenes[0]["url"] == (
        "https://faphouse.com/videos/daydreaming-little-step-SM3k5U")


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: PERFORMER_HTML)

    performer = faphouse.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Brianna Beach"
    assert performer["aliases"].startswith("Briana Beach")


def test_stash_performer_by_name_and_fragment(monkeypatch):
    monkeypatch.setattr(
        faphouse, "search_performers", lambda name, limit=10: [{
            "name": "Brianna Beach",
            "url": PERFORMER_URL,
        }])
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: PERFORMER_HTML)

    results = faphouse.stash_action(
        "performerByName", {"name": "Brianna Beach"})
    assert results[0]["name"] == "Brianna Beach"

    performer = faphouse.stash_action(
        "performerByFragment", {"name": "Brianna Beach"})
    assert performer["name"] == "Brianna Beach"

    performer = faphouse.stash_action(
        "performerByFragment", {"url": PERFORMER_URL})
    assert performer["url"] == PERFORMER_URL


def test_stash_unknown_action_raises():
    with pytest.raises(faphouse.ScraperError):
        faphouse.stash_action("somethingElse", {})


def test_stash_cli_reads_json(monkeypatch, capsys):
    monkeypatch.setattr(faphouse, "http_text", lambda *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert faphouse.main(["--stash", "sceneByURL"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")


def test_proxy_normalization():
    assert faphouse._normalize_proxy("socks5://127.0.0.1:1080") == (
        "socks5h://127.0.0.1:1080")
    assert faphouse._normalize_proxy("socks4://127.0.0.1:1080") == (
        "socks4a://127.0.0.1:1080")
    assert faphouse._normalize_proxy("http://127.0.0.1:8080") == (
        "http://127.0.0.1:8080")


def test_curl_fallback_uses_proxy(monkeypatch):
    captured = {}

    class Result:
        returncode = 0
        stdout = "body"
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Result()

    monkeypatch.setattr(faphouse.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(faphouse.subprocess, "run", fake_run)

    body = faphouse._curl_text(
        SCENE_URL,
        proxy="socks5h://127.0.0.1:1080",
        headers={"Referer": "https://faphouse.com/"})

    assert body == "body"
    assert "--proxy" in captured["cmd"]
    assert "socks5h://127.0.0.1:1080" in captured["cmd"]
    assert "Referer: https://faphouse.com/" in captured["cmd"]


def test_manifest_and_yaml():
    package = Path(__file__).parents[1]
    manifest = (package / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["faphouse.yml", "faphouse_scraper.py"]

    digest = hashlib.sha256()
    for name in files:
        digest.update((package / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest
    assert re.search(r'^date: "\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"$',
                     manifest, re.M)

    yaml_text = (package / "faphouse.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByQueryFragment", "sceneByName",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert f"{action}:" in yaml_text
    assert "faphouse.com/videos/" in yaml_text
    assert "fhchannel.com/videos/" in yaml_text
    assert "faphouse.com/pornstars/" in yaml_text
    assert "faphouse.com/models/" in yaml_text
    assert "fhchannel.com/pornstars/" in yaml_text
    assert "fhchannel.com/models/" in yaml_text
    assert "faphouse_scraper.py" in yaml_text
