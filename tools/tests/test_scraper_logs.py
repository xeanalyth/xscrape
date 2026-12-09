"""Tests for the Stash/getdown scraper log collector."""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import scraper_logs  # noqa: E402

EOF_LINE = (
    "ERRO[2026-12-09 21:49:45] "
    "could not unmarshal json from script output: EOF")


def _request(url="https://api.example.test/video?slug=one"):
    return scraper_logs.classify_stash(f"INFO[2026-12-09 21:49:00] loadURL ({url})")


def test_load_url_is_a_request_context():
    event = _request()
    assert event["kind"] == "request"
    assert event["urls"] == ["https://api.example.test/video?slug=one"]
    assert event["scraper"] is None


def test_unattributed_eof_gets_url_context():
    context = {}
    scraper_logs.update_stash_context(_request(), context, now=100.0)
    event = scraper_logs.attribute_stash_event(
        scraper_logs.classify_stash(EOF_LINE), context, now=112.5)

    assert event["kind"] == "scraper_error"
    assert event["scraper"] is None
    assert event["attribution"] == {
        "scraper": None,
        "url": "https://api.example.test/video?slug=one",
        "context_ts": "2026-12-09 21:49:00",
        "age_s": 12.5,
    }


def test_named_scrape_context_attributes_the_scraper():
    context = {}
    named = scraper_logs.classify_stash(
        "INFO[2026-12-09 21:49:00] [Scrape / hqporner] starting")
    scraper_logs.update_stash_context(named, context, now=100.0)
    event = scraper_logs.attribute_stash_event(
        scraper_logs.classify_stash(EOF_LINE), context, now=101.0)

    assert event["scraper"] == "hqporner"
    assert event["attribution"]["scraper"] == "hqporner"


def test_killed_signal_is_attributed():
    context = {}
    scraper_logs.update_stash_context(_request(), context, now=100.0)
    event = scraper_logs.classify_stash(
        "ERRO[2026-12-09 21:54:45] Plugin returned error: signal: killed")
    scraper_logs.attribute_stash_event(event, context, now=103.0)

    assert event["kind"] == "scraper_error"
    assert event["attribution"]["age_s"] == 3.0


def test_stale_context_is_not_attributed():
    context = {}
    scraper_logs.update_stash_context(_request(), context, now=100.0)
    event = scraper_logs.attribute_stash_event(
        scraper_logs.classify_stash(EOF_LINE), context,
        now=100.0 + scraper_logs.CONTEXT_WINDOW_SECONDS + 1)

    assert "attribution" not in event
    assert event["scraper"] is None


def test_unrelated_error_is_left_alone():
    context = {}
    scraper_logs.update_stash_context(_request(), context, now=100.0)
    event = scraper_logs.classify_stash(
        "ERRO[2026-12-09 21:49:10] something else broke")
    scraper_logs.attribute_stash_event(event, context, now=101.0)

    assert "attribution" not in event
