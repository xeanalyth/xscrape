#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for LetThemWatch network sites."""

from __future__ import annotations

import datetime as dt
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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://letthemwatch.com"
SITE_DOMAINS = (
    "letthemwatch.com", "cumdumpvan.com", "hungpapi.com", "uncutking.com",
    "uncutlatinos.com", "uncuttwinks.com",
)
SITE_HOSTS = {domain for base in SITE_DOMAINS
              for domain in (base, "www." + base)}
LISTING_PREFIXES = (
    "/categories/", "/category/", "/models/", "/model/", "/members/",
    "/signup", "/pages.php", "/faq/", "/vod/", "/search", "/login",
    "/register", "/account", "/contact", "/about",
)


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
    if any(lowered.startswith(prefix) for prefix in LISTING_PREFIXES):
        return False
    return lowered.startswith("/trailers/") or lowered.endswith(".html")


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in (
            "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
            "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(
                text.replace(",", ""), fmt.replace(",", "")).strftime(
                    "%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", text)
    return match.group(1) if match else ""


def _code_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    basename = path.rsplit("/", 1)[-1]
    match = re.match(r"^(\d+)", basename)
    return match.group(1) if match else ""


def _duration_from_tree(tree: Any) -> Optional[int]:
    text = first_text(tree, [
        '//div[contains(@class,"memberPicVid")]//div[contains(@class,"time")]',
        '//div[contains(@class,"time")]',
    ])
    match = re.search(r"Runtime:\s*(?:(\d+):)?(\d+):(\d+)", text)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//div[@class="memberPicVid"]/h3',
        '//div[contains(@class,"memberPicVid")]//h3',
        "//h3",
    ])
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
        code = _code_from_url(canonical)
        if code:
            result["code"] = code
    date_text = first_text(tree, [
        '//div[@class="memberPicVid"]//div[@class="date"]',
        '//div[contains(@class,"memberPicVid")]//div[contains(@class,"date")]',
    ])
    date = _parse_date(date_text)
    if date:
        result["date"] = date
    details = first_text(tree, [
        '//div[@class="memberPicVid"]//div[@class="memberContent"]/p',
        '//div[contains(@class,"memberContent")]/p',
    ])
    if details:
        result["details"] = details
    image = first_attr(tree, [
        '//div[contains(@class,"player-thumb")]//img/@src0_1x',
        '//div[contains(@class,"player-thumb")]//img/@src',
        '//div[contains(@class,"player-thumb")]//img/@src0_2x',
        '//meta[@property="og:image"]/@content',
        '//meta[@name="twitter:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio = first_attr(tree, [
        '//meta[@name="author"]/@content',
    ])
    studio = re.sub(r"\.com$", "", studio, flags=re.I).strip()
    result["studio"] = {"name": studio or "LetThemWatch"}
    tags = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//div[@class="memberPicVid"]//p[contains(.,"Categories")]/a '
            '| //div[contains(@class,"memberPicVid")]//p[contains(.,'
            '"Categories")]/a')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//div[@class="memberPicVid"]//p[contains(.,"Guys")]/a '
            '| //div[contains(@class,"memberPicVid")]//p[contains(.,'
            '"Guys")]/a'):
        name = clean_text(anchor.text_content())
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
    duration = _duration_from_tree(tree)
    if duration:
        result["duration"] = duration
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="letthemwatch", timeout=40.0)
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
