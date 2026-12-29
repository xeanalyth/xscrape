#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for OopsFamily."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

BASE = "https://oopsfamily.com"
SCENE_RE = re.compile(r"^/video/(?P<slug>[^/?#]+)/?$", re.I)
MODEL_RE = re.compile(r"^/model/(?P<slug>[^/?#]+)/?$", re.I)
LISTING_SLUGS = {"best", "newest", "popular", "latest"}


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in ("oopsfamily.com", "www.oopsfamily.com")


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    match = SCENE_RE.match(urllib.parse.urlsplit(url).path)
    return bool(match and match.group("slug").lower() not in LISTING_SLUGS)


def is_performer_url(url: str) -> bool:
    return bool(is_site_url(url) and MODEL_RE.match(
        urllib.parse.urlsplit(url).path))


def _title_from_slug(value: str) -> str:
    return " ".join(part.capitalize() for part in
                    urllib.parse.unquote(str(value or "")).replace("-", " ").split())


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, ['//h1[contains(@class,"video-detail__title")]/text()'])
    if not title:
        title = first_text(tree, ['//div[@class="video-detail__title"]/text()'])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    details = first_text(tree, [
        '//div[@data-id="description" and contains(@class,"hidden")]',
        '//div[@data-id="description"]',
    ])
    if details:
        result["details"] = details
    tags = all_texts(tree, ['//a[contains(@class,"tags__item")]//text()'])
    if tags:
        result["tags"] = normalise_tag_list(tags)
    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for anchor in tree.xpath(
            '//div[contains(@class,"video-info__text")]//a[contains(@href,"/model")]'):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen_performers:
            continue
        seen_performers.add(name.casefold())
        href = absolute_url(BASE, anchor.get("href"))
        performer: Dict[str, Any] = {"name": name}
        if href:
            performer["urls"] = [href]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    image_match = re.search(
        r'"poster"\s*:\s*\{[^}]*"url"\s*:\s*"([^"]+)"', markup, re.S)
    if not image_match:
        image_match = re.search(r'"url"\s*:\s*"([^"]*poster[^"]*)"', markup)
    if image_match:
        result["image"] = image_match.group(1).replace("\\/", "/")
    code_match = re.search(r"signup\.php\?vid=(\d+)", markup)
    if code_match:
        result["code"] = code_match.group(1)
    time_text = first_text(tree, ['//div[contains(@class,"video-info__time")]'])
    duration_match = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)", time_text)
    if duration_match:
        parts = [int(part) for part in duration_match.group(1).split(":")]
        seconds = 0
        for part in parts:
            seconds = seconds * 60 + part
        result["duration"] = seconds
    date_match = re.search(
        r"(\d{1,2}\s+[A-Za-z]+,?\s+\d{4})", time_text)
    if date_match:
        for fmt in ("%d %B, %Y", "%d %B %Y", "%d %b, %Y", "%d %b %Y"):
            try:
                result["date"] = dt.datetime.strptime(
                    date_match.group(1), fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                continue
    result["studio"] = {"name": "Oops Family"}
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, ['//h1[contains(@class,"title-primary")]/text()'])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, ['//link[@rel="canonical"]/@href']) or url
    if canonical:
        result["urls"] = [canonical]
    info = first_text(tree, [
        '//span[contains(@class,"pornstar-detail__info--title")]'])
    country = info.split(",", 1)[0].strip() if info else ""
    if country:
        result["country"] = country
    alias_match = re.search(r"aka\s+(.+)", first_text(tree, [
        '//div[contains(@class,"pornstar-detail__info")]']))
    if alias_match:
        result["aliases"] = alias_match.group(1).strip()
    def table_value(label: str) -> str:
        return first_text(tree, [
            f'//table[contains(@class,"pornstar-detail__params--top")]//tr[td[normalize-space()="{label}"]]/td[2]',
        ])
    birthday = table_value("Birthday:")
    birthday = re.sub(r"\s*•.*$", "", birthday).strip()
    if birthday:
        for fmt in ("%b %d, %Y", "%B %d, %Y"):
            try:
                result["birthdate"] = dt.datetime.strptime(
                    birthday, fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                continue
    measurements = table_value("Measurements:").strip()
    if measurements:
        result["measurements"] = measurements
    height = table_value("Height:")
    height_match = re.search(r"(\d+)\s*cm", height)
    if height_match:
        result["height"] = height_match.group(1)
    weight = table_value("Weight:")
    weight_match = re.search(r"(\d+)\s*kg", weight)
    if weight_match:
        result["weight"] = weight_match.group(1)
    image = first_attr(tree, [
        '//img[contains(@class,"pornstar-detail__picture")]/@src',
    ])
    if image:
        result["images"] = [absolute_url(BASE, image)]
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="oopsfamily")
    except WebError:
        return {}
    return parse_scene(markup, url)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="oopsfamily")
    except WebError:
        return {}
    return parse_performer(markup, url)


