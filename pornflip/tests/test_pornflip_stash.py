import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornflip_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornflip_scraper", SCRAPER)
pornflip = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pornflip)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
PORNSTARS_HTML = (FIXTURES / "pornstars.html").read_text(encoding="utf-8")
SUGGEST_JSON = json.loads(
    (FIXTURES / "suggest_chanel.json").read_text(encoding="utf-8"))

VIDEO_URL = (
    "https://www.pornflip.com/MsxN9dglcSs/pc/"
    "brazzers-she-likes-a-big-load-with-lucy-foxx-money-birdette-"
    "ethan-seeks"
)
PERFORMER_URL = "https://www.pornflip.com/pornstar/Chanel-Preston"


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in pornflip.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(pornflip, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert pornflip._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert pornflip._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("PORNFLIP_PROXY", "socks5h://user:pass@proxy:1080")
    assert pornflip._proxy() == "socks5h://user:pass@proxy:1080"


def test_socks_proxy_normalization(monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "socks5://proxy:1080")
    assert pornflip._proxy() == "socks5h://proxy:1080"

    monkeypatch.setenv("ALL_PROXY", "socks4://proxy:1080")
    assert pornflip._proxy() == "socks4a://proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(pornflip, "_proxy_override", "socks5://cli:1080")
    assert pornflip._proxy() == "socks5h://cli:1080"


def test_video_id_and_url_helpers():
    assert pornflip.video_id_from(VIDEO_URL) == "MsxN9dglcSs"
    assert pornflip.video_id_from(
        "https://www.pornflip.com/47Z1KrGKJmS/"
        "two-young-damsels-smooching-and-sharing-his-large-dick"
    ) == "47Z1KrGKJmS"
    assert pornflip.video_id_from(
        "https://www.pornflip.com/v/47Z1KrGKJmS") == "47Z1KrGKJmS"
    assert pornflip.video_id_from(
        "https://www.pornflip.com/sv/47Z1KrGKJmS") == "47Z1KrGKJmS"
    assert pornflip.video_id_from(
        "https://www.pornflip.com/embed/47Z1KrGKJmS") == "47Z1KrGKJmS"
    assert pornflip.video_id_from("47Z1KrGKJmS") == "47Z1KrGKJmS"
    assert pornflip.video_id_from(PERFORMER_URL) is None
    assert pornflip.video_url_from("47Z1KrGKJmS") == (
        "https://www.pornflip.com/v/47Z1KrGKJmS")


def test_video_id_invalid_value():
    with pytest.raises(pornflip.ScraperError):
        pornflip.video_url_from("https://example.com/not-a-video")


def test_performer_url_from():
    assert pornflip.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert pornflip.performer_url_from("/pornstar/Chanel-Preston") == (
        PERFORMER_URL)
    assert pornflip.performer_url_from("Chanel Preston") == (
        "https://www.pornflip.com/pornstar/chanel-preston")


def test_parse_scene():
    scene = pornflip.parse_scene(VIDEO_HTML, VIDEO_URL)

    assert scene["title"] == (
        "Brazzers - She Likes A Big Load With Lucy Foxx, "
        "Money Birdette, Ethan Seeks")
    assert scene["url"] == VIDEO_URL
    assert scene["date"] == "2025-03-25"
    assert scene["image"] == "https://cdn-img1.pornflip.com/vid/7/1262837.jpg"
    assert scene["duration"] == 456
    assert "Money\u2019s man" in scene["details"]
    assert scene["studio"] == {
        "name": "Brazzers",
        "url": "https://www.pornflip.com/Brazzers",
    }
    assert scene["performers"] == [
        {
            "name": "Ethan Seeks",
            "url": "https://www.pornflip.com/pornstar/Ethan-Seeks",
        },
        {
            "name": "Money Birdette",
            "url": "https://www.pornflip.com/pornstar/Money-Birdette",
        },
    ]
    assert scene["tags"] == [
        {"name": "Deepthroat"},
        {"name": "POV Blowjob"},
        {"name": "Cheating"},
        {"name": "blowjob"},
        {"name": "brazzers"},
        {"name": "hd porn"},
        {"name": "brazzersexxtra"},
        {"name": "1080p porn"},
    ]


def test_parse_scene_list():
    scenes = pornflip.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 21
    first = scenes[0]
    assert first["title"] == (
        "Brazzers - A Tight Squeeze! The Best Of DPs With Bridgette B, "
        "Abella Danger, Alexis Fawx, Chanel Preston, Ivy Lebelle, Seth Gamb")
    assert first["url"] == (
        "https://www.pornflip.com/4FDtLM86a8m/pc/"
        "brazzers-a-tight-squeeze-the-best-of-dps-with-bridgette-b-abella-"
        "danger-alexis-fawx-chanel-preston-ivy-lebelle-seth-gamb")
    assert first["image"] == (
        "https://cdn-img1.pornflip.com/vid/9/1511319_m.jpg")
    assert first["duration"] == 476
    assert first["date"] == "2026-11-18"
    assert first["studio"] == {
        "name": "Brazzers",
        "url": "https://www.pornflip.com/u/Brazzers",
    }


@pytest.mark.parametrize("value,expected", [
    (
        "Brazzers - She Likes A Big Load - PornFlip.com - XXX Videos",
        "Brazzers - She Likes A Big Load",
    ),
    ("Scene [PornFlip]", "Scene"),
    ("Scene - Free Porn Videos.mp4", "Scene"),
    ("Scene.Name.1080p.mp4", "Scene Name 1080p"),
])
def test_clean_title(value, expected):
    assert pornflip.clean_title(value) == expected


def test_pick_best_scene():
    scenes = pornflip.parse_scene_list(SEARCH_HTML)

    exact = pornflip.pick_best_scene(
        scenes,
        "Brazzers - A Tight Squeeze! The Best Of DPs With Bridgette B, "
        "Abella Danger, Alexis Fawx, Chanel Preston, Ivy Lebelle, Seth Gamb",
    )
    assert exact is scenes[0]

    prefix = pornflip.pick_best_scene(scenes, "Brazzers - A Tight Squeeze")
    assert prefix is scenes[0]

    assert pornflip.pick_best_scene([], "anything") is None


def test_parse_duration():
    assert pornflip._parse_duration("T7M36S") == 456
    assert pornflip._parse_duration("PT1H2M3S") == 3723
    assert pornflip._parse_duration("07:56") == 476
    assert pornflip._parse_duration("8 min") == 480
    assert pornflip._parse_duration("") is None


def test_parse_performer():
    performer = pornflip.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Chanel Preston"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://cdn-img1.pornflip.com/star/7/6/167_653bec9cb68ac8d1.jpg")


