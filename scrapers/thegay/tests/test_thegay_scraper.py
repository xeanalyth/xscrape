import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import thegay_scraper as tg  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://thegay.com/videos/590301/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet/"
)
MODEL_URL = "https://thegay.com/models/kurt-lockwood/"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in tg.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tg, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert tg._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert tg._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("THEGAY_PROXY", "socks5://user:pass@proxy:1080")
    assert tg._proxy() == "socks5h://user:pass@proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(tg, "_proxy_override", "socks4://cli:1080")
    assert tg._proxy() == "socks4a://cli:1080"


def test_no_proxy_bypasses_configured_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy:8080")
    monkeypatch.setattr(
        tg.urllib.request, "proxy_bypass", lambda host: host == "thegay.com"
    )
    monkeypatch.setattr(
        tg, "_urllib_text", lambda url, proxy: json.dumps({"proxy": proxy})
    )

    assert tg.http_json("https://thegay.com/api/json/video/x.json") == {
        "proxy": None
    }


def test_explicit_proxy_ignores_no_proxy(monkeypatch):
    monkeypatch.setattr(tg, "_proxy_override", "http://cli:1080")
    monkeypatch.setattr(tg.urllib.request, "proxy_bypass", lambda host: True)
    monkeypatch.setattr(tg.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(
        tg, "_curl_text", lambda url, proxy: json.dumps({"proxy": proxy})
    )

    assert tg.http_json("https://thegay.com/api/json/video/x.json") == {
        "proxy": "http://cli:1080"
    }


def test_video_id_from_url_forms():
    assert tg.video_id_from(SCENE_URL) == "590301"
    assert tg.video_id_from("https://www.thegay.com/videos/590301/") == "590301"
    assert tg.video_id_from("https://thegay.com/embed/590301") == "590301"
    assert tg.video_id_from("https://thegay.tube/videos/590301/slug/") == "590301"
    assert tg.video_id_from("https://thegay.cc/videos/590301/slug/") == "590301"
    assert tg.video_id_from("590301") == "590301"


def test_video_id_from_invalid_value():
    with pytest.raises(tg.ScraperError):
        tg.video_id_from("https://example.com/not-a-video")


def test_host_check_and_base():
    assert tg.is_thegay_url(SCENE_URL)
    assert tg.is_thegay_url("https://www.thegay.com/videos/590301/slug/")
    assert tg.is_thegay_url("https://thegay.tube/videos/590301/slug/")
    assert tg.is_thegay_url("https://thegay.cc/embed/590301")
    assert not tg.is_thegay_url("https://example.com/videos/590301/slug/")
    assert tg._base_from("https://www.thegay.com/videos/1/") == (
        "https://thegay.com")
    assert tg._base_from("https://thegay.tube/videos/1/") == (
        "https://thegay.tube")
    assert tg._base_from("https://thegay.cc/videos/1/") == (
        "https://thegay.cc")


def test_video_api_url():
    assert tg._video_api_url("590301") == (
        "https://thegay.com/api/json/video/86400/0/590000/590301.json")
    assert tg._video_api_url(
        "590301", base="https://thegay.tube") == (
        "https://thegay.tube/api/json/video/86400/0/590000/590301.json")


def test_scene_fragment_from_video():
    video = load("video.json")["video"]
    fragment = tg.parse_video(video, SCENE_URL)

    assert fragment["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")
    assert fragment["code"] == "590301"
    assert fragment["date"] == "2019-11-11"
    assert fragment["url"] == SCENE_URL
    assert fragment["duration"] == 340
    assert fragment["image"] == (
        "https://tn.thegay.com/contents/videos_screenshots/"
        "590000/590301/preview.jpg"
    )
    # The placeholder FULL VIDEO channel is not a real studio.
    assert "studio" not in fragment
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert tag_names == [
        "College", "Big Cock", "Blowjob", "Deepthroat", "Group Sex"
    ]


def test_scene_fragment_preserves_mirror_host():
    video = load("video.json")["video"]
    fragment = tg.parse_video(
        video,
        "https://thegay.tube/videos/590301/"
        "bisexual-orgy-with-victoria-pure-and-nicole-sweet/",
    )
    assert fragment["url"].startswith("https://thegay.tube/videos/590301/")


def test_scene_fragment_models_and_tags():
    video = dict(load("video.json")["video"])
    video["models"] = {
        "1": {"title": "Victoria Pure", "dir": "victoria-pure"},
        "2": {"title": "Nicole Sweet", "dir": "nicole-sweet"},
    }
    video["tags"] = {"5": {"title": "HD", "dir": "hd"}}
    video["content_source_name"] = "BelAmi"
    fragment = tg.parse_video(video, SCENE_URL)

    assert fragment["performers"] == [
        {"name": "Victoria Pure"},
        {"name": "Nicole Sweet"},
    ]
    assert {"name": "HD"} in fragment["tags"]
    assert fragment["studio"] == {"name": "BelAmi"}


def test_parse_scene_list_from_search_fixture():
    scenes = tg.parse_scene_list(load("search.json"))
    assert len(scenes) == 2
    first = scenes[0]
    assert first["url"] == SCENE_URL
    assert first["duration"] == 340
    assert first["date"] == "2019-11-11"
    assert [tag["name"] for tag in first["tags"]] == [
        "College", "Big Cock", "Blowjob", "Deepthroat", "Group Sex"
    ]

    second = scenes[1]
    assert {"name": "Owen Powers"} in second["performers"]
    assert {"name": "Toby Springs"} in second["performers"]
    tag_names = [tag["name"] for tag in second["tags"]]
    assert "Bisexual" in tag_names
    assert "Group Orgy" in tag_names


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Bisexual orgy with Victoria Pure and Nicole Sweet - "
            "TheGay.com - XXX Videos",
            "Bisexual orgy with Victoria Pure and Nicole Sweet",
        ),
        (
            "TheGay.com - Bisexual orgy with Victoria Pure",
            "Bisexual orgy with Victoria Pure",
        ),
        (
            "Bisexual orgy (TheGay com)",
            "Bisexual orgy",
        ),
        (
            "Bisexual orgy [TheGay]",
            "Bisexual orgy",
        ),
        (
            "Bisexual orgy TheGay.tube.mp4",
            "Bisexual orgy",
        ),
        ("TheGayzed Up", "TheGayzed Up"),
    ],
)
def test_clean_title_strips_site_noise(raw, expected):
    assert tg.clean_title(raw) == expected


