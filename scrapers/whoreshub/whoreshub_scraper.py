#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for WhoresHub."""

from __future__ import annotations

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

BASE = "https://www.whoreshub.com"
SITE = "whoreshub"
SITE_HOSTS = {"whoreshub.com", "www.whoreshub.com"}
ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?"
    r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$")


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
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    return bool(re.match(r"^/videos/\d+(?:/|$)", path))


def _video_ld(tree: Any) -> Dict[str, Any]:
    if tree is None:
        return {}
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        queue = data if isinstance(data, list) else [data]
        while queue:
            item = queue.pop(0)
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                queue.extend(item["@graph"])
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(value) == "VideoObject" for value in kinds):
                return item
    return {}


def _iso_seconds(value: Any) -> Optional[int]:
    match = ISO_DURATION_RE.match(clean_text(value).replace(" ", ""))
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total or None


def _flashvar(markup: str, key: str) -> str:
    match = re.search(
        key + r"\s*:\s*(['\"])(.*?)\1", markup, re.S)
    return match.group(2) if match else ""


def _split_flash_list(value: str) -> List[str]:
    items: List[str] = []
    for part in str(value or "").split(","):
        text = clean_text(part)
        if not text or text == "-":
            continue
        if text.casefold() in {item.casefold() for item in items}:
            continue
        items.append(text)
    return items


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, ["//h1"]) or first_attr(
        tree, ['//meta[@property="og:title"]/@content'])
    title = clean_text(title)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    ld = _video_ld(tree)

    date = ""
    upload = clean_text(ld.get("uploadDate"))
    match = re.search(r"(\d{4}-\d{2}-\d{2})", upload)
    if match:
        date = match.group(1)
    if date:
        result["date"] = date

    description = first_text(tree, [
        "//div[contains(@class,'text-description')]",
        '//meta[@property="og:description"]/@content',
    ])
    if description and description not in ("-", title):
        result["details"] = description

    duration = _iso_seconds(ld.get("duration"))
    if duration:
        result["duration"] = duration

    models = _split_flash_list(_flashvar(markup, "video_models"))
    if not models:
        for anchor in tree.xpath(
                "//div[contains(@class,'info-wrap') or "
                "contains(@class,'video-info')]//a[contains(@href,'/models/')]"):
            name = clean_text(anchor.text_content() or anchor.get("title"))
            if name and name.casefold() not in {
                    item.casefold() for item in models}:
                models.append(name)
    performers: List[Dict[str, Any]] = []
    seen_models = set()
    for raw_name in models:
        name = normalise_performer_name(raw_name)
        if not name or name.casefold() in seen_models:
            continue
        seen_models.add(name.casefold())
        performers.append({"name": name})
    if performers:
        result["performers"] = performers

    studio = first_text(tree, [
        "//div[contains(@class,'info-top')]"
        "//a[contains(@class,'user-link') or contains(@class,'username')]",
        "//div[contains(@class,'user-info')]//a[contains(@class,'username')]",
    ])
    if not studio:
        studio = "WhoresHub"
    if studio:
        result["studio"] = {"name": studio}

    tags: List[str] = []
    for anchor in tree.xpath(
            "//div[contains(@class,'info-wrap')]"
            "//ul[contains(@class,'tags-list')]//a"):
        tag = clean_text(anchor.text_content())
        if tag and tag != "-":
            tags.append(tag)
    if tags:
        normalised_tags = normalise_tag_list(tags)
        if normalised_tags:
            result["tags"] = normalised_tags

    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
    ]) or clean_text(ld.get("thumbnailUrl"))
    if image:
        result["image"] = absolute_url(BASE, image)

    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//div[@id="tab3"]//input/@value',
    ])
    canonical = absolute_url(BASE, canonical) if canonical else ""
    if not canonical and is_scene_url(url):
        canonical = _normalise(url)
    if canonical:
        result["urls"] = [canonical]
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site=SITE)
    except WebError:
        return {}
    return parse_scene(markup, url)


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        "//div[@id='list_videos_videos_list_search_result_items']"
        "//a[contains(@class,'item')]")
    if not anchors:
        anchors = tree.xpath(
            "//a[contains(@class,'item') and "
            "contains(@href,'/videos/')]")
    for anchor in anchors:
        href = absolute_url(BASE, anchor.get("href"))
        if not is_scene_url(href) or href in seen:
            continue
        title = clean_text(anchor.get("title"))
        if not title:
            title = first_text(anchor, [
                ".//span[contains(@class,'description')]"])
        if not title:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"title": title, "urls": [href]}
        image = first_attr(anchor, [
            ".//img/@data-src",
            ".//img/@src",
        ])
        if image and not image.startswith("data:"):
            card["image"] = absolute_url(BASE, image)
        results.append(card)
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search/" + urllib.parse.quote(text, safe="") + "/"
    try:
        markup = get_text(url, site=SITE)
    except WebError:
        return []
    return parse_search_results(markup)[:max(1, limit)]


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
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
    for url in _payload_urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    results = search_scenes(query)
    best = pick_best(results, query)
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best if best.get("title") else {}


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
                         search_actions=("sceneByName",),
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
