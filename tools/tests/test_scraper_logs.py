"""Tests for the Stash/downloader scraper log collector."""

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


def _patch_start(monkeypatch, tmp_path, fingerprint, recorded, running=True,
                 stops=True):
    """Isolate start() from the real process table and log directory."""
    calls = {"stop": 0, "popen": 0}
    state = {"running": running}

    class FakeProc:
        pid = 4242

    monkeypatch.setattr(scraper_logs, "LOG_DIR", tmp_path)
    monkeypatch.setattr(scraper_logs, "PID_FILE", tmp_path / "collector.pid")
    monkeypatch.setattr(
        scraper_logs, "CODE_FINGERPRINT_FILE", tmp_path / "collector.code")
    monkeypatch.setattr(scraper_logs, "_read_pid", lambda: 1234)
    monkeypatch.setattr(
        scraper_logs, "_collector_running", lambda pid: state["running"])
    monkeypatch.setattr(
        scraper_logs, "_code_fingerprint", lambda: fingerprint)
    monkeypatch.setattr(
        scraper_logs, "_recorded_code_fingerprint", lambda: recorded)

    def fake_stop():
        calls["stop"] += 1
        if stops:
            state["running"] = False
        return 0

    def fake_popen(*args, **kwargs):
        calls["popen"] += 1
        return FakeProc()

    monkeypatch.setattr(scraper_logs, "stop", fake_stop)
    monkeypatch.setattr(scraper_logs.subprocess, "Popen", fake_popen)
    return calls


def test_start_leaves_matching_collector_running(monkeypatch, tmp_path):
    calls = _patch_start(monkeypatch, tmp_path, "same", "same")

    assert scraper_logs.start(6.0) == 0
    assert calls == {"stop": 0, "popen": 0}
    assert not (tmp_path / "collector.code").exists()


def test_start_restarts_collector_when_code_changed(monkeypatch, tmp_path):
    calls = _patch_start(monkeypatch, tmp_path, "new", "old")

    assert scraper_logs.start(6.0) == 0
    assert calls == {"stop": 1, "popen": 1}
    assert (tmp_path / "collector.code").read_text().strip() == "new"


def test_start_restarts_collector_without_recorded_fingerprint(
        monkeypatch, tmp_path):
    calls = _patch_start(monkeypatch, tmp_path, "new", None)

    assert scraper_logs.start(6.0) == 0
    assert calls == {"stop": 1, "popen": 1}


def test_start_refuses_second_collector_when_stop_fails(
        monkeypatch, tmp_path):
    calls = _patch_start(monkeypatch, tmp_path, "new", "old", stops=False)

    assert scraper_logs.start(6.0) == 1
    assert calls == {"stop": 1, "popen": 0}
    assert not scraper_logs.CODE_FINGERPRINT_FILE.exists()


def test_start_records_fingerprint_when_not_running(monkeypatch, tmp_path):
    calls = _patch_start(monkeypatch, tmp_path, "new", None, running=False)

    assert scraper_logs.start(6.0) == 0
    assert calls == {"stop": 0, "popen": 1}
    assert (tmp_path / "collector.code").read_text().strip() == "new"


def test_code_fingerprint_tracks_source_content(monkeypatch, tmp_path):
    source = tmp_path / "collector.py"
    source.write_text("first", encoding="utf-8")
    monkeypatch.setattr(scraper_logs, "CODE_FILE", source)
    first = scraper_logs._code_fingerprint()

    source.write_text("second", encoding="utf-8")
    second = scraper_logs._code_fingerprint()

    assert first != second


def test_code_fingerprint_is_stable():
    assert scraper_logs._code_fingerprint() == scraper_logs._code_fingerprint()


def test_downloader_errors_are_classified():
    event = scraper_logs.classify_downloader(
        "[2026-12-09 21:49:00] [ERROR] stash scene failed")

    assert event is not None
    assert event["source"] == "downloader"
    assert event["level"] == "error"
    assert event["kind"] == "downloader_error"


def test_downloader_log_is_optional(monkeypatch):
    monkeypatch.setattr(scraper_logs, "DOWNLOADER_LOG", None)

    assert scraper_logs.follow_downloader() is None
