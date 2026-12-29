#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AbbyWinters public scene pages."""

from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.cli import run_stash_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, all_texts, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.abbywinters.com"
LISTING_PREFIXES = (
    "/amateurs/", "/fetish", "/browse/", "/login", "/register", "/account",
    "/search", "/cart", "/faq",
)
SKIP_SEGMENTS = {"", "amateurs", "fetish", "search", "login", "register"}


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in ("abbywinters.com", "www.abbywinters.com")


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(url).path
    if any(path.startswith(prefix) for prefix in LISTING_PREFIXES):
        return False
    segments = [part for part in path.split("/") if part]
    if len(segments) < 2:
        return False
    return segments[0] not in SKIP_SEGMENTS


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//div[starts-with(@class,'page-heading')]/div/h1",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//td//a[contains(@href,"/nude_girl/")]'):
        name = " ".join(anchor.text_content().split())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    date_text = first_text(tree, [
        "//th[normalize-space()='Release date']/following-sibling::td[1]",
    ])
    date_text = date_text.replace("\xa0", " ")
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            result["date"] = dt.datetime.strptime(
                date_text.strip(), fmt).strftime("%Y-%m-%d")
            break
        except ValueError:
            continue
    details = first_text(tree, [
        "//div[contains(@class,'description')]",
    ])
    if details:
        result["details"] = details
    image = first_attr(tree, [
        "//div[contains(@class,'video-player-container')]/@data-poster",
        "//img[contains(@class,'img-responsive')]/@src",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    shoot_link = first_attr(tree, [
        "//a[contains(@href,'#shoot-images')]/@href",
    ])
    tag_match = re.match(
        r"^https?://[^/]+/[^/]+/([^/]+)/[^/#]+", shoot_link or "")
    if tag_match:
        result["tags"] = normalise_tag_list([tag_match.group(1)])
    result["studio"] = {"name": "AbbyWinters"}
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="abbywinters")
    except WebError:
        return {}
    return parse_scene(markup, url)


def _urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(v).strip() for v in value if str(v).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    return {}


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
