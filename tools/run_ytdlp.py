#!/usr/bin/env python3
"""Run yt-dlp against the working-tree extractor plugins in isolation.

``--plugin-dirs`` on its own is additive: yt-dlp still loads the user plugin
directory (for example a stale installed copy under ``~/.config/yt-dlp``),
which can shadow the repository extractor.  This helper gives yt-dlp a fresh
``XDG_CONFIG_HOME`` and passes the repository ``scrapers/`` tree as the only
plugin directory.

Pass ``--no-plugins`` to run with ``YTDLP_NO_PLUGINS=1`` and no repository
plugins, for checking bundled extractor behaviour.

Examples::

    python3 tools/run_ytdlp.py -F <url>
    python3 tools/run_ytdlp.py --ytdlp ~/path/to/yt-dlp --simulate --dump-single-json <url>
    python3 tools/run_ytdlp.py --no-plugins -F <url>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
SCRAPERS = ROOT / "scrapers"


def _ytdlp_command(explicit: Optional[str]) -> List[str]:
    if explicit:
        return [explicit]
    configured = os.environ.get("XSCRAPE_YTDLP_BIN")
    if configured:
        return [configured]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    return [sys.executable, "-m", "yt_dlp"]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=True,
    )
    parser.add_argument(
        "--ytdlp",
        help="yt-dlp executable (default: XSCRAPE_YTDLP_BIN, then PATH)",
    )
    parser.add_argument(
        "--no-plugins",
        action="store_true",
        help="disable all plugin loading with YTDLP_NO_PLUGINS=1",
    )
    parser.add_argument("args", nargs=argparse.REMAINDER,
                        help="arguments passed to yt-dlp (use -- before flags)")
    known, passthrough = parser.parse_known_args(argv)
    args = list(known.args)
    if args and args[0] == "--":
        args = args[1:]
    # argparse.REMAINDER keeps leading options after our flags in passthrough.
    args = passthrough + args

    config_home = tempfile.mkdtemp(prefix="xscrape-ytdlp-config-")
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = config_home
    command = _ytdlp_command(known.ytdlp)
    if known.no_plugins:
        env["YTDLP_NO_PLUGINS"] = "1"
    else:
        env.pop("YTDLP_NO_PLUGINS", None)
        command += ["--ignore-config", "--plugin-dirs", str(SCRAPERS)]
    command += args
    try:
        return subprocess.call(command, env=env)
    except FileNotFoundError:
        print(f"yt-dlp not found: {command[0]}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    raise SystemExit(main())
