#!/usr/bin/env python3
"""Collect scraper-related log output from Stash and a local downloader daemon.

Stash already logs every scraper invocation, script stderr and HTTP error to
its container stdout/stderr.  A local downloader daemon logs its own
Stash/finalizer activity to a file configured with ``XSCRAPE_DOWNLOADER_LOG``
in the gitignored ``.env.dev``.  This collector tails both and writes:

* ``logs/events-YYYY-MM-DD.jsonl`` - one structured JSON object per event
* ``logs/errors-YYYY-MM-DD.log`` - human-readable warnings/errors
* ``logs/latest.jsonl`` and ``logs/errors.log`` - symlinks to the current files
* ``logs/scraper-status.json`` - per-scraper counters and last error

It is intentionally dependency-free (Python standard library plus the Docker
CLI).  Run it with ``start``/``stop``/``status``; a cron entry can keep it
alive.  ``report`` summarises recent events for quick triage.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from local_env import load_local_env, get as env_get

load_local_env()

ROOT = Path(__file__).resolve().parents[1]
CODE_FILE = Path(__file__).resolve()
LOG_DIR = Path(os.environ.get("SCRAPER_LOG_DIR", ROOT / "logs"))
STATE_FILE = LOG_DIR / "collector-state.json"
PID_FILE = LOG_DIR / "collector.pid"
CODE_FINGERPRINT_FILE = LOG_DIR / "collector.code"
STATUS_FILE = LOG_DIR / "scraper-status.json"
_downloader_log = env_get("XSCRAPE_DOWNLOADER_LOG")
DOWNLOADER_LOG: Optional[Path] = (
    Path(_downloader_log).expanduser() if _downloader_log else None
)
STASH_CONTAINER = os.environ.get("STASH_CONTAINER", "stash")
RETENTION_DAYS = int(os.environ.get("SCRAPER_LOG_RETENTION_DAYS", "21"))

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STASH_RE = re.compile(
    r"^(?P<level>DEBU|INFO|WARN|ERRO|FATA)\[(?P<ts>[^\]]+)\]\s*(?P<msg>.*)$"
)
DOWNLOADER_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\]\s+\[(?P<level>[A-Z]+)\]\s*(?P<msg>.*)$"
)
SCRAPE_TAG_RE = re.compile(r"\[Scrape\s*/\s*([^\]]+)\]")
SCRAPER_IN_MSG_RE = re.compile(
    r"(?:with scraper|using scraper|scraper)\s+([A-Za-z0-9_.-]+)\s*:", re.I
)
URL_RE = re.compile(r"""https?://[^\s"'<>]+""")
LOCAL_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")

# High-volume warnings that are almost always harmless.  They are still
# recorded in the JSONL event stream, but are kept out of errors.log and the
# report unless --include-noise is passed, so real failures stay visible.
NOISE_PATTERNS = (
    # Scrapers returning year-less dates to Stash's built-in YAML parser.
    re.compile(r"^Error parsing date string\b", re.I),
    # Stash cancels pending image downloads when a task ends/is cancelled.
    re.compile(r"^Could not set image using URL\b.*\bcontext canceled\b", re.I),
)

STASH_LEVELS = {
    "DEBU": "debug",
    "INFO": "info",
    "WARN": "warning",
    "ERRO": "error",
    "FATA": "fatal",
}
DOWNLOADER_LEVELS = {
    "DEBUG": "debug",
    "INFO": "info",
    "WARNING": "warning",
    "ERROR": "error",
    "CRITICAL": "fatal",
}

