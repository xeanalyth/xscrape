#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Femjoy scenes, galleries and search."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.femjoy.com"
CANONICAL_BASE = "https://femjoy.com"
SITE_DOMAIN = "femjoy.com"


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host == SITE_DOMAIN or host.endswith("." + SITE_DOMAIN)


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path
    if not path.startswith("/post/"):
        return False
    return bool(path[len("/post/"):].strip("/"))


def is_gallery_url(url: str) -> bool:
    return is_scene_url(url)


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(
        r"released\s+on\s+([A-Za-z]{3,9}\.?\s+\d{1,2},\s+\d{4})",
        text, re.I)
    if match:
        text = match.group(1)
    else:
        match = re.search(r"\b([A-Za-z]{3,9}\.?\s+\d{1,2},\s+\d{4})\b",
                          text)
        if match:
            text = match.group(1)
    text = text.replace(".", "") if re.match(r"^[A-Za-z]{3}\.\s", text) \
        else text
    text = re.sub(r"\s+", " ", text).strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    return match.group(1) if match else ""


def _post_container(tree: Any) -> Any:
    nodes = tree.xpath("//div[contains(@class,'post_details')]")
    return nodes[0] if nodes else tree


def _title_from_page(tree: Any) -> str:
    container = _post_container(tree)
    title = first_text(container, [
        "./h1[contains(@class,'post_title')][1]/span[last()]",
        ".//h1[contains(@class,'post_title')][1]/span[last()]",
    ])
    if not title:
        title = first_text(container, [
            "./h1[contains(@class,'post_title')][1]",
        ])
    if not title:
        title = first_attr(tree, [
            "//meta[@property='og:title']/@content",
        ]) or first_text(tree, ["//title"])
        title = re.sub(r"\s*-\s*FEMJOY\s*$", "", title, flags=re.I).strip()
        title = re.sub(r"^.+?\s+-\s+", "", title, count=1).strip()
    return title


def _collect_tags(tree: Any) -> List[Dict[str, str]]:
    names: List[str] = []
    for selector in (
        "//div[contains(@class,'post_tags')]//a",
        "//div[contains(@class,'tag_list')]//a",
        "//div[contains(@class,'tags')]//a",
        "//ul[contains(@class,'tags')]//a",
        "//a[starts-with(@href,'/tags/') or contains(@href,'/tags/')]",
    ):
        for anchor in tree.xpath(selector):
            text = clean_text(anchor.text_content())
            if text:
                names.append(text)
    for xpath in ("//meta[@name='keywords']/@content",):
        value = first_attr(tree, [xpath])
        if value:
            for item in re.split(r"[,;\n]+", value):
                text = clean_text(item)
                if text:
                    names.append(text)
    return normalise_tag_list(names)


def _parse_post(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = _title_from_page(tree)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    container = _post_container(tree)

    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or str(url or "").strip()
    if canonical:
        result["urls"] = [absolute_url(CANONICAL_BASE, canonical)]

    result["studio"] = {"name": "Femjoy"}

    date_text = first_text(container, [
        "./h2[contains(@class,'post_title')][1]",
        ".//h2[contains(@class,'post_title')][1]",
    ])
    date = _parse_date(date_text)
    if date:
        result["date"] = date

    director = first_text(container, [
        "./h2[contains(@class,'post_title')][1]/a[1]",
        ".//h2[contains(@class,'post_title')][1]/a[1]",
    ])
    if director and director.casefold() != "femjoy":
        result["director"] = director

    performers: List[Dict[str, Any]] = []
    seen = set()
    for link in container.xpath(
            "./h1[contains(@class,'post_title')][1]/a"
            "[not(contains(@class,'add_favorite'))]"
            "|.//h1[contains(@class,'post_title')][1]/a"
            "[not(contains(@class,'add_favorite'))]"):
        name = clean_text(link.text_content())
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(link.get("href") or "").strip()
        if href and href not in ("/join", "/login"):
            performer["urls"] = [absolute_url(CANONICAL_BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    details = first_text(container, [
        ".//*[contains(@class,'post_description')]",
        "//*[@class='post_description']",
    ])
    if details:
        result["details"] = details

    tags = _collect_tags(tree)
    if tags:
        result["tags"] = tags

    image = first_attr(tree, [
        "//meta[@name='twitter:image']/@content",
        "//meta[@property='og:image']/@content",
    ])
    if image:
        result["image"] = absolute_url(CANONICAL_BASE, image)
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    return _parse_post(markup, url)


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    result = _parse_post(markup, url)
    result.pop("director", None)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="femjoy")
    except WebError:
        return {}
    return parse_scene(markup, url)


def fetch_gallery(url: str) -> Dict[str, Any]:
    if not is_gallery_url(url):
        return {}
    try:
        markup = get_text(url, site="femjoy")
    except WebError:
        return {}
    return parse_gallery(markup, url)


def _post_id_for(node: Any) -> str:
    current = node
    for _ in range(5):
        if current is None:
            break
        value = current.get("data-post-id") or current.get("data-xlabs-bookmark")
        if value:
            match = re.search(r"(\d+)", str(value))
            if match:
                return match.group(1)
        current = current.getparent()
    return ""


def _parse_search_cards(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for preview in tree.xpath(
            "//div[contains(@class,'post_video')]//a[contains(@class,'preview')]"
            "|//a[contains(@class,'preview')]"):
        title = clean_text(preview.get("title"))
        if not title:
            container = preview.getparent()
            for _ in range(3):
                if container is None:
                    break
                links = container.xpath(".//h1//a[@title]")
                if links:
                    title = clean_text(links[0].get("title"))
                    break
                container = container.getparent()
        if not title:
            continue
        href = str(preview.get("href") or "").strip()
        absolute = ""
        if href and href not in ("/join", "/login"):
            candidate = absolute_url(CANONICAL_BASE, href)
            if is_scene_url(candidate):
                absolute = candidate
        if not absolute:
            post_id = _post_id_for(preview)
            if post_id:
                absolute = f"{CANONICAL_BASE}/post/{post_id}"
        if not absolute:
            continue
        key = absolute.casefold()
        if key in seen:
            continue
        seen.add(key)
        item: Dict[str, Any] = {"title": title, "urls": [absolute]}
        image = str(preview.get("data-media-poster") or "").strip()
        if not image:
            container = preview.getparent()
            if container is not None:
                image = first_attr(container, [".//img/@src"])
        if image:
            item["image"] = absolute_url(CANONICAL_BASE, image)
        date_text = ""
        container = preview.getparent()
        for _ in range(4):
            if container is None:
                break
            dates = container.xpath(
                ".//span[contains(@class,'posted_on')]")
            if dates:
                date_text = clean_text(dates[0].text_content())
                break
            container = container.getparent()
        date = _parse_date(date_text)
        if date:
            item["date"] = date
        results.append(item)
        if len(results) >= limit:
            break
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/videos?s=" + urllib.parse.quote_plus(text)
    try:
        markup = get_text(url, site="femjoy")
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


def gallery_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_gallery_url(url):
            gallery = fetch_gallery(url)
            if gallery:
                return gallery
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
        "galleryByURL": lambda p: fetch_gallery(str(p.get("url") or "")),
        "galleryByFragment": gallery_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
