#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ENFHub scene pages and search."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://enfhub.com"
SITE_HOSTS = {"enfhub.com", "www.enfhub.com"}
SCENE_PATH_RE = re.compile(r"^/20\d{2}/\d{2}/[^/?#]+/?$")
ISO_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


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
    return bool(SCENE_PATH_RE.match(path))


def _json_ld_objects(tree: Any) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for node in tree.xpath("//script[@type='application/ld+json']"):
        try:
            data = json.loads(node.text_content())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("@graph"), list):
                objects.extend(entry for entry in item["@graph"]
                               if isinstance(entry, dict))
            objects.append(item)
    return objects


def _video_ld(tree: Any) -> Dict[str, Any]:
    for item in _json_ld_objects(tree):
        types = item.get("@type")
        values = types if isinstance(types, list) else [types]
        if "VideoObject" in values or (
                item.get("uploadDate") and item.get("name")):
            return item
    return {}


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _people_from_ld(record: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    value = record.get(key)
    items = value if isinstance(value, list) else [value]
    people: List[Dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            name = clean_text(item)
            url = ""
        elif isinstance(item, dict):
            name = clean_text(item.get("name"))
            url = str(item.get("url") or "").strip()
        else:
            continue
        if not name:
            continue
        person: Dict[str, Any] = {"name": name}
        if url:
            person["urls"] = [absolute_url(BASE, url)]
        people.append(person)
    return people


def _clean_details(value: str) -> str:
    text = clean_text(value)
    text = re.sub(r"^(?:Show more|Show less)\s*", "", text,
                  flags=re.I)
    text = re.sub(r"\s*(?:Show more|Show less)$", "", text,
                  flags=re.I)
    return text.strip()


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    video = _video_ld(tree)
    title = first_text(tree, [
        "//h1",
        "//meta[@property='og:title']/@content",
        "//meta[@name='twitter:title']/@content",
    ]) or clean_text(video.get("name"))
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or clean_text(video.get("url")) or str(url or "").strip()
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]

    details = first_text(tree, [
        "//p[contains(@class,'whitespace-pre-wrap')]",
    ]) or first_attr(tree, [
        "//meta[@property='og:description']/@content",
        "//meta[@name='description']/@content",
    ]) or clean_text(video.get("description"))
    details = _clean_details(details)
    if details:
        result["details"] = details

    image = first_attr(tree, [
        "//meta[@property='og:image']/@content",
        "//meta[@name='twitter:image']/@content",
    ])
    if not image:
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list):
            image = str(thumbs[0]) if thumbs else ""
        elif isinstance(thumbs, str):
            image = thumbs
    if image:
        result["image"] = absolute_url(BASE, image)

    date = _parse_date(str(video.get("uploadDate") or ""))
    if not date:
        for node in tree.xpath(
                "//script[@type='application/ld+json'][contains(., 'uploadDate')]"):
            match = re.search(r'"uploadDate"\s*:\s*"([^"]+)"',
                              node.text_content())
            if match:
                date = _parse_date(match.group(1))
                break
    if date:
        result["date"] = date

    tag_names: List[str] = []
    for selector in (
        "//h1/ancestor::div[contains(@class,'flex flex-col gap-3 mt-3')]"
        "[1]//a[starts-with(@href,'/tags/')]",
        "//div[contains(@class,'flex flex-wrap gap-2 mt-2')]"
        "/a[contains(@href,'/tags/')]",
        "//div[contains(@class,'relative flex flex-wrap gap-2')]"
        "/a[starts-with(@href,'/tags/')]",
    ):
        for anchor in tree.xpath(selector):
            name = clean_text(anchor.text_content())
            if name:
                tag_names.append(name)
        if tag_names:
            break
    tags = normalise_tag_list(tag_names)
    if tags:
        result["tags"] = tags

    publisher = video.get("publisher")
    studio_name = ""
    if isinstance(publisher, dict):
        studio_name = clean_text(publisher.get("name"))
    if not studio_name:
        studio_name = first_attr(tree, [
            "//meta[@name='publisher']/@content",
            "//meta[@name='creator']/@content",
        ])
    if studio_name:
        result["studio"] = {"name": studio_name, "url": BASE + "/"}

    performers = _people_from_ld(video, "actor")
    for selector in (
        "//a[contains(@href,'/pornstars/')]",
        "//a[contains(@href,'/models/')]",
        "//a[contains(@href,'/performers/')]",
    ):
        for anchor in tree.xpath(selector):
            name = clean_text(anchor.text_content())
            href = str(anchor.get("href") or "").strip()
            if not name:
                continue
            person: Dict[str, Any] = {"name": name}
            if href:
                person["urls"] = [absolute_url(BASE, href)]
            performers.append(person)
    if performers:
        seen = set()
        unique = []
        for person in performers:
            key = person["name"].casefold()
            if key in seen:
                continue
            seen.add(key)
            unique.append(person)
        result["performers"] = unique
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="enfhub")
    except WebError:
        return {}
    return parse_scene(markup, url)


def _parse_search_cards(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath("//a[@href]"):
        href = str(anchor.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        absolute = absolute_url(BASE, href)
        if not is_scene_url(absolute):
            continue
        key = absolute.casefold()
        if key in seen:
            continue
        card = anchor.getparent()
        title = ""
        image = ""
        for _ in range(4):
            if card is None:
                break
            headings = card.xpath(".//h3")
            if len(headings) == 1:
                title = clean_text(headings[0].text_content())
            images = card.xpath(".//img")
            if len(images) == 1:
                image = str(images[0].get("src") or images[0].get(
                    "data-src") or "").strip()
            if title and image:
                break
            if len(headings) > 1 or len(images) > 1:
                break
            card = card.getparent()
        if not title:
            images = anchor.xpath(".//img")
            if not images and card is not None:
                images = card.xpath(".//img")
            for node in images:
                title = clean_text(node.get("alt"))
                if title:
                    if not image:
                        image = str(node.get("src") or node.get(
                            "data-src") or "").strip()
                    break
        if not title:
            continue
        seen.add(key)
        item: Dict[str, Any] = {"title": title, "urls": [absolute]}
        if image:
            item["image"] = absolute_url(BASE, image)
        results.append(item)
        if len(results) >= limit:
            break
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search?query=" + urllib.parse.quote_plus(text)
    try:
        markup = get_text(url, site="enfhub")
    except WebError:
        return []
    return _parse_search_cards(markup, limit)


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
    results = search_scenes(query)
    best = pick_best(results, query)
    if best:
        urls = best.get("urls") or []
        if urls:
            full = fetch_scene(urls[0])
            if full:
                return full
        return best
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
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
