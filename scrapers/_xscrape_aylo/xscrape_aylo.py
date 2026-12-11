#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared Stash runtime for xscrape's Aylo-network site packages.

Aylo sites expose a common catalogue API but differ in URL shapes, studio
names and the domain that should be written back to Stash.  This module keeps
the shared dispatch in one place; each site package is a thin entry point that
selects its configuration from :mod:`aylo_sites`.

The community ``AyloAPI`` helper supplies token discovery and API parsing.
Stash only puts that helper on ``sys.path`` for community scrapers, so the
directory is added explicitly for local xscrape packages.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from aylo_sites import SiteConfig, get_site


def _bootstrap_paths() -> None:
    here = Path(__file__).resolve()
    candidates = [here.parent] + list(here.parents)

    for base in candidates:
        community = base / "community"
        if (community / "AyloAPI").is_dir():
            if str(community) not in sys.path:
                sys.path.insert(0, str(community))
            break

    for base in candidates:
        shared = base / "_xscrape_shared"
        if (shared / "xscrape_common").is_dir():
            if str(shared) not in sys.path:
                sys.path.insert(0, str(shared))
            break


_bootstrap_paths()

from xscrape_common.index import run_index_cli  # noqa: E402

# The thin site wrappers import this module before their AyloAPI/py_common
# imports. Handle --index here so the CLI works without the community helpers.
if (Path(sys.argv[0]).name.endswith("_scraper.py")
        and "--index" in sys.argv[1:]):
    _index_package = Path(sys.argv[0]).resolve().parent
    _index_result = run_index_cli(
        None, Path(__file__).resolve(), package_dir=_index_package)
    if _index_result is not None:
        raise SystemExit(_index_result)

from AyloAPI.scrape import (  # noqa: E402
    gallery_from_fragment,
    gallery_from_url,
    movie_from_url,
    performer_from_fragment,
    performer_from_url,
    performer_search,
    scene_from_fragment,
    scene_from_url,
    scene_search,
)
from py_common import log  # noqa: E402

try:  # The shared helper is installed as a package dependency.
    from xscrape_common.tags import normalise_tag_list
except Exception:  # pragma: no cover - keeps standalone use working
    normalise_tag_list = None


STASH_ACTIONS = (
    "galleryByURL",
    "galleryByFragment",
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
    "groupByURL",
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")
SCENE_RESULT_ACTIONS = (
    "galleryByURL",
    "galleryByFragment",
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
)


def _clean_fragment(payload: Dict[str, Any], config: SiteConfig) -> Dict[str, Any]:
    fragment = config.prepare_fragment(payload)
    # AyloAPI logs ``fragment['id']``; Stash omits it for query fragments.
    if isinstance(fragment, dict) and "id" not in fragment:
        fragment = {**fragment, "id": ""}
    return fragment


def _accept(config: SiteConfig, action: str, result: Any) -> Any:
    if config.accept is None or action not in SCENE_RESULT_ACTIONS:
        return result
    if isinstance(result, list):
        return [item for item in result if config.accept(item)]
    if result is not None and not config.accept(result):
        return None
    return result


def run_action(config: SiteConfig, action: str, payload: Dict[str, Any]) -> Any:
    fragment = _clean_fragment(payload, config)
    url = config.prepare_url(str(payload.get("url") or ""))
    name = str(payload.get("name") or "")

    if action == "galleryByURL":
        result = gallery_from_url(url, postprocess=config.postprocess) if url else None
    elif action == "galleryByFragment":
        result = gallery_from_fragment(
            fragment,
            search_domains=list(config.domains),
            postprocess=config.postprocess,
        )
    elif action == "sceneByURL":
        result = scene_from_url(url, postprocess=config.postprocess) if url else None
    elif action == "sceneByName":
        result = (
            scene_search(
                name,
                search_domains=list(config.domains),
                postprocess=config.postprocess,
            )
            if name
            else []
        )
    elif action in ("sceneByFragment", "sceneByQueryFragment"):
        result = scene_from_fragment(
            fragment,
            search_domains=list(config.domains),
            postprocess=config.postprocess,
        )
    elif action == "performerByURL":
        result = (
            performer_from_url(url, postprocess=config.postprocess)
            if url
            else None
        )
    elif action == "performerByName":
        result = (
            performer_search(
                name,
                search_domains=list(config.domains),
                postprocess=config.postprocess,
            )
            if name
            else []
        )
    elif action == "performerByFragment":
        result = performer_from_fragment(
            fragment,
            search_domains=list(config.domains),
            postprocess=config.postprocess,
        )
    elif action == "groupByURL":
        if not config.group:
            log.error(f"{config.name} does not expose groups")
            result = None
        else:
            result = movie_from_url(url, postprocess=config.postprocess) if url else None
    else:
        log.error(f"Unsupported operation: {action}")
        result = None

    return _accept(config, action, result)


def _normalise_tags(value: Any) -> Any:
    if normalise_tag_list is None:
        return value
    return normalise_tag_list(value)


def stash_result(value: Any) -> Any:
    """Return a Stash-compatible fragment.

    Renames the deprecated single ``url`` key to ``urls`` and normalises tag
    names at the package boundary, matching the other xscrape Aylo package.
    """
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tags(item)
                continue
            result[key] = stash_result(item)
        return result
    if isinstance(value, list):
        return [stash_result(item) for item in value]
    return value


def main_for(key: str, argv: Optional[list] = None) -> int:
    package_dir = Path(__file__).resolve().parents[1] / key
    _index_result = run_index_cli(
        argv, Path(__file__).resolve(), package_dir=package_dir)
    if _index_result is not None:
        return _index_result

    config = get_site(key)
    parser = argparse.ArgumentParser(
        description=f"Scrape {config.name} metadata for Stash script scrapers.")
    parser.add_argument(
        "--stash",
        required=True,
        choices=STASH_ACTIONS,
        help="Stash operation to run; reads a JSON fragment on stdin",
    )
    args = parser.parse_args(argv)

    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        log.error(f"Invalid Stash input JSON: {error}")
        return 1
    if not isinstance(payload, dict):
        log.error("Stash input must be a JSON object")
        return 1

    try:
        result = run_action(config, args.stash, payload)
    except Exception as error:  # keep Stash batch runs alive
        log.error(f"Operation {args.stash} failed: {error}")
        result = None

    if result is None:
        result = [] if args.stash in SEARCH_ACTIONS else {}
    print(json.dumps(stash_result(result)))
    return 0
