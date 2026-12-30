#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for CuckoldWish scene pages."""

from __future__ import annotations

import datetime as dt
import json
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
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://cuckoldwish.com"
SITE_HOSTS = {"cuckoldwish.com", "www.cuckoldwish.com"}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path
    if not path.startswith("/videos/"):
        return False
    tail = path[len("/videos/"):].strip("/")
    return bool(tail) and "/" not in tail


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"(?i)(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\b", text)
    if match:
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                return dt.datetime.strptime(
                    " ".join(match.groups()), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _json_ld_description(tree: Any) -> str:
    for node in tree.xpath(
            "//script[@type='application/ld+json']"):
        try:
            data = json.loads(node.text_content())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("@type") in ("VideoObject", "WebPage"):
                for key in ("description",):
                    value = clean_text(item.get(key))
                    if value and "adult film production" not in value.lower():
                        return value
    return ""


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//h1[contains(@class,'videos__title')]",
        "//meta[@property='og:title']/@content",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or str(url or "").strip()
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]

    date_text = first_text(tree, [
        "//span[contains(@class,'videos__date')]",
    ])
    date = _parse_date(date_text)
    if date:
        result["date"] = date

    details = first_text(tree, [
        "//div[contains(@class,'video__filmDescription')]",
    ]) or _json_ld_description(tree)
    if details:
        result["details"] = details

    image = first_attr(tree, [
        "//meta[@property='og:image']/@content",
        "//meta[@name='twitter:image']/@content",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)

    result["studio"] = {"name": "Cuckoldwish"}

    tag_names: List[str] = []
    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for wrapper in tree.xpath(
            "//div[contains(@class,'video__rowWrapper')]"):
        for anchor in wrapper.xpath(".//a[@href]"):
            href = str(anchor.get("href") or "")
            text = clean_text(anchor.text_content()).strip(" ,")
            if not text:
                continue
            if "/tags/" in href or "/channels/" in href:
                tag_names.append(text)
            elif "/models/" in href:
                key = text.casefold()
                if key in seen_performers:
                    continue
                seen_performers.add(key)
                performer: Dict[str, Any] = {"name": text}
                performer["urls"] = [absolute_url(BASE, href)]
                performers.append(performer)

    tags = normalise_tag_list(tag_names)
    if tags:
        result["tags"] = tags
    if performers:
        result["performers"] = performers
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="cuckoldwish")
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
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    return {}


def _stash_result(value: Any) -> Any:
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
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
