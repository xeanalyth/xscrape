import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

# The index CLI only needs the stdlib shared helper. Handle it before the
# Stash-only AyloAPI/py_common dependencies are imported so the script also
# runs from a plain shell.
if __name__ == "__main__":
    _index_result = run_index_cli(None, __file__)
    if _index_result is not None:
        raise SystemExit(_index_result)

# Stash injects the community helper directory for community scrapers. Local
# packages live under me/, so add the shared community helpers explicitly.
_here = Path(__file__).resolve()
for _base in (_here.parent, _here.parents[1], _here.parents[2]):
    _community = _base / "community"
    if (_community / "AyloAPI").is_dir():
        sys.path.insert(0, str(_community))
        break

from AyloAPI import domains as aylo_domains
from AyloAPI.scrape import (
    gallery_from_fragment,
    gallery_from_url,
    performer_from_fragment,
    performer_from_url,
    performer_search,
    scene_from_fragment,
    scene_from_url,
    scene_search,
)
from py_common import log
from py_common.util import dig, replace_all, replace_at

# sexyhub.com currently serves an anti-bot challenge and does not expose the
# instance_token cookie. The brand shares tokens with its studio domains, so
# reuse the Dane Jones token for sexyhub URLs.
_original_site_name = aylo_domains.site_name


def _site_name(url: str) -> str:
    name = _original_site_name(url)
    return "danejones" if name == "sexyhub" else name


aylo_domains.site_name = _site_name


def sexyhub(obj: Any, _) -> Any:
    replacement = None
    match dig(obj, "studio", "name"):
        case "Dane Jones":
            replacement = "danejones.com"
        case "Lesbea":
            replacement = "lesbea.com"
        case _:
            replacement = "sexyhub.com"

    # All SexyHub performer URLs use /modelprofile/ instead of the standard /model/
    # and some studios have their own domains
    fixed = replace_all(
        obj,
        "urls",
        lambda x: x.replace("/model/", "/modelprofile/").replace(
            "sexyhub.com", replacement
        ),
    )
    fixed = replace_at(
        fixed,
        "studio",
        "parent",
        "name",
        replacement=lambda name: "Sexy Hub" if name == "SexyHub" else name,
    )

    return fixed


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


STASH_ACTIONS = (
    "galleryByURL",
    "galleryByFragment",
    "sceneByURL",
    "sceneByFragment",
    "sceneByQueryFragment",
    "sceneByName",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")


def stash_action(action: str, payload: dict, domains: list[str]):
    match action, payload:
        case "galleryByURL", {"url": url} if url:
            return gallery_from_url(url, postprocess=sexyhub)
        case "galleryByFragment", payload:
            return gallery_from_fragment(
                payload, search_domains=domains, postprocess=sexyhub
            )
        case "sceneByURL", {"url": url} if url:
            return scene_from_url(url, postprocess=sexyhub)
        case "sceneByName", {"name": name} if name:
            return scene_search(name, search_domains=domains, postprocess=sexyhub)
        case "sceneByFragment" | "sceneByQueryFragment", payload:
            # AyloAPI logs ``fragment['id']``; Stash omits it for title-only
            # query fragments, so supply an empty id (the shared
            # ``_xscrape_aylo`` dispatcher does the same).
            if "id" not in payload:
                payload = {**payload, "id": ""}
            return scene_from_fragment(
                payload, search_domains=domains, postprocess=sexyhub
            )
        case "performerByURL", {"url": url} if url:
            return performer_from_url(url, postprocess=sexyhub)
        case "performerByFragment", payload:
            return performer_from_fragment(
                payload, search_domains=domains, postprocess=sexyhub
            )
        case "performerByName", {"name": name} if name:
            return performer_search(
                name, search_domains=domains, postprocess=sexyhub
            )
        case _:
            log.error(f"Operation: {action}, arguments: {json.dumps(payload)}")
            return None


def main(argv=None):
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    parser = argparse.ArgumentParser(
        description="Scrape Sexy Hub metadata for Stash script scrapers."
    )
    parser.add_argument(
        "--stash",
        required=True,
        choices=STASH_ACTIONS,
        help="Stash operation to run; reads a JSON fragment on stdin",
    )
    args = parser.parse_args(argv)

    # Do not search the sexyhub.com domain directly: the token is shared via
    # the danejones/lesbea domains and sexyhub.com is currently challenge-gated.
    domains = ["danejones", "lesbea"]

    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        log.error(f"Invalid Stash input JSON: {e}")
        return 1
    if not isinstance(payload, dict):
        log.error("Stash input must be a JSON object")
        return 1

    try:
        result = stash_action(args.stash, payload, domains)
    except Exception as e:  # keep Stash batches alive on scraper failures
        log.error(f"Operation {args.stash} failed: {e}")
        result = None

    if result is None:
        result = [] if args.stash in SEARCH_ACTIONS else {}
    print(json.dumps(_stash_result(result)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
