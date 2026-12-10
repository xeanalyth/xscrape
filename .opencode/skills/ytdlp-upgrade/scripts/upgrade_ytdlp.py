#!/usr/bin/env python3
"""Upgrade yt-dlp inside the getdown virtualenv.

The getdown tree is normally read-only for agents.  This script is the one
sanctioned exception: it only touches the yt-dlp distribution in
``<getdown>/.venv`` and, unless told otherwise, asks the running daemon to
reload its plugin registry.

Examples::

    python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --dry-run
    python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py
    python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --channel nightly
    python3 .opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --version 2026.12.06

Proxy settings are read from ``.env.dev`` (or the environment) exactly like the
rest of the xscrape tooling.  Credentials are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_GETDOWN = Path("/home/jared/getdown")
PYPI_JSON = "https://pypi.org/pypi/yt-dlp/json"
NO_PROXY_DEFAULT = "localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def load_env_file(path: Path) -> None:
    """Load simple KEY=VALUE lines without echoing values."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


def setup_proxy(repo: Path, env_file: Path | None) -> None:
    if env_file is not None:
        load_env_file(env_file)
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    merged = ",".join(part for part in (existing, NO_PROXY_DEFAULT) if part)
    os.environ["NO_PROXY"] = merged
    os.environ["no_proxy"] = merged


def version_key(version: str) -> tuple:
    """Sort version strings without requiring packaging."""
    parts = re.findall(r"\d+|[a-zA-Z]+", version)
    key = []
    for part in parts:
        key.append((0, int(part)) if part.isdigit() else (1, part.lower()))
    return tuple(key)


def public_key(value: str) -> tuple:
    match = re.match(r"[\d.]+", value)
    numbers = (match.group(0) if match else value).strip(".").split(".")
    return tuple(int(part) for part in numbers if part.isdigit())


def same_version(left: str, right: str) -> bool:
    """Compare release numbers, ignoring nightly suffixes and zero padding.

    yt-dlp reports ``2026.12.08.232658`` for the wheel whose PyPI version is
    ``2026.12.8.232658.dev0``, so compare only the leading numeric components.
    """

    return public_key(left) == public_key(right)


def canonical_version(version: str, releases: dict) -> str:
    """Return the exact PyPI release name for a user-supplied version."""
    published = releases.get("releases", {})
    if version in published:
        return version
    key = public_key(version)
    matches = [candidate for candidate in published if public_key(candidate) == key]
    if matches:
        return max(matches, key=version_key)
    return version


