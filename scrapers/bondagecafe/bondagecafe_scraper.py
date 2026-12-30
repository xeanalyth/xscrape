#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BondageCafe."""

from __future__ import annotations

import datetime as dt
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.cli import run_stash_cli
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.bondagecafe.com"
SITE_HOSTS = ("bondagecafe.com",)


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    if not path.startswith("/updates/"):
        return False
    return bool(path[len("/updates/"):].strip("/"))


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//span[contains(@class,"update_title")]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    source_url = _normalise(url)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = absolute_url(source_url or BASE, canonical or source_url)
        result["urls"] = [canonical]

    details = first_text(tree, [
        '//span[contains(@class,"latest_update_description")]',
    ])
    if details:
        result["details"] = details

    date = _parse_date(first_text(tree, [
        '//span[contains(@class,"availdate")]',
    ]))
    if date:
        result["date"] = date

    tags = normalise_tag_list([
        clean_text(anchor.text_content())
        for anchor in tree.xpath('//span[contains(@class,"update_tags")]/a')
        if clean_text(anchor.text_content())
    ])
    if tags:
        result["tags"] = tags

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//span[contains(@class,"tour_update_models")]/a'):
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE + "/", href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    image = first_attr(tree, [
        '//img[contains(@class,"large_update_thumb")]/@src',
        '//img[contains(@class,"stdimage")]/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE + "/", image)

    result["studio"] = {"name": "BondageCafe"}
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="bondagecafe")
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


def _stash_result(value: Any) -> Any:
    result = _normalise_stash_result(value)
    if isinstance(result, dict) and isinstance(result.get("tags"), list):
        result["tags"] = normalise_tag_list(result["tags"])
    return result


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
