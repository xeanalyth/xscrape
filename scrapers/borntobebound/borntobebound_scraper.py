#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BornToBeBound."""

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
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://borntobebound.com"
SITE_HOSTS = ("borntobebound.com",)
RUNTIME_RE = re.compile(
    r"(?i)run time(?:\s+\w+)?\s+\d+\s+minutes?"
    r"(?:\s+and\s+\d+\s+seconds?)?\.?")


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
    parts = urllib.parse.urlsplit(_normalise(url))
    path = parts.path or ""
    if not path.startswith("/updates"):
        return False
    query = urllib.parse.parse_qs(parts.query)
    if any(key in query for key in ("attachment_id", "paged", "page_id",
                                    "cat", "tag", "s")):
        return False
    if "p" in query and str(query["p"][0]).isdigit():
        return True
    segments = [part for part in path.split("/") if part]
    return len(segments) >= 2


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"(?i)(?<=\d)(st|nd|rd|th)\b", "", text).strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _details_text(tree: Any) -> str:
    containers = tree.xpath(
        '//div[@class="art-PostContent"][.//div[@id="gallery-1"]]')
    if not containers:
        return ""
    container = containers[0]
    gallery = container.xpath('./div[@id="gallery-1"]')
    gallery_index = container.index(gallery[0]) if gallery else -1
    parts: List[str] = []
    for index, child in enumerate(container):
        if index <= gallery_index:
            continue
        if child.tag not in ("p", "div"):
            continue
        text = clean_text(child.text_content())
        if not text:
            continue
        lowered = text.casefold()
        if (lowered.startswith("run time")
                or "right click here" in lowered
                or "free preview clip" in lowered):
            continue
        parts.append(text)
    details = "\n\n".join(parts)
    return clean_text(RUNTIME_RE.sub("", details)) if details else ""


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//h2[@class="art-PostHeader"]/a',
        '//h2[contains(@class,"art-PostHeader")]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    source_url = _normalise(url)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//h2[contains(@class,"art-PostHeader")]/a/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = absolute_url(source_url or BASE, canonical or source_url)
        result["urls"] = [canonical]
    else:
        canonical = ""

    code = first_attr(tree, [
        '//input[@name="comment_post_ID"]/@value',
    ])
    if not code:
        match = re.search(r"[?&]p=(\d+)", canonical or source_url)
        if match:
            code = match.group(1)
    if code:
        result["code"] = code

    date = _parse_date(first_text(tree, [
        '//div[contains(@class,"art-PostMetadataHeader")]'
        '//div[contains(@class,"art-metadata-icons")]',
    ]))
    if date:
        result["date"] = date

    details = _details_text(tree)
    if details:
        result["details"] = details

    image = first_attr(tree, [
        '(//div[@id="gallery-1"]//img/@src)[1]',
    ])
    if not image:
        images = tree.xpath('//div[@id="gallery-1"]//img/@src')
        image = str(images[0]) if images else ""
    if image:
        image = image.replace("-150x150", "")
        result["image"] = absolute_url(source_url or BASE, image)

    names: List[str] = []
    seen = set()
    for anchor in tree.xpath('//a[@rel="tag"]'):
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        names.append(name)
    if names:
        result["performers"] = [{"name": name} for name in names]
        result["tags"] = normalise_tag_list(names)

    result["studio"] = {"name": "Born to be Bound"}
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="borntobebound")
    except WebError:
        return {}
    return parse_scene(markup, url)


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
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