def test_title_search_cleans_noise_before_searching(monkeypatch):
    video = load("video.json")["video"]
    seen = {}

    def fake_search(title, limit=20):
        seen["title"] = title
        return [video]

    monkeypatch.setattr(tg, "search_scenes", fake_search)
    monkeypatch.setattr(tg, "fetch_scene", lambda url: tg.parse_video(video, url))

    tg.scene_for_title(
        "Bisexual orgy with Victoria Pure and Nicole Sweet - "
        "TheGay.com - XXX Videos.mp4"
    )

    assert seen["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")


def test_model_api_url_and_performer():
    assert tg._model_api_url("kurt-lockwood") == (
        "https://thegay.com/api/json/model/86400/ku/kurt-lockwood.json")
    model = load("model.json")["model"]
    assert tg.MODEL_PATH_RE.search("/models/kurt-lockwood/").group(1) == (
        "kurt-lockwood")

    performer = tg._without_empty({
        "name": tg._clean_text(model.get("title")),
        "urls": ["https://thegay.com/models/kurt-lockwood/"],
        "birthdate": tg._birthdate(model.get("birth_date")),
        "country": (str(model.get("country") or "").strip().upper()),
        "height": tg._clean_text(model.get("height")) or None,
    })
    assert performer["name"] == "Kurt Lockwood"
    assert performer["birthdate"] == "1970-06-04"
    assert performer["country"] == "US"
    assert performer["height"] == "177"


def test_stash_scene_by_url_rejects_other_hosts(monkeypatch):
    monkeypatch.setattr(
        tg, "fetch_scene",
        lambda url: (_ for _ in ()).throw(AssertionError("should not fetch")),
    )
    assert tg.stash_action(
        "sceneByURL", {"url": "https://example.com/videos/590301/slug/"}
    ) == {}


def test_manifest_metadata_and_hash():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: thegay$", manifest, re.M)
    assert re.search(r'^name: "TheGay \(XS\)"$', manifest, re.M)
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["thegay.yml", "thegay_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_yml_and_readme_wiring():
    yml = (ROOT / "thegay.yml").read_text(encoding="utf-8")
    for action in (
        "sceneByURL", "sceneByName", "sceneByFragment",
        "sceneByQueryFragment", "performerByURL", "performerByName",
        "performerByFragment",
    ):
        assert action in yml
    assert "thegay.com/videos/" in yml
    assert "thegay.com/models/" in yml
    assert "../_xscrape_shared/search_images_scraper.py" in yml
