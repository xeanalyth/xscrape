#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Bound Heat."""

from __future__ import annotations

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

BASE = "https://www.boundheat.com"
SITE_HOSTS = ("boundheat.com",)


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
    if path.startswith("/video/"):
        return bool(path[len("/video/"):].strip("/"))
    if path.startswith("/videos/"):
        return bool(path[len("/videos/"):].strip("/"))
    return False


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//div[@class="[ product ]  [ row ]"]'
        '//h1[@class="heading heading--large"]',
        '//h1[contains(@class,"heading--large")]',
        '//h1',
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
    else:
        canonical = ""

    details = first_text(tree, [
        '//div[@class="[ product ]  [ row ]"]'
        '//div[@class="product__description"]',
        '//div[contains(@class,"product__description")]',
    ])
    if details:
        result["details"] = details

    performers: List[Dict[str, Any]] = []
    seen = set()
    nodes = tree.xpath(
        '//div[@class="[ product__star-name ]  [ media-body ]"]')
    if not nodes:
        nodes = tree.xpath('//div[contains(@class,"product__star-name")]')
    for node in nodes:
        anchors = node.xpath('.//a[@href]')
        if anchors:
            for anchor in anchors:
                name = clean_text(anchor.text_content()) or clean_text(
                    node.text_content())
                key = name.casefold()
                if not name or key in seen:
                    continue
                seen.add(key)
                performer: Dict[str, Any] = {"name": name}
                href = str(anchor.get("href") or "").strip()
                if href:
                    performer["urls"] = [absolute_url(BASE + "/", href)]
                performers.append(performer)
        else:
            name = clean_text(node.text_content())
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            performers.append({"name": name})
    if performers:
        result["performers"] = performers

    image = first_attr(tree, [
        '//div[@class="[ product ]  [ row ]"]'
        '//img[@class="img-responsive"]/@src',
        '//img[contains(@class,"img-responsive")]/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(source_url or BASE, image)

    result["studio"] = {"name": "Bound Heat"}
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="boundheat")
    except WebError:
        return {}
    return parse_scene(markup, url)


def parse_search_results(markup: str, base_url: str = BASE) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    cards = tree.xpath('//div[@class="media-box"]')
    if not cards:
        cards = tree.xpath('//div[contains(@class,"media-box")]')
    results: List[Dict[str, Any]] = []
    seen = set()
    for card in cards:
        title_links = card.xpath(
            './/h2[contains(@class,"media-box__description")]/a')
        if not title_links:
            title_links = card.xpath('.//h2//a')
        if not title_links:
            title_links = card.xpath('.//a[@href]')
        if not title_links:
            continue
        link = title_links[0]
        title = clean_text(link.text_content()) or clean_text(
            link.get("title"))
        if not title:
            continue
        href = card.xpath(
            './/a[contains(@class,"media-box__img-container")]/@href')
        if not href:
            href = [link.get("href")] if link.get("href") else []
        if not href:
            continue
        url = absolute_url(base_url, str(href[0]))
        if not url or url in seen:
            continue
        seen.add(url)
        item: Dict[str, Any] = {"title": title, "urls": [url]}
        image = first_attr(card, [
            './/img[contains(@class,"media-box__img")]/@src',
            './/img/@src',
        ])
        if image:
            item["image"] = absolute_url(base_url, image)
        results.append(item)
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search?" + urllib.parse.urlencode({"search": text})
    try:
        markup = get_text(url, site="boundheat")
    except WebError:
        return []
    return parse_search_results(markup, BASE)[:limit]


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
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
