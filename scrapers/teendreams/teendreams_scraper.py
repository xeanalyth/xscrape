#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Teen Dreams scenes and photo galleries."""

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
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://teendreams.com"
SITE_HOSTS = {
    "teendreams.com", "www.teendreams.com",
    "teen-depot.com", "www.teen-depot.com",
}
DATE_FORMATS = (
    "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y",
    "%Y-%m-%d", "%B %d %Y", "%b %d %Y",
)


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: Any) -> str:
    try:
        return (urllib.parse.urlsplit(_normalise_url(url)).hostname
                or "").lower()
    except ValueError:
        return ""


def is_site_url(url: Any) -> bool:
    return _host(url) in SITE_HOSTS


def _segments(url: Any) -> List[str]:
    return [part for part in urllib.parse.urlsplit(
        _normalise_url(url)).path.split("/") if part]


def is_scene_url(url: Any) -> bool:
    if not is_site_url(url):
        return False
    segments = _segments(url)
    return (len(segments) >= 3 and segments[0].lower() == "t4"
            and segments[1].lower() == "trailers")


def is_gallery_url(url: Any) -> bool:
    if not is_site_url(url):
        return False
    segments = _segments(url)
    return (len(segments) >= 3 and segments[0].lower() == "t4"
            and segments[1].lower() == "scenes")


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    text = re.sub(r"^Released:\s*", "", text, flags=re.I).strip()
    if not text:
        return ""
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if match:
        return match.group(0)
    match = re.search(
        r"\b([A-Z][a-z]+)\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if match:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    " ".join(match.groups()), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _performers(tree: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for node in tree.xpath(
            "//h3[contains(@class,'item-name')]//span"):
        raw = clean_text(node.text_content())
        if not raw:
            continue
        for part in re.split(r"\s*&\s*", raw):
            name = clean_text(part)
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            performers.append({"name": name})
    return performers


def _tags(tree: Any) -> List[Dict[str, str]]:
    values: List[str] = []
    for xpath in (
        "//div[contains(@class,'tags')]//a",
        "//ul[contains(@class,'tags')]//a",
        "//div[contains(@class,'categories')]//a",
        "//ul[contains(@class,'categories')]//a",
        "//a[contains(@href,'/t4/tags/')]",
    ):
        for node in tree.xpath(xpath):
            text = clean_text(node.text_content())
            if text:
                values.append(text)
    if not values:
        keywords = first_attr(tree, ['//meta[@name="keywords"]/@content'])
        if keywords:
            values.extend(
                part.strip() for part in keywords.split(",") if part.strip())
    if not values:
        # The current site exposes model attributes instead of tag links.
        for item in tree.xpath(
                "//ul[contains(@class,'content-details')]/li"):
            bold = item.xpath("./b")
            if not bold:
                continue
            value = clean_text(bold[0].text_content())
            label = clean_text(item.text).casefold().rstrip(":")
            if not value or not label:
                continue
            if label in {"hair color", "location", "ethnicity", "eye color",
                         "body type"}:
                values.append(value)
            elif label in {"tits size", "breast size", "cup size"}:
                values.append(f"{value} Tits")
    return normalise_tag_list(values) if values else []


def _scene_image(tree: Any, base_url: str) -> str:
    poster = ""
    base_href = first_attr(tree, ["//base/@href"]) or base_url
    for script in tree.xpath(
            "//script[contains(.,'video_content')]"):
        match = re.search(
            r"""poster\s*=\s*(['"])(.*?)\1""", script.text_content())
        if match:
            poster = match.group(2).strip()
            break
    if not poster:
        poster = first_attr(tree, [
            "//meta[@property='og:image']/@content",
            "//img[contains(@class,'update_thumb')]/@src",
        ])
    if not poster:
        return ""
    image = absolute_url(base_href, poster)
    image = re.sub(r"-[1-4]x(\.\w+)$", r"-full\1", image)
    return image


def _parse_page(markup: str, url: str = "", *,
                kind: str = "scene") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    base_href = first_attr(tree, ["//base/@href"])
    if "/verify/" in (canonical or "").lower():
        return {}
    if "/verify/" in (base_href or "").lower() and not canonical:
        return {}
    title = first_attr(tree, [
        "//meta[@property='og:title']/@content",
        "//meta[@name='og:title']/@content",
    ]) or first_text(tree, ["//h1"])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": clean_text(title)}
    page_url = canonical or _normalise_url(url)
    if page_url:
        result["urls"] = [absolute_url(BASE, page_url)]
    details = first_text(tree, [
        "//p[@class='description' and not(contains(.,'Deprecated'))]",
    ])
    if details:
        result["details"] = details
    date_text = first_text(tree, ["//div[@class='content-date']"])
    if not date_text:
        date_text = first_attr(tree, [
            '//meta[@property="video:release_date"]/@content',
            '//meta[@property="article:published_time"]/@content',
        ])
    date = _parse_date(date_text)
    if date:
        result["date"] = date
    studio_name = first_attr(tree, [
        "//meta[@name='author']/@content",
    ])
    if studio_name:
        result["studio"] = {"name": studio_name}
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    tags = _tags(tree)
    if tags:
        result["tags"] = tags
    if kind == "scene":
        image = _scene_image(tree, _normalise_url(url) or BASE)
        if image:
            result["image"] = image
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    return _parse_page(markup, url, kind="scene")


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    return _parse_page(markup, url, kind="gallery")


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="teendreams")
    except WebError:
        return {}
    return parse_scene(markup, target)


def fetch_gallery(url: str) -> Dict[str, Any]:
    if not is_gallery_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="teendreams")
    except WebError:
        return {}
    return parse_gallery(markup, target)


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


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "galleryByURL": lambda p: fetch_gallery(
            str(p.get("url") or "")),
        "galleryByFragment": gallery_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
