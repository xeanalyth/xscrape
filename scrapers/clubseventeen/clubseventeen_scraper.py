#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Club Seventeen / Club Sweethearts."""

from __future__ import annotations

import datetime as dt
import os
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
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

BASE = "https://clubsweethearts.com"
SITE_HOSTS = {"clubseventeen.com", "www.clubseventeen.com",
              "clubsweethearts.com", "www.clubsweethearts.com"}
DEFAULT_COOKIES = "confirmation=1"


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
    return path.endswith("video.php") or path.endswith("video-page.php")


def is_gallery_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path
    return path.endswith("photo.php") or path.endswith("photo-page.php")


def _date(value: str) -> str:
    for fmt in ("%d-%m-%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(value.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"(\d{2})-(\d{2})-(\d{4})", value)
    if match:
        return f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
    return ""


def _studio(tree: Any) -> str:
    studio = first_text(tree, [
        '//b[contains(text(),"Studio:")]//b[contains(@class,"special-link")]',
    ])
    if studio:
        return studio
    title = first_text(tree, ["//title"])
    if "Sweethearts" in title:
        return "Club Sweethearts"
    return "ClubSeventeen"


def _performers(tree: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//a[contains(@href,"girl.php")]'):
        name = clean_text(anchor.text_content())
        name = re.sub(r"\s+/\s+.*$", "", name).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    return performers


def _tags(tree: Any) -> List[Dict[str, str]]:
    names = all_texts(tree, [
        '//div[@class="top"]//a[contains(@href,"niche")]/span/text()',
        '//a[contains(@href,"niche")]/text()',
    ])
    return normalise_tag_list(names) if names else []


def _details(tree: Any) -> str:
    return first_text(tree, [
        '//div[@class="bottom"]/p[@class="mt-0 hidden-lg"]',
        '//meta[@name="description"]/@content',
    ])


def _date_text(tree: Any) -> str:
    text = first_text(tree, [
        '//div[@class="top"]/p[contains(.,"DATE ADDED:")]',
        "//i[contains(@class,'fa-calendar')]/following-sibling::b",
    ])
    match = re.search(r"\d{2}-\d{2}-\d{4}", text)
    if match:
        return match.group(0)
    match = re.search(r"[A-Z][a-z]+ \d{1,2}, \d{4}", text)
    return match.group(0) if match else text


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//h3[contains(@class,"dvd-title")]/span',
        '//h1[contains(@class,"update-info-title")]',
        '//meta[@property="og:title"]/@content',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    date = _date(_date_text(tree))
    if date:
        result["date"] = date
    details = _details(tree)
    if details:
        result["details"] = details
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    tags = _tags(tree)
    if tags:
        result["tags"] = tags
    image = first_attr(tree, [
        '//video[@id="portal-video"]/@poster',
        '//div[contains(@class,"video-wrapper")]/div/@data-image',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    result["studio"] = {"name": _studio(tree)}
    return result


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    scene = parse_scene(markup, url)
    if not scene:
        return {}
    keep = ("title", "details", "urls", "date", "studio", "performers",
            "tags", "image")
    return {key: scene[key] for key in keep if key in scene}


def _fetch(url: str) -> str:
    cookies = str(os.environ.get("CLUBSEVENTEEN_COOKIES") or
                  DEFAULT_COOKIES).strip()
    headers = {"Cookie": cookies} if cookies else None
    return get_text(url, site="clubseventeen", headers=headers)


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    if "/verify" in markup[:2000] or "id=\"confirmationModal\"" in markup:
        # The public landing page is shown instead of a member scene page.
        return {}
    return parse_scene(markup, url)


def fetch_gallery(url: str) -> Dict[str, Any]:
    if not is_gallery_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    if "/verify" in markup[:2000] or "id=\"confirmationModal\"" in markup:
        return {}
    return parse_gallery(markup, url)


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


def gallery_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_gallery_url(url):
            gallery = fetch_gallery(url)
            if gallery:
                return gallery
    return {}


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "galleryByURL": lambda p: fetch_gallery(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
