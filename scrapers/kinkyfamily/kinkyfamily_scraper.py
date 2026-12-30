#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for KinkyFamily movie pages."""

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
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://kinkyfamily.com"
SITE_HOSTS = {"kinkyfamily.com", "www.kinkyfamily.com"}
IMAGE_SCRIPT_RE = re.compile(r"i\.src\s*=\s*'([^']+)'")
DESCRIPTION_PREFIX_RE = re.compile(r"^Description:\s*", re.I)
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
    path = urllib.parse.urlsplit(_normalise(url)).path.lower()
    return "/view_movie/" in path


def _canonical_url(url: str) -> str:
    text = _normalise(url)
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    return urllib.parse.urlunsplit((
        parts.scheme or "https", parts.netloc, parts.path, "", ""))


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    match = re.search(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
        r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
        r"Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}\b", text)
    if match:
        text = match.group(0)
    for fmt in (
            "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
            "%d %B %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(
                text.replace(",", ""), fmt.replace(",", "")).strftime(
                    "%Y-%m-%d")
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
                '//meta[@property="article:published_time"]/@content',
                '//meta[@property="video:release_date"]/@content',
                '//meta[@name="date"]/@content',
                '//time/@datetime',
            ]),
            first_text(tree, ['//time']),
            first_text(tree, [
                '//*[contains(@class,"release-date")]',
                '//*[contains(@class,"publish-date")]',
                '//*[contains(@class,"scene-date")]',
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
    image = first_attr(tree, [
        '//img[@id="tmpimage"]/@src',
        '//div[contains(@class,"player")]//img/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        return absolute_url(BASE, image)
    for text in tree.xpath('//script/text()'):
        match = IMAGE_SCRIPT_RE.search(text)
        if match:
            return absolute_url(BASE, match.group(1))
    return ""


def _tags(tree: Any) -> List[Dict[str, str]]:
    values: List[str] = []
    anchors = tree.xpath(
        '//a[@rel="tag"] '
        '| //a[contains(@href,"/tags/") or contains(@href,"/tag/") '
        'or contains(@href,"/categories/") or contains(@href,"/category/")] '
        '| //*[contains(@class,"tags")]//a[@href] '
        '| //*[contains(@class,"categories")]//a[@href]')
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        if name:
            values.append(name)
    return normalise_tag_list(values)


def _performers(tree: Any) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//a[contains(@href,"/models/") or contains(@href,"/model/") '
        'or contains(@href,"/pornstars/") or contains(@href,"/pornstar/") '
        'or contains(@href,"/actors/") or contains(@href,"/performers/")] '
        '| //*[contains(@class,"models")]//a[@href]')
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
    title = first_text(tree, [
        '//h2[@class="title_heading"]',
        '//h2[contains(@class,"title_heading")]',
        "//h1",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if not canonical and url:
        canonical = _canonical_url(url)
    if canonical:
        result["urls"] = [canonical]
    details = first_text(tree, [
        '//div[@class="description"]/p',
        '//div[contains(@class,"description")]/p',
        '//div[contains(@class,"description")]',
    ])
    details = DESCRIPTION_PREFIX_RE.sub("", details).strip()
    if details:
        result["details"] = details
    date = _date_from_tree(tree)
    if date:
        result["date"] = date
    image = _image_from_tree(tree)
    if image:
        result["image"] = image
    result["studio"] = {"name": "kinkyfamily"}
    tags = _tags(tree)
    if tags:
        result["tags"] = tags
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="kinkyfamily", timeout=40.0)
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
