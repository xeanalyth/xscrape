#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AussieAss scene pages."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://aussieass.com"
SITE_HOSTS = {"aussieass.com", "www.aussieass.com"}
LISTING_PREFIXES = (
    "/join", "/tour", "/members", "/login", "/signup", "/register",
    "/search", "/video-cats", "/categories", "/models",
)


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    except ValueError:
        return ""


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    path = urllib.parse.urlsplit(text).path or "/"
    if path == "/" or any(path.startswith(prefix + "/") or path == prefix
                          for prefix in LISTING_PREFIXES):
        return False
    return bool([part for part in path.split("/") if part])


def _merge_urls(*values: str) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _image_url(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("/web/"):
        return "https://web.archive.org/web/" + text[len("/web/"):]
    if text.startswith("web/"):
        return "https://web.archive.org/web/" + text[len("web/"):]
    if text.startswith("content/"):
        return "https://aussieass.com/content/" + text[len("content/"):]
    if text.startswith("/content/"):
        return "https://aussieass.com" + text
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("/"):
        return absolute_url(BASE, text)
    return text


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    match = re.search(
        r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if match:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    f"{match.group(1)} {match.group(2)} {match.group(3)}",
                    fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    numeric = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if numeric:
        for fmt in ("%m/%d/%Y", "%d/%m/%Y"):
            try:
                return dt.datetime.strptime(numeric.group(0), fmt).strftime(
                    "%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _extract_date(tree: Any) -> str:
    for value in tree.xpath(
            '//time/@datetime | '
            '//meta[@property="article:published_time"]/@content | '
            '//meta[@name="date"]/@content'):
        date = _parse_date(str(value))
        if date:
            return date
    for node in tree.xpath(
            '//*[contains(@class,"date") or contains(@class,"published") '
            'or contains(@class,"added")]'):
        date = _parse_date(node.text_content())
        if date:
            return date
    return ""


def _preview_details(tree: Any) -> str:
    blocks = tree.xpath('//div[contains(@class,"preview-description")]')
    if not blocks:
        return ""
    block = blocks[0]
    direct = [clean_text(item) for item in block.xpath("./text()")]
    if len(direct) > 2 and direct[2]:
        return direct[2]
    non_empty = [item for item in direct if item]
    if non_empty:
        return max(non_empty, key=len)
    return clean_text(block.text_content())


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    source = _normalise(url)
    title = first_text(tree, [
        "//div[contains(@class,'preview-description')]/h4/span[1]",
        "//div[contains(@class,'preview-description')]//h4//span",
        "//div[contains(@class,'preview-description')]//h4",
        "//h1",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ])
    if canonical:
        canonical = absolute_url(source or BASE, canonical)
    urls = _merge_urls(canonical, source)
    if urls:
        result["urls"] = urls

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            "//div[contains(@class,'preview-description')]/h5//a | "
            "//div[contains(@class,'preview-description')]//h5//a"):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(source or BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    image = first_attr(tree, [
        "//img[contains(@class,'large_update_thumb')]/@src",
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = _image_url(image)

    details = _preview_details(tree)
    if details:
        result["details"] = details

    date = _extract_date(tree)
    if date:
        result["date"] = date

    tags: List[str] = []
    seen_tags = set()
    for anchor in tree.xpath(
            '//a[contains(@href,"/tag/") or contains(@href,"/category/")]'):
        value = clean_text(anchor.text_content())
        if not value or value.casefold() in seen_tags:
            continue
        seen_tags.add(value.casefold())
        tags.append(value)
    if not tags:
        keywords = first_attr(tree, ['//meta[@name="keywords"]/@content'])
        if keywords:
            for item in keywords.split(","):
                item = item.strip()
                if item and item.casefold() not in seen_tags:
                    seen_tags.add(item.casefold())
                    tags.append(item)
    if tags:
        result["tags"] = normalise_tag_list(tags)

    result["studio"] = {"name": "AussieAss"}

    path = urllib.parse.urlsplit(source).path or ""
    code = re.search(r"/(?:video|scene|content)/(\d+)(?:[-/]|$)", path)
    if code:
        result["code"] = code.group(1)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_scene_url(text):
        return {}
    try:
        markup = get_text(text, site="aussieass")
    except WebError:
        return {}
    return parse_scene(markup, text)


def _urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(item).strip() for item in value if str(item).strip())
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