def fetch_releases() -> dict:
    request = urllib.request.Request(
        PYPI_JSON, headers={"User-Agent": "xscrape-ytdlp-upgrade/1.0"}
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.load(response)


def installed_version(python: Path) -> str | None:
    code = "import yt_dlp; print(yt_dlp.version.__version__)"
    result = subprocess.run(
        [str(python), "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def choose_target(releases: dict, channel: str) -> str:
    if channel == "stable":
        return releases["info"]["version"]
    all_versions = [v for v in releases.get("releases", {}) if v]
    if not all_versions:
        raise SystemExit("PyPI returned no yt-dlp releases")
    return max(all_versions, key=version_key)


def post_reload(url: str, force: bool) -> tuple[bool, str]:
    if force:
        url = f"{url}{'&' if '?' in url else '?'}force=1"
    request = urllib.request.Request(url, data=b"", method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return True, f"HTTP {response.status}: {response.read(300).decode(errors='replace')}"
    except urllib.error.HTTPError as exc:
        body = exc.read(500).decode(errors="replace")
        return False, f"HTTP {exc.code}: {body}"
    except Exception as exc:  # noqa: BLE001 - report, do not traceback
        return False, f"{type(exc).__name__}: {exc}"


def daemon_status(status_url: str) -> dict | None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(status_url, timeout=10) as response:
            return json.load(response)
    except Exception:  # noqa: BLE001 - status may be unavailable
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--getdown", type=Path, default=DEFAULT_GETDOWN)
    parser.add_argument("--venv", type=Path, default=None,
                        help="virtualenv path (default: <getdown>/.venv)")
    parser.add_argument("--channel", choices=("stable", "nightly"), default="stable")
    parser.add_argument("--version", help="explicit yt-dlp version to install")
    parser.add_argument("--env-file", type=Path,
                        help="proxy env file (default: <repo>/.env.dev if present)")
    parser.add_argument("--dry-run", action="store_true",
                        help="resolve and print the target version only")
    parser.add_argument("--no-reload", action="store_true",
                        help="do not ask the getdown daemon to reload")
    parser.add_argument("--force-reload", action="store_true",
                        help="reload even when downloads are running (interrupts and requeues them)")
    parser.add_argument("--reload-url", default=os.environ.get(
        "GETDOWN_RELOAD_URL", "http://127.0.0.1:7093/api/reload-plugins"))
    parser.add_argument("--state-file", type=Path, default=None,
                        help="where to record the last upgrade "
                             "(default: <repo>/logs/ytdlp-upgrade-last.json)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo = repo_root()
    env_file = args.env_file
    if env_file is None:
        candidate = repo / ".env.dev"
        env_file = candidate if candidate.is_file() else None
    setup_proxy(repo, env_file)

    venv = args.venv or (args.getdown / ".venv")
    python = venv / "bin" / "python"
    if not python.is_file():
        raise SystemExit(f"not a virtualenv python: {python}")

    before = installed_version(python)
    releases = fetch_releases()
    target = canonical_version(args.version, releases) if args.version else choose_target(releases, args.channel)

    summary = {
        "venv": str(venv),
        "channel": args.channel,
        "before": before,
        "target": target,
        "installed": False,
        "reload": "skipped",
    }

    if before and same_version(before, target):
        print(f"yt-dlp is already {target} in {venv}")
        summary["installed"] = True
        summary["reload"] = "not-needed"
        if args.json:
            print(json.dumps(summary, indent=2))
        return 0

    if args.dry_run:
        print(f"would install yt-dlp {target} (currently {before or 'unknown'}) in {venv}")
        summary["reload"] = "dry-run"
        if args.json:
            print(json.dumps(summary, indent=2))
        return 0

    cmd = [str(python), "-m", "pip", "install", "--upgrade", f"yt-dlp=={target}"]
    print(f"installing yt-dlp {target} (currently {before or 'unknown'}) in {venv}")
    result = subprocess.run(cmd, timeout=600)
    if result.returncode != 0:
        raise SystemExit(f"pip install failed with exit code {result.returncode}")

    after = installed_version(python)
    summary["after"] = after
    summary["installed"] = bool(after and same_version(after, target))
    print(f"installed version: {after}")

    if not summary["installed"]:
        raise SystemExit(f"expected {target}, found {after}")
    if after and before and same_version(after, before):
        summary["reload"] = "not-needed"
    elif not args.no_reload:
        status_url = args.reload_url.rsplit("/api/", 1)[0] + "/api/status"
        status = daemon_status(status_url)
        running = 0
        if status:
            counts = status.get("counts") or {}
            running = int(counts.get("RUNNING") or 0)
            if not running:
                running = int(status.get("active_workers") or 0)
        if running and not args.force_reload:
            summary["reload"] = "deferred"
            print(
                f"getdown has {running} running download(s); not reloading. "
                "Re-run with --force-reload or wait for the queue to drain."
            )
        else:
            ok, detail = post_reload(args.reload_url, args.force_reload)
            summary["reload"] = "ok" if ok else "failed"
            summary["reload_detail"] = detail
            print(f"getdown reload: {detail}")
            if not ok:
                print("the new yt-dlp will not be used until getdown restarts")

    state_file = args.state_file or (repo / "logs" / "ytdlp-upgrade-last.json")
    write_state(summary, state_file)

    if args.json:
        print(json.dumps(summary, indent=2))
    return 0


def write_state(summary: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