_write_lock = threading.Lock()
_state_lock = threading.Lock()
_stop = threading.Event()
_state: Dict[str, Any] = {}
_dirty = False
_last_save = 0.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _iso(value: Optional[dt.datetime] = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _ensure_dirs() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def load_state() -> Dict[str, Any]:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(force: bool = False) -> None:
    global _dirty, _last_save
    with _state_lock:
        if not _dirty and not force:
            return
        _ensure_dirs()
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(STATE_FILE)
        _write_status_file()
        _dirty = False
        _last_save = time.monotonic()


def _write_status_file() -> None:
    """Mirror per-scraper counters to the documented scraper-status.json."""
    status = {
        "generated_at": _iso(),
        "scrapers": _state.get("status") or {},
    }
    tmp = STATUS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(STATUS_FILE)


def _mark_dirty() -> None:
    global _dirty
    with _state_lock:
        _dirty = True


def _current_paths(day: Optional[str] = None) -> Tuple[Path, Path]:
    day = day or _now().strftime("%Y-%m-%d")
    return (
        LOG_DIR / f"events-{day}.jsonl",
        LOG_DIR / f"errors-{day}.log",
    )


def _refresh_symlinks(day: Optional[str] = None) -> None:
    events, errors = _current_paths(day)
    _ensure_dirs()
    for link, target in (
        (LOG_DIR / "latest.jsonl", events),
        (LOG_DIR / "errors.log", errors),
    ):
        try:
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(target.name)
        except OSError:
            # Symlinks are a convenience; do not fail collection over them.
            pass


def _clean(value: str) -> str:
    return ANSI_RE.sub("", value).replace("\r", "").rstrip("\n")


def _abs_url(url: str) -> str:
    return url.rstrip(").,;\"'")


def _extract_urls(text: str) -> List[str]:
    return [_abs_url(url) for url in URL_RE.findall(text or "")]


def _extract_scraper(text: str) -> Optional[str]:
    match = SCRAPE_TAG_RE.search(text or "")
    if match:
        return match.group(1).strip()
    match = SCRAPER_IN_MSG_RE.search(text or "")
    if match:
        return match.group(1).strip()
    return None


def _parse_local_timestamp(value: str) -> Optional[str]:
    match = LOCAL_TS_RE.match(value or "")
    if not match:
        return None
    try:
        parsed = dt.datetime.fromisoformat(match.group(1).replace(" ", "T"))
    except ValueError:
        return None
    return parsed.astimezone(dt.timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Event classification
# ---------------------------------------------------------------------------


def _event(
        source: str,
        raw: str,
        level: str,
        message: str,
        ts: Optional[str],
        scraper: Optional[str],
        kind: str) -> Dict[str, Any]:
    urls = _extract_urls(message)
    return {
        "collected_at": _iso(),
        "source": source,
        "level": level,
        "kind": kind,
        "ts": ts or _iso(),
        "scraper": scraper,
        "message": " ".join(message.split()),
        "urls": urls,
        "raw": raw,
    }


def is_noise(event: Dict[str, Any]) -> bool:
    """Return True for known-harmless warning patterns."""
    if event.get("level") != "warning":
        return False
    message = event.get("message") or ""
    return any(pattern.search(message) for pattern in NOISE_PATTERNS)


# Stash reports script sandbox deaths (``script output: EOF``, ``Plugin
# returned error: signal: killed``) without a scraper name. The collector keeps
# the most recent scrape/request context so those entries can be tied back to
# the URL (and scraper, if it was named) that was being handled.
CONTEXT_WINDOW_SECONDS = 180.0
CONTEXT_KINDS = frozenset({"request", "scrape", "search", "scraper_error"})
UNATTRIBUTED_RE = re.compile(r"\bEOF\b|signal:\s*killed", re.I)


def update_stash_context(
        event: Dict[str, Any], context: Dict[str, Any],
        now: Optional[float] = None) -> None:
    """Remember the latest scrape context for unattributed failures."""
    kind = event.get("kind")
    scraper = event.get("scraper")
    if not scraper and kind not in CONTEXT_KINDS:
        return
    urls = event.get("urls") or []
    context["scraper"] = scraper or context.get("scraper")
    if urls:
        context["url"] = urls[0]
    context["kind"] = kind
    context["ts"] = event.get("ts")
    context["at"] = time.time() if now is None else now


def attribute_stash_event(
        event: Dict[str, Any], context: Dict[str, Any],
        now: Optional[float] = None) -> Dict[str, Any]:
    """Attach recent scrape context to an unnamed EOF/killed error."""
    if event.get("scraper") or not context:
        return event
    if not UNATTRIBUTED_RE.search(event.get("message") or ""):
        return event
    at = context.get("at")
    if at is None:
        return event
    age = (time.time() if now is None else now) - at
    if age > CONTEXT_WINDOW_SECONDS:
        return event
    event["attribution"] = {
        "scraper": context.get("scraper"),
        "url": context.get("url"),
        "context_ts": context.get("ts"),
        "age_s": round(age, 1),
    }
    if context.get("scraper"):
        event["scraper"] = context["scraper"]
    if event.get("kind") == "error":
        event["kind"] = "scraper_error"
    return event



def classify_stash(line: str) -> Optional[Dict[str, Any]]:
    text = _clean(line)
    if not text:
        return None
    match = STASH_RE.match(text)
    if not match:
        return None
    level = STASH_LEVELS.get(match.group("level"), match.group("level").lower())
    message = match.group("msg").strip()
    scraper = _extract_scraper(text)
    urls = _extract_urls(message)
    lower = message.lower()

    if "loadurl" in lower:
        kind = "request"
    elif "search finished" in lower:
        kind = "search"
    elif "scrape" in lower and ("error" in lower or level in ("error", "fatal")):
        kind = "scraper_error"
    elif level in ("error", "fatal"):
        kind = "error"
    elif level == "warning":
        kind = "warning"
    elif "scrape" in lower:
        kind = "scrape"
    elif urls:
        kind = "url"
    else:
        kind = "log"

    relevant = bool(
        scraper
        or "scrape" in lower
        or "loadurl" in lower
        or "script result" in lower
        or level in ("error", "fatal", "warning")
    )
    if not relevant:
        return None
    return _event("stash", text, level, message, match.group("ts"), scraper, kind)


def classify_downloader(line: str) -> Optional[Dict[str, Any]]:
    text = _clean(line)
    if not text:
        return None
    match = DOWNLOADER_RE.match(text)
    if not match:
        return None
    level = DOWNLOADER_LEVELS.get(match.group("level"), match.group("level").lower())
    message = match.group("msg").strip()
    lower = message.lower()
    scraper = _extract_scraper(text)

    if level in ("error", "fatal"):
        kind = "downloader_error"
    elif level == "warning":
        kind = "downloader_warning"
    elif "stash" in lower:
        kind = "finalizer"
    else:
        kind = "log"

    relevant = bool(
        level in ("error", "fatal", "warning")
        or "stash" in lower
        or "scrap" in lower
        or "http" in lower
        or "thumbnail" in lower
    )
    if not relevant:
        return None
    return _event("downloader", text, level, message, match.group("ts"), scraper, kind)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def write_event(event: Dict[str, Any]) -> None:
    global _dirty
    day = _now().strftime("%Y-%m-%d")
    events_path, errors_path = _current_paths(day)
    noise = is_noise(event)
    if noise:
        event["noise"] = True
    with _write_lock:
        _ensure_dirs()
        with events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")

        if not noise and (
                event["level"] in ("warning", "error", "fatal")
                or event["kind"].endswith("error")):
            scraper = event.get("scraper") or "-"
            urls = " ".join(event.get("urls") or [])
            line = (
                f"{event['ts']} [{event['level'].upper():7}] "
                f"[{scraper}] {event['message']}"
            )
            if urls:
                line += f" | {urls}"
            with errors_path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

        # Update per-scraper status.  Events without a scraper still count
        # towards the global totals.
        with _state_lock:
            status = _state.setdefault("status", {})
            key = event.get("scraper") or "(unknown)"
            entry = status.setdefault(key, {
                "first_seen": event["ts"],
                "last_seen": event["ts"],
                "errors": 0,
                "warnings": 0,
                "events": 0,
                "last_error": None,
            })
            entry["events"] += 1
            entry["last_seen"] = event["ts"]
            if event["level"] in ("error", "fatal"):
                entry["errors"] += 1
                entry["last_error"] = {
                    "ts": event["ts"],
                    "message": event["message"],
                    "urls": event.get("urls") or [],
                    "source": event["source"],
                }
            elif event["level"] == "warning":
                entry["warnings"] += 1
            _state["last_event_at"] = event["collected_at"]
            _dirty = True
        _refresh_if_day_changed(day)


_last_day: Optional[str] = None


def _refresh_if_day_changed(day: str) -> None:
    global _last_day
    if _last_day != day:
        _refresh_symlinks(day)
        _last_day = day
        cleanup_old_logs()


def cleanup_old_logs() -> None:
    cutoff = _now().date() - dt.timedelta(days=RETENTION_DAYS)
    for path in LOG_DIR.glob("events-*.jsonl"):
        day = path.stem.replace("events-", "")
        try:
            if dt.date.fromisoformat(day) < cutoff:
                path.unlink()
        except (ValueError, OSError):
            pass
    for path in LOG_DIR.glob("errors-*.log"):
        day = path.stem.replace("errors-", "")
        try:
            if dt.date.fromisoformat(day) < cutoff:
                path.unlink()
        except (ValueError, OSError):
            pass


# ---------------------------------------------------------------------------
# Followers
# ---------------------------------------------------------------------------


def _docker_since(default_hours: float) -> str:
    state_since = _state.get("docker_since")
    if state_since:
        try:
            parsed = dt.datetime.fromisoformat(state_since)
            # Re-read a couple of seconds to avoid dropping a line that was
            # still being flushed when the previous collector stopped.
            parsed -= dt.timedelta(seconds=3)
            return parsed.astimezone(dt.timezone.utc).isoformat(
                timespec="seconds").replace("+00:00", "Z")
        except ValueError:
            pass
    return (_now() - dt.timedelta(hours=default_hours)).astimezone(
        dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def follow_stash(backfill_hours: float) -> None:
    while not _stop.is_set():
        since = _docker_since(backfill_hours)
        cmd = [
            "docker", "logs", "--follow", "--since", since, STASH_CONTAINER,
        ]
        try:
            # Stash writes its logrus output to stderr, so merge stderr into
            # stdout or every line ends up stuck in an unread pipe.
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1)
        except FileNotFoundError:
            print("docker CLI not found", file=sys.stderr)
            _stop.wait(10)
            continue

        assert proc.stdout is not None
        context: Dict[str, Any] = {}
        try:
            for line in proc.stdout:
                if _stop.is_set():
                    break
                event = classify_stash(line)
                if event:
                    attribute_stash_event(event, context)
                    update_stash_context(event, context)
                    write_event(event)
                    _remember_stash_time(event)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
            save_state()
        if not _stop.is_set():
            _stop.wait(5)


def _remember_stash_time(event: Dict[str, Any]) -> None:
    ts = _parse_local_timestamp(str(event.get("ts") or ""))
    if not ts:
        return
    with _state_lock:
        current = _state.get("docker_since")
        if not current or ts > current:
            _state["docker_since"] = ts
            _dirty_to_save()


def _dirty_to_save() -> None:
    global _dirty
    _dirty = True


def follow_downloader() -> None:
    if DOWNLOADER_LOG is None:
        return
    while not _stop.is_set():
        try:
            stat = DOWNLOADER_LOG.stat()
        except OSError:
            _stop.wait(2)
            continue

        with _state_lock:
            inode = _state.get("downloader_inode")
            offset = int(_state.get("downloader_offset") or 0)
            if inode is None:
                # First run: only follow new downloader events. The existing
                # log is still readable directly if historical detail is
                # needed.
                inode = stat.st_ino
                offset = stat.st_size
                _state["downloader_inode"] = inode
                _state["downloader_offset"] = offset
                _dirty_to_save()
        if inode != stat.st_ino or stat.st_size < offset:
            offset = 0
        try:
            with DOWNLOADER_LOG.open("r", encoding="utf-8", errors="replace") as handle:
                handle.seek(offset)
                while not _stop.is_set():
                    line = handle.readline()
                    if line:
                        offset = handle.tell()
                        event = classify_downloader(line)
                        if event:
                            write_event(event)
                        with _state_lock:
                            _state["downloader_inode"] = stat.st_ino
                            _state["downloader_offset"] = offset
                            _dirty_to_save()
                        continue
                    time.sleep(1)
                    try:
                        new_stat = DOWNLOADER_LOG.stat()
                    except OSError:
                        break
                    if new_stat.st_ino != stat.st_ino or new_stat.st_size < offset:
                        break
        except OSError:
            _stop.wait(2)


def run_follow(backfill_hours: float) -> int:
    global _state, _last_save
    _ensure_dirs()
    _state = load_state()
    _state.setdefault("started_at", _iso())
    cleanup_old_logs()
    _refresh_symlinks()
    save_state(force=True)

    def handle_signal(signum, _frame):
        _stop.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    threads = [
        threading.Thread(target=follow_stash, args=(backfill_hours,), daemon=True),
    ]
    if DOWNLOADER_LOG is not None:
        threads.append(
            threading.Thread(target=follow_downloader, daemon=True))
    for thread in threads:
        thread.start()

    while not _stop.is_set():
        _stop.wait(5)
        save_state()

    save_state(force=True)
    for thread in threads:
        thread.join(timeout=3)
    return 0


# ---------------------------------------------------------------------------
# Process control
# ---------------------------------------------------------------------------


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _collector_running(pid: Optional[int]) -> bool:
    if not pid or not _pid_alive(pid):
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(
            b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return False
    return "scraper_logs.py" in cmdline and "follow" in cmdline


def _read_pid() -> Optional[int]:
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _code_fingerprint() -> str:
    """Hash the collector source so a long-running process can be checked.

    Only this module is hashed; it imports nothing outside the standard
    library.  Add any future local module to the digest here.
    """
    digest = hashlib.sha256()
    try:
        digest.update(CODE_FILE.read_bytes())
    except OSError:
        digest.update(b"<unreadable>")
    return digest.hexdigest()


def _recorded_code_fingerprint() -> Optional[str]:
    try:
        return CODE_FINGERPRINT_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def start(backfill_hours: float) -> int:
    _ensure_dirs()
    pid = _read_pid()
    fingerprint = _code_fingerprint()
    if _collector_running(pid):
        if _recorded_code_fingerprint() == fingerprint:
            print(f"collector already running (pid {pid})")
            return 0
        print(f"collector code changed since pid {pid} started; restarting")
        stop()
        if _collector_running(pid):
            print(
                f"collector (pid {pid}) did not stop; refusing to start a "
                "second one", file=sys.stderr)
            return 1
    log_path = LOG_DIR / "collector.log"
    with log_path.open("a", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [sys.executable, str(CODE_FILE), "follow",
             "--backfill-hours", str(backfill_hours)],
            stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True)
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    CODE_FINGERPRINT_FILE.write_text(fingerprint + "\n", encoding="utf-8")
    print(f"collector started (pid {proc.pid})")
    return 0


def stop() -> int:
    pid = _read_pid()
    if not _collector_running(pid):
        print("collector is not running")
        PID_FILE.unlink(missing_ok=True)
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not _pid_alive(pid):
            break
        time.sleep(0.25)
    PID_FILE.unlink(missing_ok=True)
    print("collector stopped")
    return 0


def status() -> int:
    pid = _read_pid()
    running = _collector_running(pid)
    state = load_state()
    print(f"running: {'yes' if running else 'no'}" + (f" (pid {pid})" if running else ""))
    if running:
        current = _recorded_code_fingerprint() == _code_fingerprint()
        print(f"code: {'current' if current else 'stale (next start restarts it)'}")
    print(f"log dir: {LOG_DIR}")
    print(f"last event: {state.get('last_event_at') or '-'}")
    since = state.get("docker_since")
    print(f"docker since: {since or '-'}")
    entries = state.get("status") or {}
    if entries:
        print("\nper scraper:")
        for name, entry in sorted(entries.items()):
            print(
                f"  {name:28} events={entry.get('events', 0):5} "
                f"warnings={entry.get('warnings', 0):4} "
                f"errors={entry.get('errors', 0):4} "
                f"last={entry.get('last_seen')}")
    return 0


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _signature(event: Dict[str, Any]) -> str:
    """Collapse repetitive messages (dates, ids, URLs) into one signature."""
    message = event.get("message") or ""
    message = URL_RE.sub("<url>", message)
    message = re.sub(r"'[^']*'", "'<value>'", message)
    message = re.sub(r'"[^"]*"', '"<value>"', message)
    message = re.sub(r"\b[0-9a-f]{12,}\b", "<id>", message, flags=re.I)
    message = re.sub(r"\b\d+\b", "<n>", message)
    message = " ".join(message.split())
    return message[:220]


def _iter_events(hours: float) -> Iterable[Dict[str, Any]]:
    cutoff = _now() - dt.timedelta(hours=hours)
    for path in sorted(LOG_DIR.glob("events-*.jsonl")):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    try:
                        collected = dt.datetime.fromisoformat(event["collected_at"])
                    except (KeyError, ValueError):
                        continue
                    if collected >= cutoff:
                        yield event
        except OSError:
            continue


def report(hours: float, scraper: Optional[str], errors_only: bool,
           limit: int, as_json: bool, include_noise: bool = False) -> int:
    events = []
    for event in _iter_events(hours):
        if scraper and (event.get("scraper") or "").casefold() != scraper.casefold():
            continue
        if errors_only and event.get("level") not in ("warning", "error", "fatal"):
            continue
        if not include_noise and is_noise(event):
            continue
        events.append(event)

    events.sort(key=lambda item: item.get("collected_at") or "")
    if as_json:
        for event in events[-limit:]:
            print(json.dumps(event, ensure_ascii=False))
        return 0

    counts: Dict[str, Dict[str, int]] = {}
    for event in events:
        name = event.get("scraper") or event.get("source") or "unknown"
        bucket = counts.setdefault(name, {"events": 0, "warnings": 0, "errors": 0})
        bucket["events"] += 1
        if event.get("level") in ("error", "fatal"):
            bucket["errors"] += 1
        elif event.get("level") == "warning":
            bucket["warnings"] += 1

    print(f"Events in the last {hours:g}h: {len(events)}")
    if counts:
        print("\nBy scraper (top 25):")
        for name, bucket in sorted(
                counts.items(), key=lambda item: item[1]["events"], reverse=True)[:25]:
            print(
                f"  {name:28} events={bucket['events']:5} "
                f"warnings={bucket['warnings']:4} errors={bucket['errors']:4}")

    groups: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for event in events:
        if event.get("level") not in ("warning", "error", "fatal"):
            continue
        key = (
            event.get("scraper") or "-",
            event.get("level") or "?",
            _signature(event),
        )
        bucket = groups.setdefault(key, {"count": 0, "last": event.get("ts")})
        bucket["count"] += 1
        bucket["last"] = event.get("ts")
    if groups:
        print("\nTop warning/error signatures:")
        for (name, level, signature), bucket in sorted(
                groups.items(), key=lambda item: item[1]["count"],
                reverse=True)[:25]:
            print(
                f"  {bucket['count']:5}x [{level.upper():7}] [{name}] "
                f"{signature} (last {bucket['last']})")

    print("\nLatest matching events:")
    for event in events[-limit:]:
        scraper_name = event.get("scraper") or "-"
        urls = " ".join(event.get("urls") or [])
        line = (
            f"{event.get('ts')} [{event.get('level', '?').upper():7}] "
            f"[{scraper_name}] {event.get('message')}"
        )
        if urls:
            line += f" | {urls}"
        print(line)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")

    follow = sub.add_parser("follow", help="Run the collector in the foreground")
    follow.add_argument("--backfill-hours", type=float, default=6.0)

    start_parser = sub.add_parser("start", help="Start the collector in the background")
    start_parser.add_argument("--backfill-hours", type=float, default=6.0)

    sub.add_parser("stop", help="Stop the background collector")
    sub.add_parser("status", help="Show collector status")

    report_parser = sub.add_parser("report", help="Summarise collected events")
    report_parser.add_argument("--hours", type=float, default=24.0)
    report_parser.add_argument("--scraper", help="Filter by scraper name")
    report_parser.add_argument("--errors", action="store_true",
                               help="Only warnings/errors")
    report_parser.add_argument("--include-noise", action="store_true",
                               help="Include known-harmless warnings "
                                    "(date parsing, cancelled images)")
    report_parser.add_argument("--limit", type=int, default=50)
    report_parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    if args.command == "follow":
        return run_follow(args.backfill_hours)
    if args.command == "start":
        return start(args.backfill_hours)
    if args.command == "stop":
        return stop()
    if args.command == "status":
        return status()
    if args.command == "report":
        return report(args.hours, args.scraper, args.errors, args.limit,
                      args.json, args.include_noise)
    return 2


if __name__ == "__main__":
    sys.exit(main())
