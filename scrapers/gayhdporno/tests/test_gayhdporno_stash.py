import importlib.util
from pathlib import Path

import pytest

lxml_html = pytest.importorskip("lxml.html")

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location(
    "gayhdporno_scraper", ROOT / "gayhdporno_scraper.py")
scraper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scraper)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene_metadata():
    scene = scraper.parse_scene(fixture("scene.html"))
    assert scene["title"] == "Bisex guys cum swapping HD+"
    assert scene["date"] == "2025-04-27"
    assert scene["image"].startswith("https://cdn.gayhdporno.com/thumbs_240/")
    assert scene["duration"] == 375
    assert scene["code"] == "157764848"
    assert scene["url"].endswith(
        "/videos/bisex-guys-cum-swapping-6438313537373634383438.html")
    assert scene["studio"] == {"name": "GayHDPorno"}
    assert [tag["name"] for tag in scene["tags"]] == [
        "Gay", "HD", "Cum Swapping", "Cum Swap"]


def test_parse_search_results():
    results = scraper.parse_search_results(fixture("search.html"))
    assert results
    first = results[0]
    assert first["title"]
    assert first["url"].startswith("https://gayhdporno.com/videos/")
    assert first["image"].startswith("https://")


def test_http_text_retries_transient_waf_statuses(monkeypatch):
    calls = []

    def flaky(url, proxy):
        calls.append(url)
        if len(calls) == 1:
            raise scraper.ScraperError("HTTP 448", status=448)
        return "<html>ok</html>"

    monkeypatch.setattr(scraper, "_proxy", lambda: None)
    monkeypatch.setattr(scraper, "_request", flaky)
    monkeypatch.setattr(scraper.time, "sleep", lambda seconds: None)

    assert scraper.http_text("https://gayhdporno.com/se/?query=x") == (
        "<html>ok</html>")
    assert len(calls) == 2


def test_http_text_stops_after_retry_budget(monkeypatch):
    calls = []

    def blocked(url, proxy):
        calls.append(url)
        raise scraper.ScraperError("HTTP 503", status=503)

    monkeypatch.setattr(scraper, "_proxy", lambda: None)
    monkeypatch.setattr(scraper, "_request", blocked)
    monkeypatch.setattr(scraper.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(scraper, "_flaresolverr_text", lambda url, proxy=None: None)

    with pytest.raises(scraper.ScraperError):
        scraper.http_text("https://gayhdporno.com/se/?query=x")
    assert len(calls) == len(scraper.RETRY_DELAYS) + 1


def test_http_text_falls_back_to_solver_on_403(monkeypatch):
    calls = []

    def blocked(url, proxy):
        calls.append(url)
        raise scraper.ScraperError("HTTP 403", status=403)

    monkeypatch.setattr(scraper, "_proxy", lambda: None)
    monkeypatch.setattr(scraper, "_request", blocked)
    monkeypatch.setattr(
        scraper, "_flaresolverr_text", lambda url, proxy=None: "<html>solved</html>")

    assert scraper.http_text("https://gayhdporno.com/se/?query=x") == (
        "<html>solved</html>")
    assert len(calls) == 1


def test_flaresolverr_payload_forwards_proxy(monkeypatch):
    captured = {}

    def fake_request(endpoint, payload, timeout, **kwargs):
        captured.update(payload=payload, kwargs=kwargs)
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(scraper, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(scraper, "request_with_session", fake_request)
    monkeypatch.setattr(scraper, "_persist_solution", lambda *a, **k: None)

    assert scraper._flaresolverr_text(
        "https://gayhdporno.com/", "http://proxy:3128") == "<html/>"
    assert captured["kwargs"]["session"] == scraper.FLARESOLVERR_SESSION
    assert captured["kwargs"]["proxy"] == "http://proxy:3128"


def test_http_text_does_not_retry_404(monkeypatch):
    calls = []

    def missing(url, proxy):
        calls.append(url)
        raise scraper.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(scraper, "_proxy", lambda: None)
    monkeypatch.setattr(scraper, "_request", missing)

    with pytest.raises(scraper.ScraperError):
        scraper.http_text("https://gayhdporno.com/videos/x")
    assert len(calls) == 1


def test_yaml_declares_script_actions():
    text = (ROOT / "gayhdporno.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment"):
        assert f"{action}:" in text
    assert "gayhdporno_scraper.py" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
