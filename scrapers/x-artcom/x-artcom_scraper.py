#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for X-Art scenes and galleries."""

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
    WebError, absolute_url, clean_text, first_attr, first_text, get_json,
    get_text, parse_html,
)

BASE = "https://www.x-art.com"
SITE = "x-artcom"
SITE_HOSTS = {"x-art.com", "www.x-art.com"}
CATALOG_URL = BASE + "/json/catalogsearch/"
GENERIC_KEYWORDS = {
    "x-art", "xart", "erotica", "erotic videos", "erotic art",
    "erotic video", "erotic nude", "porn for women", "female friendly porn",
    "erotic photography",
}
DATE_RE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    r"\s+\d{1,2},\s+\d{4}\b", re.I)


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def normalise_scene_url(url: str) -> str:
    text = _normalise(url)
    if not is_site_url(text):
        return ""
    parts = urllib.parse.urlsplit(text)
    path = re.sub(r"^/members/", "/", parts.path or "")
    path = path.rstrip("/")
    if not re.match(r"^/videos/[^/]+$", path):
        return ""
    return urllib.parse.urlunsplit(
        ("https", "www.x-art.com", path, "", ""))


def normalise_gallery_url(url: str) -> str:
    text = _normalise(url)
    if not is_site_url(text):
        return ""
    parts = urllib.parse.urlsplit(text)
    path = re.sub(r"^/members/", "/", parts.path or "").rstrip("/")
    if not re.match(r"^/galleries/[^/]+$", path):
        return ""
    return urllib.parse.urlunsplit(
        ("https", "www.x-art.com", path, "", ""))


def is_scene_url(url: str) -> bool:
    return bool(normalise_scene_url(url))


def is_gallery_url(url: str) -> bool:
    return bool(normalise_gallery_url(url))


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    text = re.sub(r"^Date:\s*", "", text, flags=re.I)
    match = DATE_RE.search(text)
    if match:
        text = match.group(0)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _parse_tags(tree: Any) -> List[Dict[str, str]]:
    if tree is None:
        return []
    names: List[str] = []
    for anchor in tree.xpath(
            "//a[contains(@href,'/tag/') or contains(@href,'/tags/') or "
            "contains(@href,'/videos/tag/') or "
            "contains(@href,'/galleries/tag/')]"):
        name = clean_text(anchor.text_content())
        if name:
            names.append(name)
    keywords = first_attr(tree, ['//meta[@name="keywords"]/@content'])
    for part in re.split(r"[,;]", keywords or ""):
        name = clean_text(part)
        if not name or name.casefold() in GENERIC_KEYWORDS:
            continue
        names.append(name)
    return normalise_tag_list(names) if names else []


def _featured_heading(tree: Any) -> Any:
    nodes = tree.xpath(
        "//div[contains(@class,'columns info')]/h2"
        "[span[contains(.,'featuring')]]")
    if nodes:
        return nodes[0]
    nodes = tree.xpath(
        "//h2[.//span[contains(translate(.,'FEATURING','featuring'),"
        "'featuring')]]")
    return nodes[0] if nodes else None


