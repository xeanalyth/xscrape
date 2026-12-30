#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for sweetfemdom scene pages."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://sweetfemdom.com"
SITE_HOSTS = {"sweetfemdom.com", "www.sweetfemdom.com"}
STUDIO_NAME = "SweetFemdom"
DATE_FORMATS = (
    "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y",
    "%Y-%m-%d", "%b %d %Y", "%B %d %Y",
)


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: Any) -> bool:
    try:
        host = (urllib.parse.urlsplit(
            _normalise_url(url)).hostname or "").lower()
    except ValueError:
        return False
    return host in SITE_HOSTS


def is_scene_url(url: Any) -> bool:
    if not is_site_url(url):
        return False
    segments = [part for part in urllib.parse.urlsplit(
        _normalise_url(url)).path.split("/") if part]
    return len(segments) >= 2 and segments[0].lower() in {"detail", "videos"}


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    return ""


def _json_ld(tree: Any) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for node in tree.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(node.text_content())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                items.append(item)
                graph = item.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
            elif isinstance(item, list):
                stack.extend(item)
    return items


def _video_object(tree: Any) -> Dict[str, Any]:
    for item in _json_ld(tree):
        kind = item.get("@type")
        if kind == "VideoObject" or (
                isinstance(kind, list) and "VideoObject" in kind):
            return item
    return {}


def _duration_seconds(value: Any) -> int:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return 0
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0))
    )
    return total if total > 0 else 0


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
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    date = ""
    for span in tree.xpath("//div[contains(@class,'detail-stats')]//span"):
        date = _parse_date(span.text_content())
        if date:
            break
    video = _video_object(tree)
    if not date and video.get("uploadDate"):
        date = _parse_date(str(video["uploadDate"]).split("T", 1)[0])
    if date:
        result["date"] = date
    details = first_text(tree, [
        "//div[contains(@class,'detail-desc')]",
    ])
    if details:
        result["details"] = details
    tag_values = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            "//div[contains(@class,'detail-niches')]//a")
    ]
    tag_values = [value for value in tag_values if value]
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath("//div[contains(@class,'detail-cast')]/a"):
        span = anchor.xpath(".//span")
        name = clean_text(
            span[0].text_content() if span else anchor.text_content())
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
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
    ]) or video.get("thumbnailUrl") or video.get("thumbnail")
    if image:
        result["image"] = absolute_url(BASE, image)
    studio_name = first_attr(tree, [
        '//meta[@property="og:site_name"]/@content',
    ]) or STUDIO_NAME
    result["studio"] = {"name": studio_name}
    duration = _duration_seconds(video.get("duration"))
    if duration:
        result["duration"] = duration
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="sweetfemdom")
    except WebError:
        return {}
    return parse_scene(markup, target)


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
    return _normalise_stash_result(value)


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
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
