#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for HDPorn."""

from __future__ import annotations

import datetime as dt
import json
import re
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
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://hdporn.com"
SITE_HOSTS = {"hdporn.com", "www.hdporn.com"}
STUDIO_NAME = "HD Porn"
LISTING_PREFIXES = (
    "/search", "/tag", "/tags", "/category", "/categories", "/pornstar",
    "/pornstars", "/model", "/models", "/login", "/register", "/account",
    "/upload", "/privacy", "/terms", "/dmca", "/contact", "/about",
)
STYLE_URL_RE = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", re.I)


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
    path = urllib.parse.urlsplit(_normalise(url)).path or "/"
    if path == "/" or not path.strip("/"):
        return False
    lowered = path.lower()
    return not any(lowered.startswith(prefix) for prefix in LISTING_PREFIXES)


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", text)
    if match:
        return match.group(1)
    text = re.sub(r"\s+\d{1,2}:\d{2}(?::\d{2})?$", "", text).strip()
    for fmt in (
            "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
            "%d %B %Y", "%d %b %Y", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _ld_objects(tree: Any) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for text in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            continue
        stack: List[Any] = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                objects.append(item)
                for value in item.values():
                    if isinstance(value, (dict, list)):
                        stack.append(value)
    return objects


def _date_from_tree(tree: Any) -> str:
    for value in (
            first_attr(tree, [
                '//meta[@property="video:release_date"]/@content',
                '//meta[@property="article:published_time"]/@content',
                '//meta[@name="date"]/@content',
                '//time/@datetime',
            ]),
            first_text(tree, ['//time']),
            first_text(tree, [
                '//*[contains(@class,"video-date")]',
                '//*[contains(@class,"date-added")]',
                '//*[contains(@class,"release-date")]',
                '//span[contains(@class,"date")]',
                '//div[contains(@class,"date")]',
            ])):
        parsed = _parse_date(value)
        if parsed:
            return parsed
    for obj in _ld_objects(tree):
        for key in ("uploadDate", "datePublished", "dateCreated"):
            parsed = _parse_date(obj.get(key))
            if parsed:
                return parsed
    return ""


def _image_from_tree(tree: Any) -> str:
    style = first_attr(tree, [
        '//div[contains(@class,"video_image")]/@style',
        '//*[contains(@class,"video_image")]/@style',
    ])
    if style:
        match = STYLE_URL_RE.search(style)
        if match:
            raw = match.group(1).strip()
            archived = re.match(r"^/web/(\d+im_/https?:.+)$", raw)
            if archived:
                return "http://web.archive.org/web/" + archived.group(1)
            return absolute_url(BASE, raw)
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="twitter:image"]/@content',
    ])
    if image:
        return absolute_url(BASE, image)
    return ""


def _performers(tree: Any) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//li/span/a | //a[contains(@href,"/pornstars/")] '
        '| //a[contains(@href,"/pornstar/")] '
        '| //a[contains(@href,"/models/")]')
    for anchor in anchors:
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
    title = first_text(tree, ["//h1"])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ])
    if not canonical and url:
        canonical = _normalise(url)
    if canonical:
        result["urls"] = [canonical]
    paragraphs = tree.xpath('//span[@class="desc"]/p') or tree.xpath(
        '//span[contains(@class,"desc")]/p') or tree.xpath(
        '//div[contains(@class,"description")]//p')
    details = "\n\n".join(
        text for text in (clean_text(node.text_content())
                          for node in paragraphs) if text)
    if not details:
        details = first_text(tree, [
            '//span[contains(@class,"desc")]',
            '//div[contains(@class,"description")]',
        ])
    if details:
        result["details"] = details
    date = _date_from_tree(tree)
    if date:
        result["date"] = date
    image = _image_from_tree(tree)
    if image:
        result["image"] = image
    studio_name = first_text(tree, ['//meta[@name="author"]/@content'])
    result["studio"] = {
        "name": ("HD Porn" if not studio_name
                 or "hdporn" in studio_name.casefold() else studio_name)
    }
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    tags = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//div[@class="tagLinks"]/span/a '
            '| //div[contains(@class,"tagLinks")]//a')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="hdporn", timeout=40.0)
    except WebError:
        return {}
    return parse_scene(markup, url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search/" + urllib.parse.quote_plus(text) + "/"
    try:
        markup = get_text(url, site="hdporn", timeout=40.0)
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath("//a[@href]"):
        target = absolute_url(BASE, anchor.get("href"))
        if not target or target in seen or not is_scene_url(target):
            continue
        image = ""
        images = anchor.xpath(".//img")
        if images:
            img = images[0]
            image = absolute_url(BASE, img.get("src") or
                                 img.get("data-src") or "")
            title = clean_text(img.get("alt") or img.get("title") or "")
        else:
            title = ""
        if not title:
            title = clean_text(anchor.get("title") or anchor.text_content())
        if not title:
            continue
        seen.add(target)
        card: Dict[str, Any] = {"title": title, "urls": [target]}
        if image:
            card["image"] = image
        results.append(card)
        if len(results) >= limit:
            break
    return results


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
    query = str(payload.get("title") or payload.get("name") or "").strip()
    if not query:
        return {}
    results = search_scenes(query)
    if not results:
        return {}
    best = pick_best(results, query, keys=("title",)) or results[0]
    for url in best.get("urls") or []:
        full = fetch_scene(url)
        if full:
            return full
    return best


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(
        handlers, script_file=__file__,
        search_actions=("sceneByName",),
        normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
