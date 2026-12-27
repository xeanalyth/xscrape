import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_sleazy", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.sleazyneasy.com/videos/3287196/"
    "18-yo-red-headed-pervy-nurse-treats-her-elderly-patient-"
    "with-her-mouth-and-ass/"
)
MODEL_URL = "https://www.sleazyneasy.com/pornstars/britni-kitten/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("sleazyneasy_scene.html"), SCENE_URL)
    assert scene["title"] == (
        "18-yo Red-headed Pervy Nurse treats her Elderly Patient "
        "with her Mouth and Ass")
    assert scene["date"] == "2026-10-23"
    assert scene["duration"] == 392
    assert scene["image"].endswith("/3287196/preview.jpg")
    assert "details" not in scene
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:3] == ["Anal", "Anime", "Big Cock"]
    assert "3D Anal" in tags


def test_parse_scene_uses_json_ld_description():
    html = fixture("sleazyneasy_scene.html").replace(
        '"description": "18-yo Red-headed Pervy Nurse treats her Elderly '
        'Patient with her Mouth and Ass"',
        '"description": "A unique scene blurb from the VideoObject block."',
        1,
    )
    scene = kvs.parse_scene(html, SCENE_URL)
    assert scene["details"] == (
        "A unique scene blurb from the VideoObject block.")


def test_parse_scene_removes_performer_name_from_tags():
    html = fixture("sleazyneasy_scene.html").replace(
        "video_tags: 'hentai, 3D Anal",
        "video_tags: 'Britni kitten, hentai, 3D Anal",
        1,
    ).replace(
        "video_models: ''",
        "video_models: 'Britni kitten'",
        1,
    )
    scene = kvs.parse_scene(html, SCENE_URL)
    assert [item["name"] for item in scene["performers"]] == ["Britni kitten"]
    assert "Britni kitten" not in [tag["name"] for tag in scene["tags"]]


def test_embed_image_targets_mjedge_hosts(monkeypatch):
    calls = []

    def fake_bytes(url, proxy=None):
        calls.append(url)
        return b"\xff\xd8\xffjpeg-data"

    monkeypatch.setattr(kvs, "http_bytes", fake_bytes)

    assert kvs.embed_image(
        "https://i.analdin.com/contents/videos_screenshots/1/2/preview.jpg"
    ) == "https://i.analdin.com/contents/videos_screenshots/1/2/preview.jpg"
    assert calls == []

    data = kvs.embed_image(
        "https://c8611bde84.mjedge.net/contents/videos_screenshots/1/2/preview.jpg")
    assert data.startswith("data:image/jpeg;base64,")
    assert calls == [
        "https://c8611bde84.mjedge.net/contents/videos_screenshots/1/2/preview.jpg"]


def test_fetch_scene_embeds_mjedge_image(monkeypatch):
    monkeypatch.setattr(
        kvs, "http_text", lambda url, proxy=None: fixture("sleazyneasy_scene.html"))
    monkeypatch.setattr(
        kvs, "http_bytes", lambda url, proxy=None: b"\xff\xd8\xffjpeg-data")

    scene = kvs.fetch_scene(SCENE_URL)

    assert scene["image"].startswith("data:image/jpeg;base64,")


def test_fetch_scene_drops_image_when_embed_fails(monkeypatch):
    monkeypatch.setattr(
        kvs, "http_text", lambda url, proxy=None: fixture("sleazyneasy_scene.html"))

    def blocked(url, proxy=None):
        raise kvs.ScraperError(f"HTTP 403 for {url}", status=403)

    monkeypatch.setattr(kvs, "http_bytes", blocked)

    scene = kvs.fetch_scene(SCENE_URL)

    assert "image" not in scene


def test_parse_performer():
    performer = kvs.parse_performer(
        fixture("sleazyneasy_model.html"), MODEL_URL)
    assert performer["name"] == "Britni kitten"
    assert performer["birthdate"] == "2002-03-17"
    assert performer["country"] == "US"
    assert performer["image"].startswith(
        "https://www.sleazyneasy.com/contents/models/")


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_sleazy_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.SleazyneasyIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture(
        "sleazyneasy_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "3287196"
    assert info["duration"] == 392
    assert info["upload_date"] == "20261023"
    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "1080p"]
