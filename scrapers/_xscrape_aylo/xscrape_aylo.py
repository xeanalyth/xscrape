#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared Stash runtime for xscrape's Aylo-network site packages.

Aylo sites expose a common catalogue API but differ in URL shapes, studio
names and the domain that should be written back to Stash.  This module keeps
the shared dispatch in one place; each site package is a thin entry point that
selects its configuration from :mod:`aylo_sites`.

The catalogue client lives in :mod:`aylo_api` and is part of this package, so
an xscrape Aylo scraper does not need the community ``AyloAPI`` helper or the
community scrapers directory on ``sys.path``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from aylo_api import (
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
from aylo_sites import SiteConfig, get_site


def _bootstrap_shared() -> None:
    """Put the sibling ``_xscrape_shared`` tree on ``sys.path``."""
    here = Path(__file__).resolve()
    for base in [here.parent] + list(here.parents):
        shared = base / "_xscrape_shared"
        if (shared / "xscrape_common").is_dir():
            if str(shared) not in sys.path:
                sys.path.insert(0, str(shared))
            return


_bootstrap_shared()

from xscrape_common.index import run_index_cli  # noqa: E402
from xscrape_common.tags import normalise_tag_list  # noqa: E402

# The thin site wrappers import this module before their own argparse setup.
# Handle --index here so the CLI works without loading a site configuration.
if (Path(sys.argv[0]).name.endswith("_scraper.py")
        and "--index" in sys.argv[1:]):
    _index_package = Path(sys.argv[0]).resolve().parent
    _index_result = run_index_cli(
        None, Path(__file__).resolve(), package_dir=_index_package)
    if _index_result is not None:
        raise SystemExit(_index_result)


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
    # The API logs fragment['id']; Stash omits it for query fragments.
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


def _url_domains(config: SiteConfig) -> tuple:
    return config.url_domains or config.domains


def run_action(config: SiteConfig, action: str, payload: Dict[str, Any]) -> Any:
    fragment = _clean_fragment(payload, config)
    url = config.prepare_url(str(payload.get("url") or ""))
    name = str(payload.get("name") or "")
    domains = list(config.domains)
    url_domains = list(_url_domains(config))
    site_key = config.key

    if action == "galleryByURL":
        result = (
            gallery_from_url(url, postprocess=config.postprocess,
                             site_key=site_key)
            if url else None
        )
    elif action == "galleryByFragment":
        result = gallery_from_fragment(
            fragment,
            search_domains=domains,
            postprocess=config.postprocess,
            url_domains=url_domains,
            site_key=site_key,
        )
    elif action == "sceneByURL":
        result = (
            scene_from_url(url, postprocess=config.postprocess,
                           site_key=site_key)
            if url else None
        )
    elif action == "sceneByName":
        result = (
            scene_search(
                name,
                search_domains=domains,
                postprocess=config.postprocess,
                site_key=site_key,
            )
            if name else []
        )
    elif action in ("sceneByFragment", "sceneByQueryFragment"):
        result = scene_from_fragment(
            fragment,
            search_domains=domains,
            postprocess=config.postprocess,
            url_domains=url_domains,
            site_key=site_key,
        )
    elif action == "performerByURL":
        result = (
            performer_from_url(
                url, postprocess=config.postprocess, site_key=site_key)
            if url else None
        )
    elif action == "performerByName":
        result = (
            performer_search(
                name,
                search_domains=domains,
                postprocess=config.postprocess,
                site_key=site_key,
            )
            if name else []
        )
    elif action == "performerByFragment":
        result = performer_from_fragment(
            fragment,
            search_domains=domains,
            postprocess=config.postprocess,
            url_domains=url_domains,
            site_key=site_key,
        )
    elif action == "groupByURL":
        if not config.group:
            _http_error("{} does not expose groups".format(config.name))
            result = None
        else:
            result = (
                movie_from_url(url, postprocess=config.postprocess,
                               site_key=site_key)
                if url else None
            )
    else:
        _http_error("unsupported operation: {}".format(action))
        result = None

    return _accept(config, action, result)


def _http_error(message: str) -> None:
    print("ERROR: {}".format(message), file=sys.stderr)


def stash_result(value: Any) -> Any:
    """Return a Stash-compatible fragment.

    Renames the deprecated single ``url`` key to ``urls`` and normalises tag
    names at the package boundary.
    """
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = normalise_tag_list(item)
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
        description="Scrape {} metadata for Stash script scrapers.".format(
            config.name))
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
        _http_error("invalid Stash input JSON: {}".format(error))
        return 1
    if not isinstance(payload, dict):
        _http_error("Stash input must be a JSON object")
        return 1

    try:
        result = run_action(config, args.stash, payload)
    except Exception as error:  # keep Stash batch runs alive
        _http_error("operation {} failed: {}".format(args.stash, error))
        result = None

    if result is None:
        result = [] if args.stash in SEARCH_ACTIONS else {}
    print(json.dumps(stash_result(result)))
    return 0
