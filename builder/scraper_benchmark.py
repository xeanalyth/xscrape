#!/usr/bin/env python3
"""Benchmark Stash scene scrapers and tune queue timeouts/concurrency.

This talks to the same Stash GraphQL endpoint the queue uses and runs a
``scrapeSingleScene`` request per scraper, with a configurable concurrency
limit.  It is deliberately read-only: it never writes to Stash.

Examples:

    # Every installed scene scraper, 6 at a time, 90s deadline
    python3 builder/scraper_benchmark.py --query "Taylor Rain Double The Pleasure"

    # Only the collection scrapers
    python3 builder/scraper_benchmark.py --collection \
        --query "Taylor Rain Double The Pleasure"

    # A specific list, with no concurrency limit
    python3 builder/scraper_benchmark.py --query "..." \
        --scrapers kink,xfeed,someporn --concurrency 0

Exit status is 0 even when individual scrapers fail; use the table to decide
whether the queue's per-scraper timeout is realistic.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from local_env import load_local_env  # noqa: E402

load_local_env()

DEFAULT_URL = os.environ.get("STASH_GRAPHQL_URL", "http://127.0.0.1:9999/graphql")
PACKAGES = ROOT / "scrapers"
COLLECTION_EXCLUDE = {".community-backup", "logs", "builder", "tools", ".local"}


def graphql(url: str, query: str, variables: Optional[Dict[str, Any]] = None,
            timeout: float = 120.0) -> Dict[str, Any]:
    data = json.dumps({"query": query, "variables": variables or {}}).encode()
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return {"errors": [{"message": f"HTTP {exc.code}"}]}
    except Exception as exc:  # URLError, timeout, JSON errors
        return {"errors": [{"message": repr(exc)}]}


def list_scene_scrapers(url: str) -> List[Dict[str, str]]:
    result = graphql(url, "{ listScrapers(types:[SCENE]) { id name } }")
    if result.get("errors"):
        raise SystemExit(
            "could not list scrapers: " + json.dumps(result["errors"]))
    return result["data"]["listScrapers"]


def collection_ids() -> set[str]:
    ids = set()
    for path in PACKAGES.iterdir():
        if not path.is_dir() or path.name in COLLECTION_EXCLUDE:
            continue
        manifest = path / "manifest"
        try:
            text = manifest.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith("id:"):
                ids.add(line.split(":", 1)[1].strip().strip('"'))
                break
    return ids


def run_one(url: str, scraper_id: str, query: Optional[str],
            scene_url: Optional[str], timeout: float) -> Dict[str, Any]:
    if query is not None:
        variables = {"id": scraper_id, "input": {"query": query}}
    else:
        variables = {"id": scraper_id,
                     "input": {"scene_input": {"urls": [scene_url]}}}
    graphql_query = """
        query($id: ID!, $input: ScrapeSingleSceneInput!) {
          scrapeSingleScene(source: {scraper_id: $id}, input: $input) {
            title
            code
            date
          }
        }
    """
    started = time.monotonic()
    result = graphql(url, graphql_query, variables, timeout=timeout)
    elapsed = time.monotonic() - started
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    errors = result.get("errors") or []
    return {
        "id": scraper_id,
        "seconds": elapsed,
        "scenes": len(scenes),
        "error": (errors[0].get("message") if errors else "")[:160],
        "timed_out": elapsed >= timeout - 0.5 and not scenes,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--query", help="Title to scrape by name")
    source.add_argument("--scene-url", help="Scene URL to scrape")
    parser.add_argument("--scrapers",
                        help="Comma-separated scraper ids (default: all)")
    parser.add_argument("--collection", action="store_true",
                        help="Only ids declared in this repository")
    parser.add_argument("--concurrency", type=int, default=6,
                        help="Parallel requests; 0 means one per scraper")
    parser.add_argument("--timeout", type=float, default=90.0,
                        help="Per-scraper deadline in seconds")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    scrapers = list_scene_scrapers(args.url)
    ids = [scraper["id"] for scraper in scrapers]
    if args.scrapers:
        wanted = {item.strip() for item in args.scrapers.split(",") if item.strip()}
        ids = [scraper_id for scraper_id in ids if scraper_id in wanted]
    if args.collection:
        allowed = collection_ids()
        ids = [scraper_id for scraper_id in ids if scraper_id in allowed]
    if not ids:
        print("No matching scene scrapers.", file=sys.stderr)
        return 1

    workers = len(ids) if args.concurrency <= 0 else min(
        args.concurrency, len(ids))
    results: List[Dict[str, Any]] = []
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(run_one, args.url, scraper_id, args.query,
                        args.scene_url, args.timeout)
            for scraper_id in ids
        ]
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda item: item["seconds"], reverse=True)
    wall = time.monotonic() - started
    if args.json:
        print(json.dumps({"wall_seconds": wall, "results": results}, indent=2))
        return 0

    print(f"Scrapers: {len(results)}   concurrency: {workers}   "
          f"deadline: {args.timeout:g}s   wall: {wall:.1f}s")
    print(f"{'scraper':32} {'seconds':>8} {'scenes':>7}  result")
    for result in results:
        status = "ok" if result["scenes"] else (
            "TIMEOUT" if result["timed_out"] else "empty")
        if result["error"]:
            status += " " + result["error"]
        print(f"{result['id'][:32]:32} {result['seconds']:8.2f} "
              f"{result['scenes']:7}  {status}")

    slow = [r for r in results if r["seconds"] >= args.timeout * 0.75]
    if slow:
        print(
            f"\n{len(slow)} scraper(s) used at least 75% of the deadline. "
            "Raise --timeout or lower --concurrency in the queue.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
