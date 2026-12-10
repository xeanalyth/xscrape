#!/usr/bin/env python3
"""Read-only snapshot of xscrape cron, flock and live-test output.

Prints a compact markdown summary for the stash-scraper-triage skill.  It does
not touch Stash, the network, or any scraper files; it only reads crontab and
the repository's ``logs/`` tree.

Usage:
    python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py
    python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py --runs 30
    python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py --days 7
    python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py --json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

# .../.opencode/skills/stash-scraper-triage/scripts/snapshot.py
ROOT = Path(__file__).resolve().parents[4]
LOG_DIR = ROOT / "logs"
LIVE_DIR = LOG_DIR / "live-tests"
LOCKS = {
    "collector-cron": Path("/tmp/scraper-log-collector-cron.lock"),
    "collector-boot": Path("/tmp/scraper-log-collector-boot.lock"),
    "live-tests": LIVE_DIR / ".run.lock",
}
NOISE_RE = re.compile(
    r"Error parsing date string|context canceled|Could not set image using URL"
    r"|Stash busy|backing off|RESTART BLOCKED|PLUGIN RELOAD deferred",
    re.I,
)


def _now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _iso(value: Optional[dt.datetime] = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _lock_state(path: Path) -> str:
    """Return free/held/missing without creating the file."""
    if not path.exists():
        return "missing"
    try:
        import fcntl  # POSIX only; the dev host is Linux.

        fd = os.open(str(path), os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "held"
        except OSError:
            return "unknown"
        finally:
            # Closing the fd releases a lock acquired above.
            os.close(fd)
        return "free"
    except OSError:
        return "unknown"


def _crontab() -> List[str]:
    try:
        out = subprocess.run(
            ["crontab", "-l"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    lines = [ln for ln in out.stdout.splitlines() if ln.strip()]
    return [
        ln
        for ln in lines
        if "xscrape" in ln or "flock" in ln or "scraper_logs" in ln
    ]


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _collector() -> Dict[str, Any]:
    info: Dict[str, Any] = {"pid": None, "pid_alive": False, "last_event": None}
    try:
        info["pid"] = int((LOG_DIR / "collector.pid").read_text().strip())
        info["pid_alive"] = _pid_alive(info["pid"])
    except (OSError, ValueError):
        pass
    try:
        status = json.loads((LOG_DIR / "scraper-status.json").read_text())
        last = [
            s.get("last_seen")
            for s in status.get("scrapers", {}).values()
            if s.get("last_seen")
        ]
        info["last_event"] = max(last) if last else None
        info["generated_at"] = status.get("generated_at")
    except (OSError, ValueError):
        pass
    return info


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _results(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return rows


def _run_dirs() -> List[Path]:
    if not LIVE_DIR.is_dir():
        return []
    dirs = [
        p
        for p in LIVE_DIR.iterdir()
        if p.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}T", p.name)
    ]
    return sorted(dirs, key=lambda p: p.name, reverse=True)


def _normalise_error(text: str) -> str:
    text = (text or "").strip().splitlines()[0] if text else ""
    text = re.sub(r"\b\d{4,}\b", "<n>", text)
    text = re.sub(r"https?://\S+", "<url>", text)
    return text[:160]


def _live_summary(runs: int) -> Dict[str, Any]:
    dirs = _run_dirs()
    recent = dirs[:runs]
    latest = dirs[0] if dirs else None
    latest_link = LIVE_DIR / "latest"
    try:
        latest_target = latest_link.resolve().name
    except OSError:
        latest_target = latest.name if latest else None

    rows: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    for d in recent:
        status = _read_json(d / "status.json")
        results = _results(d / "results.jsonl")
        bad = [r for r in results if r.get("status") not in ("pass", "skip")]
        rows.append(
            {
                "run": d.name,
                "started": status.get("started"),
                "duration_seconds": status.get("duration_seconds"),
                "passed": status.get("passed"),
                "failed": status.get("failed"),
                "known": status.get("known"),
                "skipped": status.get("skipped"),
                "packages": status.get("packages"),
                "results": len(results),
            }
        )
        for r in bad:
            failures.append(
                {
                    "run": d.name,
                    "package": r.get("package"),
                    "type": r.get("type"),
                    "status": r.get("status"),
                    "seconds": r.get("seconds"),
                    "target": r.get("target"),
                    "error": (r.get("error") or "").strip(),
                }
            )
    return {
        "latest": latest_target,
        "latest_dir": str(latest) if latest else None,
        "runs": rows,
        "failures": failures,
    }


def _recurrence(runs: int, days: int) -> List[Dict[str, Any]]:
    cutoff = _now() - dt.timedelta(days=days)
    counts: Counter = Counter()
    first_last: Dict[Any, List[str]] = {}
    for d in _run_dirs()[:runs]:
        try:
            mtime = dt.datetime.fromtimestamp(d.stat().st_mtime).astimezone()
        except OSError:
            continue
        if mtime < cutoff:
            continue
        for r in _results(d / "results.jsonl"):
            if r.get("status") in ("pass", "skip"):
                continue
            key = (
                r.get("package"),
                r.get("type"),
                r.get("status"),
                _normalise_error(r.get("error") or ""),
            )
            counts[key] += 1
            span = first_last.setdefault(key, [d.name, d.name])
            span[0] = min(span[0], d.name)
            span[1] = max(span[1], d.name)
    out = []
    for key, count in counts.most_common(20):
        pkg, typ, status, err = key
        out.append(
            {
                "package": pkg,
                "type": typ,
                "status": status,
                "count": count,
                "first_run": first_last[key][0],
                "last_run": first_last[key][1],
                "error": err,
            }
        )
    return out


def _error_logs(days: int) -> List[Dict[str, Any]]:
    cutoff = (_now() - dt.timedelta(days=days)).date()
    out: List[Dict[str, Any]] = []
    for p in sorted(LOG_DIR.glob("errors-*.log")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        if not m:
            continue
        try:
            day = dt.date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if day < cutoff:
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        interesting = [ln for ln in lines if not NOISE_RE.search(ln)]
        errors = [ln for ln in interesting if "[ERROR" in ln]
        warnings = [ln for ln in interesting if "[WARNING" in ln]
        out.append(
            {
                "file": p.name,
                "total": len(lines),
                "errors": len(errors),
                "warnings": len(warnings),
                "tail": interesting[-5:],
            }
        )
    return out


def _cron_tail(lines: int = 15) -> List[str]:
    try:
        text = (LIVE_DIR / "cron.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return text.splitlines()[-lines:]


def _render(data: Dict[str, Any]) -> str:
    out: List[str] = []
    add = out.append
    add("# xscrape scraper output snapshot")
    add("")
    add(f"- Generated: {data['generated_at']}")
    add(f"- Repository: {ROOT}")
    add("")
    add("## Cron entries (xscrape/flock)")
    add("")
    if data["crontab"]:
        add("```cron")
        out.extend(data["crontab"])
        add("```")
    else:
        add("No xscrape/flock crontab entries found (or crontab unavailable).")
    add("")
    add("## Lock state")
    add("")
    add("| Lock | Path | State |")
    add("| --- | --- | --- |")
    for name, state in data["locks"].items():
        add(f"| {name} | `{LOCKS[name]}` | **{state}** |")
    add("")
    add("`held` means a job is running. A `missing` collector lock is fine before "
        "the first cron tick; `missing` on live-tests means no lock file exists.")
    add("")
    add("## Collector")
    add("")
    c = data["collector"]
    add(f"- PID: {c.get('pid')} ({'alive' if c.get('pid_alive') else 'not running'})")
    add(f"- Last event: {c.get('last_event')}")
    add(f"- Status generated: {c.get('generated_at')}")
    add("")
    add("## Live tests")
    add("")
    add(f"- Latest link: `{data['live']['latest']}`")
    add("")
    if data["live"]["runs"]:
        add("| Run | Passed | Failed | Known | Skipped | Packages | Duration |")
        add("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for r in data["live"]["runs"]:
            dur = r.get("duration_seconds")
            dur_s = f"{dur:.1f}s" if isinstance(dur, (int, float)) else "—"
            add(
                f"| {r['run']} | {r.get('passed')} | {r.get('failed')} | "
                f"{r.get('known')} | {r.get('skipped')} | {r.get('packages')} | "
                f"{dur_s} |"
            )
        add("")
    latest_run = data["live"]["runs"][0]["run"] if data["live"]["runs"] else None
    add(f"### Failures in latest run ({latest_run})")
    add("")
    latest_fail = [f for f in data["live"]["failures"] if f["run"] == latest_run]
    if latest_fail:
        add("| Package | Type | Status | Target | Error |")
        add("| --- | --- | --- | --- | --- |")
        for f in latest_fail:
            err = _normalise_error(f.get("error") or "").replace("|", "\\|")
            target = (f.get("target") or "").replace("|", "\\|")
            add(f"| {f['package']} | {f['type']} | {f['status']} | `{target}` | {err} |")
    else:
        add("No failures in the newest run.")
    add("")
    add(f"### Recurring failures (last {data['days']} days, up to {data['runs']} runs)")
    add("")
    if data["recurrence"]:
        add("| Package | Type | Count | First | Last | Error |")
        add("| --- | --- | ---: | --- | --- | --- |")
        for r in data["recurrence"]:
            err = (r["error"] or "").replace("|", "\\|")
            add(
                f"| {r['package']} | {r['type']} | {r['count']} | "
                f"{r['first_run']} | {r['last_run']} | {err} |"
            )
    else:
        add("No repeated failures in the window.")
    add("")
    add("## Error logs")
    add("")
    if data["error_logs"]:
        add("| File | Lines | Errors | Warnings |")
        add("| --- | ---: | ---: | ---: |")
        for e in data["error_logs"]:
            add(f"| {e['file']} | {e['total']} | {e['errors']} | {e['warnings']} |")
        add("")
        add("Recent non-noise lines from the newest log:")
        add("")
        add("```text")
        out.extend(data["error_logs"][-1]["tail"])
        add("```")
    else:
        add("No error logs in the window.")
    add("")
    add("## cron.log tail")
    add("")
    add("```text")
    out.extend(data["cron_tail"] or ["(empty or missing)"])
    add("```")
    add("")
    add("## Next commands")
    add("")
    add("```sh")
    add("python3 tools/scraper_logs.py report --hours 24 --errors --limit 300")
    add("python3 tools/scraper_logs.py report --hours 24 --limit 300")
    add("tail -100 logs/live-tests/cron.log")
    add("```")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=int, default=15, help="recent live runs to scan")
    ap.add_argument("--days", type=int, default=7, help="recurrence/error-log window")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of markdown")
    args = ap.parse_args()

    data: Dict[str, Any] = {
        "generated_at": _iso(),
        "crontab": _crontab(),
        "locks": {name: _lock_state(path) for name, path in LOCKS.items()},
        "collector": _collector(),
        "live": _live_summary(args.runs),
        "recurrence": _recurrence(args.runs, args.days),
        "error_logs": _error_logs(args.days),
        "cron_tail": _cron_tail(),
        "runs": args.runs,
        "days": args.days,
    }

    if args.json:
        json.dump(data, sys.stdout, indent=2, default=str)
        sys.stdout.write("\n")
    else:
        print(_render(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
