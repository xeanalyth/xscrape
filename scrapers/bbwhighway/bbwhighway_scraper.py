#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BBW Highway tour, member and search pages."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://bbwhighway.com"
SITE_HOSTS = ("bbwhighway.com",)
TOUR_PREFIX = "/tour/trailers/"
MEMBER_PREFIX = "/bbwstore/scenes/"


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
    if path.startswith(TOUR_PREFIX):
        return bool(path[len(TOUR_PREFIX):].strip("/"))
    if path.startswith(MEMBER_PREFIX):
        return bool(path[len(MEMBER_PREFIX):].strip("/"))
    return False


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _is_age_gate(tree: Any) -> bool:
    title = first_text(tree, ['//title'])
    if "age verification" in title.casefold():
        return True
    heading = first_text(tree, ['//h1'])
    if "welcome to bbwhighway" in heading.casefold():
        return True
    text = first_text(tree, ['//body'])
    return "age verification to view material" in text.casefold()


def _bbw_image(value: str, base: str = BASE) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = absolute_url(base + "/", text)
    return re.sub(r"1x", "full", text)


def _extract_image(tree: Any, base: str = BASE) -> str:
    for script in tree.xpath('//script[contains(text(),"poster")]/text()'):
        match = re.search(
            r'poster["\']?\s*[:=]\s*["\']([^"\']+)["\']', str(script))
        if match:
            return _bbw_image(match.group(1), base)
    image = first_attr(tree, [
        '//img[contains(@src0_1x,"contentthumb")]/@src0_1x',
        '//img[contains(@src0_1x,"contentthumb")]/@src',
        '//meta[@property="og:image"]/@content',
    ])
    return _bbw_image(image, base)


def _urls(tree: Any, source_url: str) -> List[str]:
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        return [absolute_url(source_url or BASE, canonical or source_url)]
    return []


def _performers_from(anchors: List[Any], base: str) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base + "/", href)]
        performers.append(performer)
    return performers


def parse_tour_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None or _is_age_gate(tree):
        return {}
    title = first_text(tree, ['//h1'])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    source_url = _normalise(url)
    urls = _urls(tree, source_url)
    if urls:
        result["urls"] = urls

    details = first_text(tree, [
        '//div[@class="videocontent"]',
        '//div[contains(@class,"videocontent")]',
    ])
    if details:
        result["details"] = details

    raw_date = first_text(tree, ['//p[@class="date"]'])
    if raw_date:
        date = _parse_date(re.sub(r"\s*\|.*$", "", raw_date))
        if date:
            result["date"] = date
        tag_match = re.search(r"Categories:\s*(.*)$", raw_date, re.I)
        if tag_match:
            tags = normalise_tag_list([
                part.strip()
                for part in tag_match.group(1).split(",")
                if part.strip()
            ])
            if tags:
                result["tags"] = tags

    performers = _performers_from(
        tree.xpath('//span[contains(@class,"tour_update_models")]/a'), BASE)
    if performers:
        result["performers"] = performers

    image = _extract_image(tree, source_url or BASE)
    if image:
        result["image"] = image
    result["studio"] = {"name": "BBW Highway"}
    return result


def parse_member_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None or _is_age_gate(tree):
        return {}
    title = first_text(tree, [
        '//div[@class="title_bar"]',
        '//div[contains(@class,"title_bar")]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    source_url = _normalise(url)
    urls = _urls(tree, source_url)
    if urls:
        result["urls"] = urls

    details = first_text(tree, [
        '//span[@class="update_description"]',
        '//span[contains(@class,"update_description")]',
    ])
    if details:
        result["details"] = details

    date = _parse_date(first_text(tree, [
        '//div[contains(@class,"update_date")]',
    ]))
    if date:
        result["date"] = date

    not_listing = (
        'not(ancestor::*[contains(@class,"category_listing_block")])')
    performers = _performers_from(tree.xpath(
        '//span[contains(@class,"update_models") and {}]/a'.format(
            not_listing)), BASE)
    if performers:
        result["performers"] = performers

    tags = normalise_tag_list([
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//span[contains(@class,"update_tags") and {}]/a'.format(
                not_listing))
        if clean_text(anchor.text_content())
    ])
    if tags:
        result["tags"] = tags

    image = _extract_image(tree, source_url or BASE)
    if image:
        result["image"] = image
    result["studio"] = {"name": "BBW Highway"}
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    if path.startswith(MEMBER_PREFIX):
        return parse_member_scene(markup, url)
    return parse_tour_scene(markup, url)


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="bbwhighway")
    except WebError:
        return {}
    return parse_scene(markup, url)


def _local_value(node: Any, xpath: str, depths: int = 3) -> Any:
    current = node
    for _ in range(depths):
        if current is None:
            break
        try:
            values = current.xpath(xpath)
        except Exception:
            values = []
        if values:
            return values[0]
        current = current.getparent()
    return None


def parse_search_results(markup: str, base_url: str = BASE) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    anchors = tree.xpath(
        '//div[@class="update_details"]/a[not(./img)]')
    date_nodes = tree.xpath('//div[contains(@class,"update_date")]')
    image_values = tree.xpath(
        '//img[contains(@src0_1x,"contentthumb")]/@src0_1x')
    if not image_values:
        image_values = tree.xpath('//img/@src0_1x')
    results: List[Dict[str, Any]] = []
    seen = set()
    for index, anchor in enumerate(anchors):
        title = clean_text(anchor.text_content())
        href = str(anchor.get("href") or "").strip()
        if not title or not href:
            continue
        url = absolute_url(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        item: Dict[str, Any] = {"title": title, "urls": [url]}

        local_date = _local_value(
            anchor, './/div[contains(@class,"update_date")]')
        if local_date is None and index < len(date_nodes):
            local_date = date_nodes[index]
        if local_date is not None:
            date_text = (local_date if isinstance(local_date, str)
                         else clean_text(local_date.text_content()))
            date = _parse_date(date_text)
            if date:
                item["date"] = date

        local_image = _local_value(anchor, './/img/@src0_1x')
        if local_image is None and index < len(image_values):
            local_image = image_values[index]
        if local_image is not None:
            image = _bbw_image(str(local_image), base_url)
            if image:
                item["image"] = image
        results.append(item)
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/bbwstore/search.php?" + urllib.parse.urlencode(
        {"query": text})
    try:
        markup = get_text(url, site="bbwhighway")
    except WebError:
        return []
    return parse_search_results(markup, BASE)[:limit]


def _urls_from_payload(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(v).strip() for v in value if str(v).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls_from_payload(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name") or "").strip()
    results = search_scenes(query)
    if not results:
        return {}
    best = pick_best(results, query) or results[0]
    for url in best.get("urls") or []:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best


def scene_query_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    return scene_fragment(payload)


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
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_query_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