def _search_markup(query: str) -> str:
    url = BASE + "/search?" + urllib.parse.urlencode({"q": query})
    try:
        return get_text(url, site="oopsfamily")
    except WebError:
        return ""


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    tree = parse_html(_search_markup(text))
    if tree is None:
        return []
    grouped: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for anchor in tree.xpath('//a[contains(@href,"/video/")]'):
        link = absolute_url(BASE, anchor.get("href"))
        if not is_scene_url(link):
            continue
        entry = grouped.get(link)
        if entry is None:
            entry = {"labels": [], "images": []}
            grouped[link] = entry
            order.append(link)
        label = clean_text(anchor.text_content())
        if not label:
            img = anchor.xpath(".//img/@alt")
            label = clean_text(img[0]) if img else ""
        if label:
            entry["labels"].append(label)
        for value in anchor.xpath(
                ".//img/@src | .//img/@data-src | .//video/@poster"):
            image = absolute_url(BASE, value)
            if (image.startswith(("http://", "https://"))
                    and image not in entry["images"]):
                entry["images"].append(image)
    results: List[Dict[str, Any]] = []
    for link in order:
        entry = grouped[link]
        labels = []
        for label in entry["labels"]:
            if re.match(r"^\d{1,2}:\d{2}(?::\d{2})?$", label):
                continue
            if label not in labels:
                labels.append(label)
        title = max(labels, key=len) if labels else _title_from_slug(
            SCENE_RE.match(urllib.parse.urlsplit(link).path).group("slug"))
        item: Dict[str, Any] = {"title": title, "urls": [link]}
        images = entry["images"]
        if images:
            item["image"] = next(
                (image for image in images if "/poster/" in image), images[0])
        results.append(item)
        if len(results) >= limit:
            break
    return results


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    tree = parse_html(_search_markup(text))
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//a[contains(@href,"/model/")]'):
        link = absolute_url(BASE, anchor.get("href"))
        if not is_performer_url(link) or link in seen:
            continue
        seen.add(link)
        name = clean_text(anchor.text_content()) or _title_from_slug(
            MODEL_RE.match(urllib.parse.urlsplit(link).path).group("slug"))
        results.append({"name": name, "urls": [link]})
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
    return pick_best(results, query) or (results[0] if results else {})


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    query = str(payload.get("name") or payload.get("title") or "").strip()
    results = search_performers(query)
    return pick_best(results, query, keys=("name", "title")) or (
        results[0] if results else {})


def gallery_by_url(payload: Dict[str, Any]) -> Dict[str, Any]:
    scene = fetch_scene(str(payload.get("url") or ""))
    if not scene:
        return {}
    keep = ("title", "details", "urls", "date", "studio", "performers",
            "tags", "image")
    return {key: scene[key] for key in keep if key in scene}


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "galleryByURL": gallery_by_url,
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("title") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName", "performerByName"),
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
