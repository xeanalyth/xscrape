import json
import sys
from pathlib import Path
from typing import Any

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
    scraper_args,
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
                # ScrapedTag has no URL field, so keep its entries clean even
                # when a site parser attached a URL to a tag.
                result[key] = [
                    {tag_key: tag_value for tag_key, tag_value in tag.items()
                     if tag_key not in ("url", "urls")}
                    if isinstance(tag, dict) else _stash_result(tag)
                    for tag in item
                ]
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    # Do not search the sexyhub.com domain directly: the token is shared via
    # the danejones/lesbea domains and sexyhub.com is currently challenge-gated.
    domains = [
        "danejones",
        "lesbea",
    ]
    op, args = scraper_args()
    result = None

    match op, args:
        case "gallery-by-url", {"url": url} if url:
            result = gallery_from_url(url, postprocess=sexyhub)
        case "gallery-by-fragment", args:
            result = gallery_from_fragment(
                args, search_domains=domains, postprocess=sexyhub
            )
        case "scene-by-url", {"url": url} if url:
            result = scene_from_url(url, postprocess=sexyhub)
        case "scene-by-name", {"name": name} if name:
            result = scene_search(name, search_domains=domains, postprocess=sexyhub)
        case "scene-by-fragment" | "scene-by-query-fragment", args:
            result = scene_from_fragment(
                args, search_domains=domains, postprocess=sexyhub
            )
        case "performer-by-url", {"url": url}:
            result = performer_from_url(url, postprocess=sexyhub)
        case "performer-by-fragment", args:
            result = performer_from_fragment(
                args, search_domains=domains, postprocess=sexyhub
            )
        case "performer-by-name", {"name": name} if name:
            result = performer_search(name, search_domains=domains, postprocess=sexyhub)
        case _:
            log.error(f"Operation: {op}, arguments: {json.dumps(args)}")
            sys.exit(1)

    if result is None:
        result = [] if op in ("scene-by-name", "performer-by-name") else {}
    print(json.dumps(_stash_result(result)))
