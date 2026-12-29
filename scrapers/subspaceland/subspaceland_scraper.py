#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Subspaceland."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

BASE = "https://www.subspaceland.com"
SCENE_RE = re.compile(r"^/video/(?P<performer>[^/]+)/(?P<slug>[^/?#]+)/?$", re.I)


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in ("subspaceland.com", "www.subspaceland.com")


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    return is_site_url(url) and bool(SCENE_RE.match(parts.path))


def _title_from_slug(value: str) -> str:
    text = urllib.parse.unquote(str(value or "")).replace("-", " ").replace("_", " ")
    return " ".join(word.capitalize() for word in text.split())


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    path = urllib.parse.urlsplit(str(url or "")).path
    match = SCENE_RE.match(path)
    title = first_text(tree, ["//h1/text()"])
    if not title or "warning" in title.casefold():
        title = _title_from_slug(match.group("slug")) if match else ""
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    date_text = first_text(tree, ['//p[@class="date"]/text()'])
    date_text = re.sub(r"^\s*Released on\s+", "", date_text, flags=re.I)
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            result["date"] = dt.datetime.strptime(date_text, fmt).strftime("%Y-%m-%d")
            break
        except ValueError:
            continue
    details = first_text(tree, [
        '//div[contains(@class,"description")]//p[contains(@class,"mas_longdescription")]',
    ])
    if details:
        result["details"] = details
    image = first_attr(tree, [
        '//div[contains(@class,"setEntertaiment")]//img/@src',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio = first_attr(tree, ['//div[@id="header"]/a/@title'])
    if studio:
        result["studio"] = {"name": studio}
    tag_names = all_texts(tree, ['//div[@id="tagsInColums"]//li/a/text()'])
    if tag_names:
        result["tags"] = normalise_tag_list(tag_names)
    performers: List[Dict[str, Any]] = []
    if match:
        performer = _title_from_slug(match.group("performer"))
        if performer:
            performers.append({"name": performer})
    extra = all_texts(tree, ['//h2[@class="ml20"]/a/@title'])
    for name in extra:
        if not any(p["name"].casefold() == name.casefold() for p in performers):
            performers.append({"name": name})
    if performers:
        result["performers"] = performers
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="subspaceland")
    except WebError:
        return {}
    return parse_scene(markup, url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search?" + urllib.parse.urlencode({"q": text})
    try:
        markup = get_text(url, site="subspaceland")
    except WebError:
        return []
    tree = parse_html(markup)
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//div[contains(@class,"Movies-results")]//a/@href'):
        link = absolute_url(BASE, anchor)
        if link in seen or not is_scene_url(link):
            continue
        seen.add(link)
        match = SCENE_RE.match(urllib.parse.urlsplit(link).path)
        title = _title_from_slug(match.group("slug")) if match else ""
        results.append({"title": title, "urls": [link]})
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


def _stash_result(value):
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
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
