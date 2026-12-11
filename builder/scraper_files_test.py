#!/usr/bin/env python3
"""Run local media filenames through Stash scene scrapers and record results.

Read-only: uses ``scrapeSingleScene`` with a scene fragment title, just like
Stash's file/fragment scraping.  It does not create or update scenes.

Example:

    python3 builder/scraper_files_test.py \
      --collection --concurrency 6 --timeout 45 \
      "/data/media/Adult/2026/2026/Some File.mp4" ...
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
sys.path.insert(0, str(ROOT / "tools"))

from local_env import load_local_env  # noqa: E402

load_local_env()

DEFAULT_URL = os.environ.get("STASH_GRAPHQL_URL", "http://127.0.0.1:9999/graphql")
LOG_DIR = Path(os.environ.get("SCRAPER_LOG_DIR", ROOT / "logs")) / "tests"
EXCLUDE_DIRS = {"logs", "builder", "tools", ".local", ".community-backup"}

GRAPHQL_QUERY = """
query($id: ID!, $input: ScrapeSingleSceneInput!) {
  scrapeSingleScene(source: {scraper_id: $id}, input: $input) {
    title
    code
    date
    urls
    studio { name }
    performers { name }
  }
}
"""


def graphql(url: str, query: str, variables: Dict[str, Any],
            timeout: float) -> Dict[str, Any]:
    data = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return {"errors": [{"message": f"HTTP {exc.code}"}]}
    except Exception as exc:
        return {"errors": [{"message": repr(exc)}]}


def list_scene_scrapers(url: str) -> List[Dict[str, str]]:
    result = graphql(url, "{ listScrapers(types:[SCENE]) { id name } }", {},
                     timeout=30)
    if result.get("errors"):
        raise SystemExit("could not list scrapers: " +
                         json.dumps(result["errors"]))
    return result["data"]["listScrapers"]


def collection_ids(include_legacy: bool = False) -> set[str]:
    ids = set()
    for path in PACKAGES.iterdir():
        if not path.is_dir() or path.name in EXCLUDE_DIRS:
            continue
        if path.name.startswith("."):
            continue
        if path.name.endswith("-legacy") and not include_legacy:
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


def file_title(path: str) -> str:
    name = os.path.basename(path)
    name = re.sub(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "",
                  name)
    return name.strip()


def run_one(url: str, scraper_id: str, path: str, title: str,
            timeout: float) -> Dict[str, Any]:
    variables = {
        "id": scraper_id,
        "input": {"scene_input": {"title": title}},
    }
    started = time.monotonic()
    result = graphql(url, GRAPHQL_QUERY, variables, timeout=timeout)
    elapsed = time.monotonic() - started
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    # Script scrapers often return "{}" when they found no match; that is not
    # a real hit, even though Stash returns it as one scene object.
    real_scenes = [
        scene for scene in scenes
        if isinstance(scene, dict)
        and (scene.get("title") or scene.get("urls") or scene.get("code"))
    ]
    errors = result.get("errors") or []
    record: Dict[str, Any] = {
        "file": path,
        "title": title,
        "scraper": scraper_id,
        "seconds": round(elapsed, 3),
        "hits": len(real_scenes),
        "raw_hits": len(scenes),
        "timed_out": elapsed >= timeout - 0.5 and not real_scenes,
        "error": (errors[0].get("message") if errors else ""),
        "top": None,
    }
    if real_scenes:
        first = real_scenes[0]
        record["top"] = {
            "title": first.get("title"),
            "code": first.get("code"),
            "date": first.get("date"),
            "urls": first.get("urls"),
            "studio": (first.get("studio") or {}).get("name"),
            "performers": [p.get("name") for p in first.get("performers") or []],
        }
    return record


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="Media files to test")
    parser.add_argument("--collection", action="store_true",
                        help="Only scrapers declared in this repository")
    parser.add_argument("--include-legacy", action="store_true",
                        help="Include *-legacy alias ids in --collection")
    parser.add_argument("--scrapers",
                        help="Comma-separated scraper ids (default: all)")
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--url", default=DEFAULT_URL)
    args = parser.parse_args(argv)

    missing = [path for path in args.files if not os.path.isfile(path)]
    if missing:
        print("Missing files:", *missing, sep="\n  ", file=sys.stderr)
        return 1

    scrapers = list_scene_scrapers(args.url)
    ids = [scraper["id"] for scraper in scrapers]
    if args.scrapers:
        wanted = {item.strip() for item in args.scrapers.split(",")}
        ids = [scraper_id for scraper_id in ids if scraper_id in wanted]
    if args.collection:
        allowed = collection_ids(include_legacy=args.include_legacy)
        ids = [scraper_id for scraper_id in ids if scraper_id in allowed]
    if not ids:
        print("No matching scene scrapers.", file=sys.stderr)
        return 1

    tasks = []
    for path in args.files:
        title = file_title(path)
        for scraper_id in ids:
            tasks.append((scraper_id, path, title))

    workers = args.concurrency if args.concurrency > 0 else len(tasks)
    workers = max(1, min(workers, len(tasks)))
    started = time.monotonic()
    records: List[Dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(run_one, args.url, scraper_id, path, title,
                        args.timeout)
            for scraper_id, path, title in tasks
        ]
        for future in concurrent.futures.as_completed(futures):
            records.append(future.result())
    wall = time.monotonic() - started

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = LOG_DIR / f"files-{stamp}.jsonl"
    with out_path.open("w", encoding="utf-8") as handle:
        for record in sorted(records, key=lambda r: (r["file"], r["scraper"])):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"Files: {len(args.files)}  scrapers: {len(ids)}  "
          f"requests: {len(tasks)}  concurrency: {workers}  wall: {wall:.1f}s")
    print(f"Results: {out_path}\n")

    for path in args.files:
        rows = [r for r in records if r["file"] == path]
        hits = [r for r in rows if r["hits"]]
        errors = [r for r in rows if r["error"]]
        timeouts = [r for r in rows if r["timed_out"]]
        print(f"== {os.path.basename(path)}")
        print(f"   title: {file_title(path)}")
        print(f"   tried={len(rows)} hits={len(hits)} "
              f"errors={len(errors)} timeouts={len(timeouts)}")
        for row in sorted(hits, key=lambda r: r["seconds"])[:8]:
            top = row["top"] or {}
            print(f"   HIT  {row['scraper']:24} {row['seconds']:6.2f}s  "
                  f"{top.get('title')}")
        for row in sorted(rows, key=lambda r: r["seconds"], reverse=True)[:3]:
            if row["error"] or row["timed_out"]:
                print(f"   SLOW {row['scraper']:24} {row['seconds']:6.2f}s  "
                      f"{row['error'][:100]}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
