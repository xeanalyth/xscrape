#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Baberotica and its network sites."""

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
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://baberotica.com"
SITE_HOSTS = (
    "avidolz.com", "baberotica.com", "baberoticavr.com", "hamezo.com",
    "nucosplay.com", "suckmevr.com", "teenthais.com", "vrpornpass.com",
)
STUDIO_BY_HOST = {
    "avidolz.com": "AvIdolz",
    "baberotica.com": "Baberotica",
    "baberoticavr.com": "BaberoticaVR",
    "hamezo.com": "Hamezo",
    "nucosplay.com": "Nu Cosplay",
    "suckmevr.com": "SuckMeVR",
    "teenthais.com": "TeenThais",
    "vrpornpass.com": "VR PornPass",
}
RESERVED_SEGMENTS = {
    "2257", "about", "account", "anti-trafficking-policy", "blog",
    "categories", "category", "contact", "content-removal", "faq",
    "girls-masturbating", "join", "login", "model", "models",
    "pornstars", "register", "search", "tag", "tags",
}
PERFORMER_PATH_RE = re.compile(r"^/models?/[^/]+/?$", re.I)
SCENE_PATH_RE = re.compile(r"^/([^/]+)/?$")
CACHE_PATH_RE = re.compile(r"/cache/[^/]+/\d+/")


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _matched_host(url: str) -> str:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for site in SITE_HOSTS:
        if host == site or host.endswith("." + site):
            return site
    return ""


def is_site_url(url: str) -> bool:
    return bool(_matched_host(url))


def is_performer_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def is_scene_url(url: str) -> bool:
    if not is_site_url(url) or is_performer_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    match = SCENE_PATH_RE.match(path)
    if not match:
        return False
    slug = match.group(1).lower()
    if slug in RESERVED_SEGMENTS or "." in slug:
        return False
    return True


def _json_ld(tree: Any) -> Dict[str, Any]:
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and (
                    item.get("@type") in ("VideoObject", "Movie")
                    or "uploadDate" in item):
                return item
    return {}


def _parse_date(value: str, formats: List[str]) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in formats:
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    return match.group(0) if match else ""


def _image_url(value: str, base: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = CACHE_PATH_RE.sub("/cache/1280x720/", text)
    return absolute_url(base, text)


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    data = _json_ld(tree)
    title = first_text(tree, [
        '//div[@class="scene-head"]/h1',
        '//div[contains(@class,"scene-head")]//h1',
    ]) or clean_text(data.get("name"))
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

    date_match = re.search(r"(\d{4}-\d{2}-\d{2})",
                           str(data.get("uploadDate") or ""))
    date = date_match.group(1) if date_match else _parse_date(
        first_text(tree, ['//time/@datetime', '//time']),
        ("%Y-%m-%d", "%d %b %Y", "%d %B %Y"))
    if date:
        result["date"] = date

    details_parts = [
        clean_text(node.text_content())
        for node in tree.xpath('//div[@class="desc"]/p')
        if clean_text(node.text_content())
    ]
    details = "\n\n".join(details_parts) if details_parts else first_text(
        tree, ['//div[@class="desc"]', '//div[contains(@class,"desc")]'])
    if details:
        result["details"] = details

    tag_names = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath('//p[contains(@class,"tags")]/a')
    ]
    tags = normalise_tag_list([name for name in tag_names if name])
    if tags:
        result["tags"] = tags

    image = clean_text(data.get("thumbnailUrl"))
    if not image:
        image = first_attr(tree, [
            '//button[contains(@class,"player")]/img/@src',
            '//a[contains(@class,"still")]/img/@src',
            '//meta[@property="og:image"]/@content',
        ])
    image = _image_url(image, source_url or BASE)
    if image:
        result["image"] = image

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//div[contains(@class,"scene-head")]//li[contains(@class,"g")]/a'):
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(source_url or BASE, href)]
        performers.append(performer)
    if not performers:
        for actor in data.get("actor") or []:
            if isinstance(actor, dict):
                name = clean_text(actor.get("name"))
            else:
                name = clean_text(actor)
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            performers.append({"name": name})
    if performers:
        result["performers"] = performers

    host = _matched_host(canonical or source_url)
    studio = STUDIO_BY_HOST.get(host)
    if studio:
        result["studio"] = {"name": studio}
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="baberotica")
    except WebError:
        return {}
    return parse_scene(markup, url)


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        '//div[contains(@class,"mhead")]/h1',
        '//div[contains(@class,"mhead")]//h1',
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}

    source_url = _normalise(url)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = absolute_url(source_url or BASE, canonical or source_url)
        result["urls"] = [canonical]

    labels: Dict[str, str] = {}
    for term in tree.xpath('//dl[contains(@class,"profile")]/dt'):
        key = clean_text(term.text_content()).rstrip(":").casefold()
        value = term.xpath('following-sibling::dd[1]')
        if key and value:
            labels[key] = clean_text(value[0].text_content())

    aliases = labels.get("japanese name") or labels.get("aliases")
    if aliases:
        result["aliases"] = aliases
    result["gender"] = "Female"
    country = labels.get("from") or labels.get("country")
    if country:
        result["country"] = country
    height = labels.get("height", "")
    match = re.search(r"(\d+)\s*cm", height, re.I)
    if match:
        result["height"] = match.group(1)
    weight = labels.get("weight", "")
    match = re.search(r"(\d+)\s*kg", weight, re.I)
    if match:
        result["weight"] = match.group(1)
    measurements = labels.get("measurements", "")
    if measurements:
        match = re.match(
            r"^B(\d+)\s*W(\d+)\s*H(\d+)-?(\D*)$", measurements, re.I)
        if match:
            result["measurements"] = "{}{}-{}-{}".format(
                match.group(1), match.group(4), match.group(2),
                match.group(3))
        elif not re.fullmatch(r"\D*", measurements):
            result["measurements"] = measurements
    hair = labels.get("hair")
    if hair:
        result["hair_color"] = hair

    bio_parts = [
        clean_text(node.text_content())
        for node in tree.xpath('//div[contains(@class,"bio")]/p')
        if clean_text(node.text_content())
    ]
    if bio_parts:
        result["details"] = "\n\n".join(bio_parts)

    images: List[str] = []
    for src in tree.xpath('//div[contains(@class,"pic")]/img/@src'):
        image = _image_url(str(src), source_url or BASE)
        if image and image not in images:
            images.append(image)
    if images:
        result["images"] = images
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="baberotica")
    except WebError:
        return {}
    return parse_performer(markup, url)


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


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    return {}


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
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
