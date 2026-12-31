import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import eporner_scraper as ep  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    with open(FIXTURES / name, encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture(autouse=True)
def clean_proxy_env(monkeypatch):
    for name in ep.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ep, "_proxy_override", None)


def test_proxy_precedence(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://http-proxy:8080")
    assert ep._proxy() == "http://http-proxy:8080"

    monkeypatch.setenv("HTTPS_PROXY", "http://https-proxy:8443")
    assert ep._proxy() == "http://https-proxy:8443"

    monkeypatch.setenv("EPORNER_PROXY", "socks5://proxy:1080")
    assert ep._proxy() == "socks5h://proxy:1080"


def test_proxy_override_wins(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://env:8080")
    monkeypatch.setattr(ep, "_proxy_override", "socks5h://cli:1080")
    assert ep._proxy() == "socks5h://cli:1080"


def test_video_id_from_urls_and_ids():
    video_id = "hpv3subbya1"
    assert ep.video_id_from(video_id) == video_id
    assert ep.video_id_from(
        "https://www.eporner.com/video-hpv3subbya1/slug/"
    ) == video_id
    assert ep.video_id_from(
        "https://www.eporner.com/hd-porn/hpv3subbya1/slug/"
    ) == video_id
    assert ep.video_id_from(
        "https://www.eporner.com/embed/hpv3subbya1/"
    ) == video_id
    assert ep.video_id_from(
        "https://www.eporner.com/porno-video/hpv3subbya1/slug/"
    ) == video_id


def test_video_id_from_invalid_value():
    with pytest.raises(ep.ScraperError):
        ep.video_id_from("https://example.com/not-a-video")


def test_scene_fragment_from_api_video():
    video = load("video.json")
    fragment = ep.scene_fragment(video)

    assert fragment["title"].startswith("Test VRKM 1928")
    assert fragment["code"] == "Ho4Sq7EjPDU"
    assert fragment["url"] == (
        "https://www.eporner.com/video-Ho4Sq7EjPDU/"
        "test-vrkm-1928-2-xi-yuanmeisa-bei-gang-guo-lin/"
    )
    assert fragment["date"] == "2026-12-03"
    assert fragment["duration"] == 1581
    assert fragment["image"].endswith("9_240.jpg")
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "amateur" in tag_names
    assert "brunette" in tag_names
    assert fragment["title"] not in tag_names


def test_scene_fragment_from_search_result():
    video = load("search.json")["videos"][0]
    fragment = ep.scene_fragment(video)

    assert fragment["title"] == (
        "Gizelle Blanco And Jane Rogers Compete In A Steamy Showdown "
        "With Cute Haley Spades"
    )
    assert fragment["code"] == "hpv3subbya1"
    assert fragment["date"] == "2026-10-08"
    assert fragment["duration"] == 376
    assert "Lesbian" in [tag["name"] for tag in fragment["tags"]]


PAGE_HTML = """
<html><head><title>Example - EPORNER</title></head><body>
<div id="video-info-tags"><ul>
<li class="vit-channel"><a href="/channel/girlsway-network/">Girlsway Network</a></li>
<li class="vit-category"><a href="/cat/lesbians/">Lesbian</a></li>
<li class="vit-tag"><a href="/tag/jane-rogers/">Jane Rogers</a></li>
<li class="vit-pornstar"><a href="/pornstar/jane-rogers/">Jane Rogers</a></li>
</ul></div>
<script type="application/ld+json">
{"@type": "VideoObject", "description": "Scene description.",
 "uploadDate": "2026-10-08T15:07:23+02:00",
 "image": "https://static.example/thumb.jpg"}
</script>
</body></html>
"""


def test_parse_page_metadata():
    page = ep.parse_page_metadata(PAGE_HTML, "https://www.eporner.com/video-abc/")

    assert page["details"] == "Scene description."
    assert page["date"] == "2026-10-08"
    assert page["studio"] == {
        "name": "Girlsway Network",
        "url": "https://www.eporner.com/channel/girlsway-network/",
    }
    assert page["performers"] == [{"name": "Jane Rogers"}]
    assert page["tags"] == ["Lesbian", "Jane Rogers"]


def test_parse_page_metadata_ignores_age_gate():
    assert ep.parse_page_metadata(
        "<html><title>Age verification – Eporner</title></html>",
        "https://www.eporner.com/",
    ) == {}


def test_scene_fragment_merges_page_metadata():
    video = dict(load("search.json")["videos"][0])
    video["_page"] = ep.parse_page_metadata(
        PAGE_HTML, video["url"])

    fragment = ep.scene_fragment(video)

    assert fragment["details"] == "Scene description."
    assert fragment["studio"]["name"] == "Girlsway Network"
    assert fragment["performers"] == [{"name": "Jane Rogers"}]
    tag_names = [tag["name"] for tag in fragment["tags"]]
    assert "Jane Rogers" in tag_names
    assert "Lesbian" in tag_names


def test_search_uses_api_query_params(monkeypatch):
    seen = {}

    def fake_json(url):
        seen["url"] = url
        return {"videos": [{"id": "abc123", "title": "Example"}]}

    monkeypatch.setattr(ep, "http_json", fake_json)
    results = ep.search_videos("Jane Rogers", limit=7)

    assert results[0]["id"] == "abc123"
    assert "/api/v2/video/search/" in seen["url"]
    assert "query=Jane+Rogers" in seen["url"]
    assert "per_page=7" in seen["url"]
    assert "format=json" in seen["url"]


def test_empty_search_result():
    data = load("search_empty.json")
    assert data["videos"] == []


def test_clean_title_strips_site_noise():
    assert ep.clean_title(
        "Jane Rogers Scene - Eporner.com - XXX Videos.mp4"
    ) == "Jane Rogers Scene"


def test_pick_best_prefers_exact_title():
    videos = [
        {"title": "Jane Rogers"},
        {"title": "Jane Rogers Scene"},
        {"title": "Jane Rogers Scene Two"},
    ]
    assert ep.pick_best(videos, "jane rogers scene")["title"] == "Jane Rogers Scene"


def test_scene_for_title_uses_search(monkeypatch):
    video = load("search.json")["videos"][0]
    monkeypatch.setattr(ep, "search_videos", lambda title, limit=20: [video])

    fragment = ep.scene_for_title(
        "Gizelle Blanco And Jane Rogers Compete In A Steamy Showdown "
        "With Cute Haley Spades - Eporner.com"
    )

    assert fragment is not None
    assert fragment["code"] == "hpv3subbya1"


def test_stash_scene_by_url(monkeypatch):
    video = load("video.json")
    monkeypatch.setattr(ep, "fetch_video", lambda value: video)

    fragment = ep.stash_action(
        "sceneByURL",
        {"url": "https://www.eporner.com/video-Ho4Sq7EjPDU/slug/"},
    )

    assert fragment["code"] == "Ho4Sq7EjPDU"


def test_stash_scene_by_fragment_uses_filename(monkeypatch):
    video = load("search.json")["videos"][0]
    monkeypatch.setattr(ep, "search_videos", lambda title, limit=20: [video])

    fragment = ep.stash_action(
        "sceneByFragment",
        {"files": [{"path": (
            "/media/Gizelle Blanco And Jane Rogers Compete In A Steamy "
            "Showdown With Cute Haley Spades.mp4"
        )}]},
    )

    assert fragment["code"] == "hpv3subbya1"


def test_stash_scene_by_query_fragment_uses_url(monkeypatch):
    video = load("video.json")
    monkeypatch.setattr(ep, "fetch_video", lambda value: video)

    fragment = ep.stash_action(
        "sceneByQueryFragment",
        {"url": "https://www.eporner.com/video-Ho4Sq7EjPDU/slug/"},
    )

    assert fragment["code"] == "Ho4Sq7EjPDU"


PERFORMER_HTML = """
<html><head><title>Ella Nova Porn Star Videos - EPORNER</title></head>
<body>
<h1>Ella Nova</h1>
<div class="psImgOuter"><img src="https://static-eu-cdn.eporner.com/ella.jpg"></div>
<div class="psbio ps2"><ul>
<li><span>Gender:</span><div class="cllnumber">Female</div></li>
<li><span>Country:</span><div class="cllnumber">United States</div></li>
<li><span>Ethnicity:</span><div class="cllnumber">Caucasian</div></li>
<li><span>Eye:</span><div class="cllnumber">Blue</div></li>
<li><span>Hair:</span><div class="cllnumber">Blonde</div></li>
<li><span>Height:</span><div class="cllnumber">167 cm / 5'6"</div></li>
<li><span>Weight:</span><div class="cllnumber">64 kg / 141 lbs</div></li>
<li><span>Measurements:</span><div class="cllnumber">34B-26-36</div></li>
</ul></div>
<h3>Biography:</h3><div class="psscrol"><p>Ella Nova is a performer.</p></div>
</body></html>
"""


def test_parse_performer_page():
    performer = ep.parse_performer_page(
        PERFORMER_HTML, "https://www.eporner.com/pornstar/ella-nova-gORCj/")
    assert performer["name"] == "Ella Nova"
    assert performer["country"] == "US"
    assert performer["gender"] == "Female"
    assert performer["eye_color"] == "Blue"
    assert performer["height"] == "167 cm / 5'6\""
    assert performer["measurements"] == "34B-26-36"
    assert performer["details"] == "Ella Nova is a performer."


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(ep, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    performer = ep.fetch_performer(
        "https://www.eporner.com/pornstar/ella-nova-gORCj/")
    assert performer["name"] == "Ella Nova"


def test_search_performers(monkeypatch):
    markup = """
    <a href="/pornstar/ella-nova-gORCj/">Ella Nova</a>
    <a href="/pornstar/abella-danger-Ew4IX/">Abella Danger</a>
    """
    monkeypatch.setattr(ep, "http_text", lambda url, proxy=None: markup)
    assert ep.search_performers("Ella Nova") == [{
        "name": "Ella Nova",
        "urls": ["https://www.eporner.com/pornstar/ella-nova-gORCj/"],
    }]


def test_manifest_content_hash_matches_files():
    import hashlib
    import re

    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_rate_limit_retries_once_then_succeeds(monkeypatch):
    sleeps = []
    calls = []

    def fake_json(url, proxy):
        calls.append(url)
        if len(calls) == 1:
            raise ep.ScraperError("HTTP 429", status=429)
        return {"videos": []}

    monkeypatch.setattr(ep, "_urllib_json", fake_json)
    monkeypatch.setattr(ep.time, "sleep", sleeps.append)
    assert ep.http_json("https://www.eporner.com/api/test") == {"videos": []}
    assert sleeps == [ep.RETRY_BACKOFF_SECONDS]
    assert len(calls) == 2


def test_rate_limit_gives_clear_message(monkeypatch):
    monkeypatch.setattr(
        ep, "_urllib_json",
        lambda url, proxy: (_ for _ in ()).throw(
            ep.ScraperError("HTTP 429", status=429)))
    monkeypatch.setattr(ep.time, "sleep", lambda seconds: None)
    with pytest.raises(ep.ScraperError) as excinfo:
        ep.http_json("https://www.eporner.com/api/test")
    assert "rate limited" in str(excinfo.value).lower()
    assert excinfo.value.status == 429


def test_curl_json_captures_http_status(monkeypatch):
    class Proc:
        returncode = 0
        stderr = ""
        stdout = '{"error": "slow down"}\n__HTTP_STATUS__429'

    monkeypatch.setattr(ep.subprocess, "run", lambda *args, **kwargs: Proc())
    with pytest.raises(ep.ScraperError) as excinfo:
        ep._curl_json("https://www.eporner.com/api/test", "http://proxy:3128")
    assert excinfo.value.status == 429
