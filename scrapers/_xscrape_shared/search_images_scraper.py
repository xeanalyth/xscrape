#!/usr/bin/env python3
"""Run a Stash scene scraper and drop images from scene-name results.

Stash eagerly downloads every image returned by ``sceneByName``.  Search
results are only used to pick one scene, and the chosen result is fetched
again by ``sceneByQueryFragment`` with its full image, so downloading 20-60
thumbnails first is wasted work.  On a proxied connection that easily pushes
a name scrape past Stash's 60-second scraper timeout.

Usage from a scraper YAML:

    sceneByName:
      action: script
      script:
        - python3
        - ../_xscrape_shared/search_images_scraper.py
        - some_scraper.py
        - --stash
        - sceneByName

The wrapper runs the child command unchanged for every other action.  It ships
in the ``_xscrape_shared`` package so every xscrape package can reach it as
``../_xscrape_shared/search_images_scraper.py``.
"""

from __future__ import annotations

import json
import subprocess
import sys


def strip_images(value):
    if isinstance(value, list):
        return [strip_images(item) for item in value]
    if isinstance(value, dict):
        # Scene images are the expensive part.  Performer/studio images in a
        # search result are also downloaded by Stash, so remove them too.
        cleaned = {key: strip_images(item) for key, item in value.items()
                   if key not in ("image", "images")}
        return cleaned
    return value


def stash_operation(args):
    """Return the operation following ``--stash``, ignoring trailing options."""
    for index, arg in enumerate(args[:-1]):
        if arg == "--stash":
            return args[index + 1]
    return None


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("usage: search_images_scraper.py <command> [args...]",
              file=sys.stderr)
        return 2
    action = stash_operation(args)
    payload = sys.stdin.buffer.read()
    try:
        proc = subprocess.run(
            [sys.executable] + args,
            input=payload,
            capture_output=True,
        )
    except FileNotFoundError as exc:
        print(f"could not run scraper: {exc}", file=sys.stderr)
        return 1

    if proc.stderr:
        sys.stderr.buffer.write(proc.stderr)
    output = proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0:
        if output:
            sys.stdout.write(output)
        return proc.returncode

    if action == "sceneByName" and output.strip():
        try:
            data = json.loads(output)
        except ValueError:
            sys.stdout.write(output)
            return 0
        sys.stdout.write(json.dumps(strip_images(data), ensure_ascii=False))
        return 0

    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
