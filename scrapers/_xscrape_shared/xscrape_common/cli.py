# SPDX-License-Identifier: AGPL-3.0-or-later
"""Minimal Stash script CLI runner used by studio scrapers."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Dict, Optional, Sequence

from .index import run_index_cli


def run_stash_cli(handlers: Dict[str, Callable[[Dict[str, Any]], Any]],
                  *, script_file: str,
                  search_actions: Sequence[str] = (),
                  normaliser: Optional[Callable[[Any], Any]] = None,
                  argv: Optional[Sequence[str]] = None) -> int:
    """Run ``--stash <operation>`` protocol or ``--index`` discovery."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, script_file)
    if index_result is not None:
        return index_result
    parser = argparse.ArgumentParser(
        description="Scrape metadata for Stash script scrapers.")
    parser.add_argument("--stash", required=True, choices=sorted(handlers))
    args = parser.parse_args(arguments)
    try:
        payload = json.load(sys.stdin)
    except ValueError as error:
        print("ERROR: invalid Stash input JSON: {}".format(error),
              file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("ERROR: Stash input must be a JSON object", file=sys.stderr)
        return 1
    is_search = args.stash in set(search_actions) or args.stash.endswith("ByName")
    try:
        result = handlers[args.stash](payload)
    except Exception as error:  # keep Stash batches alive on scraper failures
        print("ERROR: operation {} failed: {}".format(args.stash, error),
              file=sys.stderr)
        result = None
    if result is None:
        result = [] if is_search else {}
    if normaliser is not None:
        result = normaliser(result)
    print(json.dumps(result, ensure_ascii=False))
    return 0
