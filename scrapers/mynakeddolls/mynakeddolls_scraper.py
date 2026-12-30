#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for MyNakedDolls (mndmag.com)."""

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

BASE = "https://mndmag.com"
SITE_HOSTS = {
    "mndmag.com", "www.mndmag.com",
    "mynakeddolls.com", "www.mynakeddolls.com",
}
STUDIO_NAME = "My Naked Dolls"
DATE_FORMATS = (
    "%B %d %Y", "%b %d %Y", "%B %d, %Y", "%b %d, %Y",
    "%d %B %Y", "%d %b %Y", "%Y-%m-%d",
)


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: Any) -> bool:
    text = _normalise_url(url)
    try:
        host = (urllib.parse.urlsplit(text).hostname or "").lower()
    except ValueError:
        return False
    return host in SITE_HOSTS


def is_scene_url(url: Any) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise_url(url)).path
    segments = [part for part in path.split("/") if part]
    return len(segments) >= 2 and segments[0].lower() == "updates"


def is_gallery_url(url: Any) -> bool:
    return is_scene_url(url)


def _parse_date(value: Any) -> str:
    text = clean_text(value)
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


def _meta_date(tree: Any) -> str:
    for xpath in (
        '//meta[@property="article:published_time"]/@content',
        '//meta[@name="date"]/@content',
        '//time/@datetime',
        '//meta[@property="og:updated_time"]/@content',
    ):
        value = first_attr(tree, [xpath])
        parsed = _parse_date(value)
        if parsed:
            return parsed
    return ""


def _performers(tree: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        "//div[contains(@class,'card-header')]"
        "//div[contains(@class,'custom-header-title')]//h3/a"
        "[contains(@href,'/portfolio/')]")
    if not anchors:
        anchors = tree.xpath(
            "//div[contains(@class,'card-header')]"
            "//div[contains(@class,'custom-header-title')]//h3")
    for node in anchors:
        if getattr(node, "tag", "") == "a":
            name = clean_text(node.text_content())
            href = str(node.get("href") or "").strip()
        else:
            anchor = node.xpath(".//a/@href")
            href = str(anchor[0]).strip() if anchor else ""
            name = clean_text(node.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    return performers


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//h2[@class='page-title']",
        "//div[contains(@class,'custom-header-title')]/h3",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    details = first_text(tree, ["//h3[@class='page-subtitle']"])
    if details:
        result["details"] = details
    tag_values = [
        clean_text(node.text_content())
        for node in tree.xpath("//a[@rel='tag']")
    ]
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)
    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    result["studio"] = {"name": STUDIO_NAME}
    date = _meta_date(tree)
    if date:
        result["date"] = date
    image = first_attr(tree, [
        "//div[contains(@class,'gallery-box')]//img/@src",
        "//div[contains(@class,'custom-photo')]//img/@src",
        "//div[@id='lightgallery']//img/@src",
        "//meta[@property='og:image']/@content",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    return result


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    result = parse_scene(markup, url)
    result.pop("image", None)
    return result


def parse_portfolio_date(markup: str, target_url: str) -> str:
    tree = parse_html(markup)
    if tree is None:
        return ""
    target_path = urllib.parse.urlsplit(
        _normalise_url(target_url)).path.rstrip("/").lower()
    if not target_path:
        return ""
    for anchor in tree.xpath("//a[contains(@href,'/updates/')]"):
        href = absolute_url(BASE, anchor.get("href"))
        if urllib.parse.urlsplit(href).path.rstrip("/").lower() != target_path:
            continue
        parent = anchor.getparent()
        candidates = anchor.xpath(".//h6")
        if parent is not None:
            candidates = list(candidates) + list(parent.xpath(".//h6"))
        for node in candidates:
            date = _parse_date(node.text_content())
            if date:
                return date
    return ""


def _fetch_portfolio_date(target_url: str,
                          performer_urls: List[str]) -> str:
    for portfolio_url in performer_urls:
        if not is_site_url(portfolio_url):
            continue
        try:
            markup = get_text(portfolio_url, site="mynakeddolls")
        except WebError:
            continue
        date = parse_portfolio_date(markup, target_url)
        if date:
            return date
    return ""


def _fill_date(result: Dict[str, Any], url: str) -> Dict[str, Any]:
    if not result or result.get("date"):
        return result
    performer_urls: List[str] = []
    for performer in result.get("performers") or []:
        if isinstance(performer, dict):
            for item in performer.get("urls") or []:
                performer_urls.append(str(item))
    target_url = (result.get("urls") or [url])[0]
    date = _fetch_portfolio_date(target_url, performer_urls)
    if date:
        result["date"] = date
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="mynakeddolls")
    except WebError:
        return {}
    return _fill_date(parse_scene(markup, target), target)


def fetch_gallery(url: str) -> Dict[str, Any]:
    if not is_gallery_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="mynakeddolls")
    except WebError:
        return {}
    return _fill_date(parse_gallery(markup, target), target)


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
        "galleryByURL": lambda p: fetch_gallery(str(p.get("url") or "")),
        "galleryByFragment": gallery_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
