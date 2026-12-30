#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultFilmDatabase group pages."""

from __future__ import annotations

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

BASE = "https://www.adultfilmdatabase.com"
SITE_HOSTS = {"adultfilmdatabase.com", "www.adultfilmdatabase.com"}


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


def is_group_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return path.startswith("/video/") or path.startswith("/videoseries/")


def _merge_urls(*values: str) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _date_from_container(tree: Any) -> str:
    containers = tree.xpath('//div[@class="w3-container w3-padding"]')
    for container in containers:
        texts = [clean_text(node) for node in container.xpath("./text()")]
        for index, text in enumerate(texts):
            if not text:
                continue
            candidate = text.strip("() ")
            if index == 2 and re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?", candidate):
                return candidate
            match = re.search(
                r"\((\d{4}-\d{2}-\d{2}|\d{4})\)", text)
            if match:
                return match.group(1)
        blob = " ".join(texts)
        match = re.search(
            r"\b([A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+\d{4})\b", blob)
        if match:
            return match.group(1)
    return ""


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, ['//h1'])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    source = _normalise(url)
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

    duration = first_text(tree, ['//span[@itemprop="duration"]'])
    if duration:
        duration = re.sub(r"^Runtime\s*:\s*", "", duration, flags=re.I).strip()
        if duration:
            result["duration"] = duration

    date = _date_from_container(tree)
    if date:
        result["date"] = date

    director = first_text(tree, [
        '//span[@itemprop="director"]/a/span',
        '//span[@itemprop="director"]',
    ])
    if not director:
        containers = tree.xpath('//div[@class="w3-container w3-padding"]')
        if containers:
            blob = containers[0].text_content()
            match = re.search(r"Director\s*:\s*([^\n<]+)", blob)
            if match:
                director = clean_text(match.group(1))
    if director and director.casefold() != "unknown":
        director = re.sub(r"^(?:\d+\s*)?(?:Director\s*:?\s*)", "", director,
                          flags=re.I).strip()
        if director and director.casefold() != "unknown":
            result["director"] = director

    synopsis = first_text(tree, [
        '//p[@itemprop="description"]',
        '//div[contains(@class,"synopsis")]',
    ])
    if synopsis:
        result["synopsis"] = synopsis

    studio_links = tree.xpath('//a[contains(@href,"/studio")]')
    studio = ""
    if studio_links:
        studio = clean_text(studio_links[0].text_content())
    if not studio:
        containers = tree.xpath('//div[@class="w3-container w3-padding"]')
        if containers:
            match = re.search(r"Studio\s*:\s*([^\n]+)",
                              containers[0].text_content())
            if match:
                studio = clean_text(re.sub(r"\s*\(\d{4}\)$", "",
                                           match.group(1)))
    if studio:
        studio_obj: Dict[str, Any] = {"name": studio}
        if studio_links:
            href = str(studio_links[0].get("href") or "").strip()
            if href:
                studio_obj["urls"] = [absolute_url(source or BASE, href)]
        result["studio"] = studio_obj

    tag_values: List[str] = []
    seen_tags = set()
    tag_nodes = tree.xpath(
        '//p//a[contains(@href,"/browse.cfm")] | '
        '//a[contains(@href,"/browse.cfm") and contains(@href,"cf=")]')
    for node in tag_nodes:
        value = clean_text(node.text_content())
        if not value or value.casefold() in seen_tags:
            continue
        seen_tags.add(value.casefold())
        tag_values.append(value)
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)

    front = first_attr(tree, [
        '//img[@itemprop="image"]/@src',
        '//img[contains(@src,"/Boxes/") and contains(@src,"/Front/")]/@src',
    ])
    if front:
        result["front_image"] = absolute_url(source or BASE, front)

    back = first_attr(tree, [
        '//img[contains(@src,"/Boxes/") and contains(@src,"/Back/")]/@src',
        '//img[@title][2]/@src',
    ])
    if back and back != front:
        result["back_image"] = absolute_url(source or BASE, back)
    return result


def fetch_group(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_group_url(text):
        return {}
    try:
        markup = get_text(text, site="adultfilmdatabase")
    except WebError:
        return {}
    return parse_group(markup, text)


def _urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(item).strip() for item in value if str(item).strip())
    return values


def group_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_group_url(url):
            group = fetch_group(url)
            if group:
                return group
    return {}


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "groupByURL": lambda p: fetch_group(str(p.get("url") or "")),
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
