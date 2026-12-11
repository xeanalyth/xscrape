#!/usr/bin/env python3
"""Inspect and edit the shared xscrape cookie store.

Examples::

    python3 builder/cookies.py list
    python3 builder/cookies.py seed --url https://www.example.com/ \
        --cookie 'session=value; other=value'
    python3 builder/cookies.py seed --url https://www.example.com/ \
        --cookie /path/to/cookies.txt
    python3 builder/cookies.py export --output /tmp/cookies.txt
    python3 builder/cookies.py clear

Cookie values are credentials: the tool prints names and expiry only unless
``--show-values`` is passed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
sys.path.insert(0, str(PACKAGES / "_xscrape_shared"))

from xscrape_common.cookies import CookieStore, store_dir  # noqa: E402


def _describe(entry: Dict[str, Any], show_values: bool) -> Dict[str, Any]:
    expires = entry.get("expires")
    row = {
        "domain": entry.get("domain"),
        "name": entry.get("name"),
        "path": entry.get("path") or "/",
        "source": entry.get("source"),
        "expires": (
            time.strftime("%Y-%m-%d %H:%M", time.localtime(float(expires)))
            if expires else None
        ),
    }
    if show_values:
        row["value"] = entry.get("value")
    return row


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", help="Store directory (default: XSCRAPE_COOKIE_DIR)")
    parser.add_argument("--show-values", action="store_true",
                        help="Print cookie values (they are credentials)")
    sub = parser.add_subparsers(dest="command", required=True)

    list_parser = sub.add_parser("list", help="List stored cookies")
    list_parser.add_argument("--json", action="store_true")

    seed_parser = sub.add_parser("seed", help="Import a cookie header or file")
    seed_parser.add_argument("--url", required=True,
                             help="URL whose domain owns the cookies")
    seed_parser.add_argument("--cookie", required=True,
                             help="Cookie header, Netscape file or JSON export")

    export_parser = sub.add_parser(
        "export", help="Write a Netscape cookie file for yt-dlp")
    export_parser.add_argument("--output",
                               help="Destination (default: store/cookies.txt)")

    sub.add_parser("clear", help="Delete the stored jar")

    args = parser.parse_args(argv)
    store = CookieStore(args.dir) if args.dir else CookieStore()

    if args.command == "list":
        rows = [_describe(entry, args.show_values) for entry in store.entries()]
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            print("store: {}".format(store.directory))
            for row in rows:
                print("{domain}\t{path}\t{name}\t{source}\texpires={expires}".format(
                    **row))
        return 0

    if args.command == "seed":
        count = store.seed(args.cookie, args.url)
        print("imported {} cookie(s) into {}".format(count, store.directory))
        return 0 if count else 1

    if args.command == "export":
        source = store.cookiefile()
        destination = Path(args.output) if args.output else source
        if destination != source:
            destination.write_text(source.read_text(encoding="utf-8"),
                                   encoding="utf-8")
        print(destination)
        return 0

    store.clear()
    print("cleared {}".format(store_dir()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
