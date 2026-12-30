#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Max-Hardcore scene pages."""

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
from xscrape_common.index import run_index_cli
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://max-hardcore.com"
SITE_HOSTS = {"max-hardcore.com", "www.max-hardcore.com"}
PREVIEW_PREFIX_RE = re.compile(
    r"^(?:(?:FREE|MOVIE|SCENE)\s+)?PREVIEW\s*[-–—:]\s*", re.I)
ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")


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
    return "/video/" in path.lower()


def _clean_title(value: str) -> str:
    title = clean_text(value)
    title = PREVIEW_PREFIX_RE.sub("", title).strip()
    return title


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _date_from_tree(tree: Any) -> str:
    for xpath in (
            "//time/@datetime",
            "//meta[@property='video:release_date']/@content",
            "//meta[@property='article:published_time']/@content"):
        value = first_attr(tree, [xpath])
        parsed = _parse_date(value)
        if parsed:
            return parsed
    for node in tree.xpath('//*[contains(@class,"calendar")]'):
        container = node
        for _ in range(4):
            container = container.getparent()
            if container is None:
                break
            match = ISO_DATE_RE.search(clean_text(container.text_content()))
            if match:
                return match.group(1)
    return ""


def _performers(tree: Any) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//ul[contains(@class,"tag-list")]//a[contains(@href,"/pornstars/")]'):
        name = normalise_performer_name(clean_text(anchor.text_content()))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        results.append(performer)
    return results


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    raw_title = first_text(tree, [
        '//h1[contains(@class,"mhead__h")]',
        "//h1",
        "//header//h1",
    ])
    title = _clean_title(raw_title)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if not canonical and url:
        canonical = _normalise(url)
    if canonical:
        result["urls"] = [canonical]
    details = first_text(tree, [
        '//div[contains(@class,"description__inner")]',
    ])
    if details:
        result["details"] = details
    date = _date_from_tree(tree)
    if date:
        result["date"] = date
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//div[contains(@class,"preview-thumbs")]//img/@src',
        '//img[contains(@class,"mmedias__img")]/@src',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio_name = first_text(tree, [
        '//meta[@name="author"]/@content',
    ])
    result["studio"] = {
        "name": re.sub(r"\.com$", "", studio_name, flags=re.I)
        if studio_name else "Max-Hardcore"
    }
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    tags = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//ul[contains(@class,"tag-list")]//a[contains(@href,"/channels/")]')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="maxhardcore", timeout=40.0)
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
    return run_stash_cli(
        handlers, script_file=__file__, normaliser=_stash_result,
        argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