def test_search_performers_uses_suggest_json(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_json", lambda *args, **kwargs: SUGGEST_JSON)

    results = pornflip.search_performers("chanel preston")

    assert results[0] == {
        "name": "Chanel Preston",
        "url": PERFORMER_URL,
    }
    assert len(pornflip.search_performers("chanel")) == 3


def test_search_performers_falls_back_to_index(monkeypatch):
    monkeypatch.setattr(
        pornflip,
        "http_json",
        lambda *args, **kwargs: {"suggest": {"stars": {}}},
    )
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: PORNSTARS_HTML)

    results = pornflip.search_performers("chanel")

    assert results[0]["name"] == "Chanel Preston"
    assert results[0]["url"] == PERFORMER_URL


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: VIDEO_HTML)

    scene = pornflip.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"].startswith("Brazzers - She Likes A Big Load")
    assert scene["performers"][0]["name"] == "Ethan Seeks"


def test_stash_scene_by_fragment_uses_filename(monkeypatch):
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [{
            "title": (
                "Brazzers - She Likes A Big Load With Lucy Foxx, "
                "Money Birdette, Ethan Seeks"),
            "url": VIDEO_URL,
        }]

    monkeypatch.setattr(pornflip, "search_scenes", fake_search)
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: VIDEO_HTML)

    scene = pornflip.stash_action("sceneByFragment", {
        "files": [{
            "path": (
                "/data/media/Brazzers - She Likes A Big Load With Lucy Foxx, "
                "Money Birdette, Ethan Seeks - PornFlip.com - XXX Videos.mp4"
            ),
        }],
    })

    assert seen["title"] == (
        "Brazzers - She Likes A Big Load With Lucy Foxx, "
        "Money Birdette, Ethan Seeks")
    assert scene["title"].startswith("Brazzers - She Likes A Big Load")
    assert scene["url"] == VIDEO_URL


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: "<html></html>")

    assert pornflip.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    results = pornflip.stash_action(
        "sceneByName", {"name": "brazzers she likes a big load"})

    assert results[0]["title"].startswith("Brazzers - A Tight Squeeze")


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = pornflip.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Chanel Preston"


def test_stash_performer_by_fragment_name(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_json", lambda *args, **kwargs: SUGGEST_JSON)
    monkeypatch.setattr(
        pornflip, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = pornflip.stash_action(
        "performerByFragment", {"name": "Chanel Preston"})

    assert performer["name"] == "Chanel Preston"
    assert performer["url"] == PERFORMER_URL


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        pornflip, "http_json", lambda *args, **kwargs: SUGGEST_JSON)

    performers = pornflip.stash_action(
        "performerByName", {"name": "chanel preston"})

    assert performers == [{"name": "Chanel Preston", "url": PERFORMER_URL}]