def _scene_details(tree: Any) -> str:
    paragraphs = []
    for node in tree.xpath(
            "//div[contains(@class,'columns info')]/p[normalize-space()]"):
        text = clean_text(node.text_content())
        if text and text not in ("Read More",):
            paragraphs.append(text)
    if not paragraphs:
        paragraphs = [clean_text(first_text(tree, [
            "//div[contains(@class,'description-format')]",
        ]))]
    return "\n\n".join(part for part in paragraphs if part)


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//div[contains(@class,'vid-title')]//h1",
        "//div[contains(@class,'row info')]//h1",
        "//h1",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    featuring = _featured_heading(tree)
    date = ""
    if featuring is not None:
        previous = featuring.xpath("preceding-sibling::h2[1]")
        if previous:
            date = _parse_date(previous[0].text_content())
    if not date:
        for node in tree.xpath("//div[contains(@class,'columns info')]//h2"):
            candidate = _parse_date(node.text_content())
            if candidate:
                date = candidate
                break
    if date:
        result["date"] = date

    details = _scene_details(tree)
    if details:
        result["details"] = details

    performers: List[Dict[str, Any]] = []
    seen = set()
    if featuring is not None:
        for anchor in featuring.xpath(".//a[normalize-space()]"):
            name = clean_text(anchor.text_content())
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            performer: Dict[str, Any] = {"name": name}
            href = anchor.get("href")
            if href:
                performer["urls"] = [absolute_url(BASE, href)]
            performers.append(performer)
    if performers:
        result["performers"] = performers

    image = first_attr(tree, [
        "//div[contains(@class,'flex-video')]//img"
        "[not(contains(@class,'start'))]/@src",
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    result["studio"] = {"name": "X-Art"}
    tags = _parse_tags(tree)
    if tags:
        result["tags"] = tags

    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
    ])
    scene_url = normalise_scene_url(canonical) or normalise_scene_url(url)
    if scene_url:
        result["urls"] = [scene_url]
    return result


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "(//div[contains(@class,'info-wrapper')]//h1)[1]",
        "(//div[contains(@class,'columns info')]//h1)[1]",
        "(//h1)[1]",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    date = ""
    for node in tree.xpath(
            "//div[contains(@class,'columns info')]//h2"
            "[span[contains(.,'Date')]]"):
        date = _parse_date(node.text_content())
        if date:
            break
    if not date:
        for node in tree.xpath("//div[contains(@class,'columns info')]//h2"):
            date = _parse_date(node.text_content())
            if date:
                break
    if date:
        result["date"] = date

    paragraphs = []
    for node in tree.xpath(
            "//div[contains(@class,'description-format')]//p"
            "[normalize-space()]"):
        text = clean_text(node.text_content())
        if text:
            paragraphs.append(text)
    if not paragraphs:
        text = first_text(tree, [
            "//div[contains(@class,'description-format')]",
        ])
        if text:
            paragraphs.append(text)
    if paragraphs:
        result["details"] = "\n\n".join(paragraphs)

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            "//div[contains(@class,'columns info')]//h2"
            "[span[contains(.,'Model')]]/a[normalize-space()]"):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = anchor.get("href")
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    image = first_attr(tree, [
        "//div[contains(@class,'info-wrapper')]//img"
        "[contains(@class,'info-img')]/@src",
        "//ul[contains(@class,'gallery-block')]//img/@src",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    result["studio"] = {"name": "X-Art"}
    tags = _parse_tags(tree)
    if tags:
        result["tags"] = tags

    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
    ])
    gallery_url = normalise_gallery_url(canonical) or \
        normalise_gallery_url(url)
    if gallery_url:
        result["urls"] = [gallery_url]
    return result


def _fetch(url: str) -> str:
    return get_text(url, site=SITE)


def fetch_scene(url: str) -> Dict[str, Any]:
    target = normalise_scene_url(url)
    if not target:
        return {}
    try:
        markup = _fetch(target)
    except WebError:
        return {}
    return parse_scene(markup, target)


def fetch_gallery(url: str) -> Dict[str, Any]:
    target = normalise_gallery_url(url)
    if not target:
        return {}
    try:
        markup = _fetch(target)
    except WebError:
        return {}
    return parse_gallery(markup, target)


def parse_catalog_results(data: Any,
                          kind: str = "") -> List[Dict[str, Any]]:
    items = (data or {}).get("items") if isinstance(data, dict) else []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        if kind and item.get("kind") != kind:
            continue
        name = clean_text(item.get("name"))
        href = absolute_url(BASE, item.get("url"))
        if not name or not href or href in seen:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"title": name, "urls": [href]}
        thumbnail = item.get("thumbnail")
        if thumbnail:
            card["image"] = absolute_url(BASE, thumbnail)
        results.append(card)
    return results


def search_catalog(query: str, kind: str = "video",
                   limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    params = {"q": text, "type": kind or "all", "category": ""}
    url = CATALOG_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, site=SITE)
    except WebError:
        return []
    return parse_catalog_results(data, kind=kind)[:max(1, limit)]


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
    best = pick_best(search_catalog(query, "video"), query)
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best if best.get("title") else {}


def gallery_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_gallery_url(url):
            gallery = fetch_gallery(url)
            if gallery:
                return gallery
    query = str(payload.get("title") or payload.get("name")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    best = pick_best(search_catalog(query, "gallery"), query)
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        gallery = fetch_gallery(url)
        if gallery:
            return gallery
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
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "galleryByURL": lambda p: fetch_gallery(str(p.get("url") or "")),
        "galleryByFragment": gallery_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
