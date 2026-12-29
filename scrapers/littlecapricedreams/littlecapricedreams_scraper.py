#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Little Caprice Dreams."""

from __future__ import annotations

import html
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
    get_json, get_text, parse_html,
)

BASE = "https://www.littlecaprice-dreams.com"
PROJECT_RE = re.compile(r"^/project/(?P<slug>[^/?#]+)/?", re.I)
MODEL_RE = re.compile(r"^/model/(?P<slug>[^/?#]+)/?", re.I)
STUDIOS = {
    "buttmuse": "BUTTMuse",
    "caprice-divas": "Caprice Divas",
    "nasstyx": "NASSTYx",
    "porn-lifestyle": "Pornlifestyle",
    "pov-dreams": "POVdreams",
    "streetfuck": "STREETFUCK",
    "superprivatex": "SuperprivateX",
    "virtual-reality": "Virtual Reality",
    "wecumtoyou": "Wecumtoyou",
    "xpervo": "Xpervo",
}


def normalise_url(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(normalise_url(url)).hostname or "").lower()
    return host in ("littlecaprice-dreams.com", "www.littlecaprice-dreams.com")


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(normalise_url(url))
    return is_site_url(url) and bool(PROJECT_RE.match(parts.path))


def is_performer_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(normalise_url(url))
    return is_site_url(url) and bool(MODEL_RE.match(parts.path))


def _player_image(player_url: str) -> str:
    if not player_url:
        return ""
    try:
        markup = get_text(player_url, site="littlecapricedreams")
    except WebError:
        return ""
    tree = parse_html(markup)
    return first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
    ])


def parse_scene(markup: str, url: str = "",
                image_loader=_player_image) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    project = tree.xpath('//div[@id="main-project-content"]')
    root = project[0] if project else tree
    title = first_text(root, [".//h1"])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//meta[@property="og:url"]/@content',
        '//link[@rel="canonical"]/@href',
    ]) or (url or "")
    if canonical:
        result["urls"] = [canonical]
    details = first_text(root, [".//div[contains(@class,'desc-text')]"])
    if details:
        result["details"] = details
    date_text = first_attr(tree, [
        '//meta[@property="og:published_time"]/@content',
        '//meta[@name="og:published_time"]/@content',
    ])
    match = re.match(r"(\d{4}-\d{2}-\d{2})", date_text or "")
    if match:
        result["date"] = match.group(1)
    classes = root.get("class") if hasattr(root, "get") else ""
    studio = None
    for key, label in STUDIOS.items():
        if re.search(r"(?:^|\s)category_" + re.escape(key) + r"(?:\s|$)",
                     str(classes or "")):
            studio = label
            break
    if not studio:
        for key, label in STUDIOS.items():
            if re.search(r"(?:^|\s)project-" + re.escape(key) + r"(?:\s|$)",
                         str(classes or "")):
                studio = label
                break
    if studio:
        result["studio"] = {"name": studio}
    performers: List[Dict[str, Any]] = []
    for anchor in root.xpath(
            './/div[contains(@class,"project-models")]//a'):
        name = clean_text(anchor.text_content())
        if not name:
            continue
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    tag_names = all_texts(
        root, ['.//div[contains(@class,"project-tags")]//a[@data-count]'])
    if tag_names:
        result["tags"] = normalise_tag_list(tag_names)
    player = first_attr(root, [
        './/iframe[contains(@class,"bunny-cdn-content-iframe")]/@src',
    ])
    image = ""
    if player:
        try:
            image = image_loader(absolute_url(BASE, player))
        except Exception:
            image = ""
    if not image:
        image = first_attr(tree, [
            '//meta[@property="og:image"]/@content',
            '//meta[@name="og:image"]/@content',
        ])
    if image:
        result["image"] = image
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, ["//h1"])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//meta[@property="og:url"]/@content',
        '//link[@rel="canonical"]/@href',
    ]) or (url or "")
    if canonical:
        result["urls"] = [canonical]
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//img[contains(@class,"img-poster")]/@src',
    ])
    if image:
        result["images"] = [image]
    info = first_text(tree, [".//div[@class='model-page']//div[@class='info']"])
    if info:
        result["details"] = info
    header = first_text(tree, [
        "//div[@class='model-page']//h2[1]"])
    country_match = re.search(r"Nationality:\s*([^|<]+)", header or "")
    if country_match:
        result["country"] = country_match.group(1).strip()
    return result


def search_scenes(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/wp-json/wp/v2/project?" + urllib.parse.urlencode(
        {"search": text, "per_page": str(limit), "_embed": "1"})
    try:
        data = get_json(url, site="littlecapricedreams")
    except WebError:
        return []
    results: List[Dict[str, Any]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        title = clean_text((item.get("title") or {}).get("rendered"))
        link = str(item.get("link") or "").strip()
        if not title or not link:
            continue
        card: Dict[str, Any] = {"title": title, "urls": [link]}
        embedded = item.get("_embedded") or {}
        media = embedded.get("wp:featuredmedia") or []
        if isinstance(media, list) and media and isinstance(media[0], dict):
            image = str(media[0].get("source_url") or "").strip()
            if image:
                card["image"] = image
        results.append(card)
    return results


def search_performers(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/wp-json/wp/v2/model?" + urllib.parse.urlencode(
        {"search": text, "per_page": str(limit), "_embed": "1"})
    try:
        data = get_json(url, site="littlecapricedreams")
    except WebError:
        return []
    results: List[Dict[str, Any]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        name = clean_text((item.get("title") or {}).get("rendered"))
        link = str(item.get("link") or "").strip()
        if not name or not link:
            continue
        card: Dict[str, Any] = {"name": name, "urls": [link]}
        embedded = item.get("_embedded") or {}
        media = embedded.get("wp:featuredmedia") or []
        if isinstance(media, list) and media and isinstance(media[0], dict):
            image = str(media[0].get("source_url") or "").strip()
            if image:
                card["images"] = [image]
        results.append(card)
    return results


def fetch_scene(type_: str, url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="littlecapricedreams")
    except WebError:
        return {}
    return parse_scene(markup, url)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="littlecapricedreams")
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
            values.extend(str(item).strip() for item in value if str(item).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene("scene", url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name") or "").strip()
    results = search_scenes(query)
    best = pick_best(results, query)
    return best or (results[0] if results else {})


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    query = str(payload.get("name") or payload.get("title") or "").strip()
    results = search_performers(query)
    best = pick_best(results, query, keys=("name", "title"))
    return best or (results[0] if results else {})


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene("scene", str(p.get("url") or "")),
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("title") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName", "performerByName"),
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
