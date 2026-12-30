#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Slim4k scenes and models."""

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

BASE = "https://www.slim4k.com"
SITE_HOSTS = {"slim4k.com", "www.slim4k.com"}
STUDIO_NAME = "Slim4K"
DATE_FORMATS = (
    "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y",
    "%B %d %Y", "%b %d %Y",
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
    return len(segments) >= 2 and segments[0].lower() == "videos"


def is_performer_url(url: Any) -> bool:
    if not is_site_url(url):
        return False
    segments = _segments(url)
    return len(segments) >= 2 and segments[0].lower() == "models"


def _parse_absolute_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(
        r"\b([A-Z][a-z]+)\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if match:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    " ".join(match.groups()), fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if match:
        return match.group(0)
    return ""


def _subtract_years(value: dt.datetime, years: int) -> dt.datetime:
    try:
        return value.replace(year=value.year - years)
    except ValueError:
        return value.replace(year=value.year - years, day=28)


def _parse_date(value: Any, now: Optional[dt.datetime] = None) -> str:
    text = clean_text(value)
    if not text:
        return ""
    absolute = _parse_absolute_date(text)
    if absolute:
        return absolute
    reference = now or dt.datetime.now(dt.timezone.utc)
    lowered = text.casefold()
    if lowered == "today":
        return reference.strftime("%Y-%m-%d")
    if lowered == "yesterday":
        return (reference - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    match = re.search(
        r"(\d+)\s+(year|month|week|day|hour)s?\s+ago", lowered)
    if not match:
        return ""
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "year":
        result = _subtract_years(reference, amount)
    elif unit == "month":
        result = reference - dt.timedelta(days=30 * amount)
    elif unit == "week":
        result = reference - dt.timedelta(weeks=amount)
    elif unit == "day":
        result = reference - dt.timedelta(days=amount)
    else:
        result = reference - dt.timedelta(hours=amount)
    return result.strftime("%Y-%m-%d")


def _item_block(tree: Any, label: str) -> Any:
    wanted = label.casefold().rstrip(":")
    for block in tree.xpath("//div[contains(@class,'item')]"):
        text = clean_text(block.text_content())
        if text.casefold().startswith(wanted):
            return block
    return None


def _item_links(tree: Any, label: str) -> List[Any]:
    block = _item_block(tree, label)
    if block is None:
        return []
    return block.xpath(".//a")


def parse_scene(markup: str, url: str = "", *,
                now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_attr(tree, [
        '//meta[@property="og:title"]/@content',
        '//meta[@name="og:title"]/@content',
    ]) or first_text(tree, ["//h1"])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": clean_text(title)}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    details = ""
    desc_block = _item_block(tree, "Description")
    if desc_block is not None:
        details = clean_text(desc_block.text_content())
        details = re.sub(r"^Description:\s*", "", details,
                         flags=re.I).strip()
    if not details:
        details = first_attr(tree, [
            '//meta[@property="og:description"]/@content',
            '//meta[@name="description"]/@content',
        ])
    if details:
        result["details"] = details
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio_links = _item_links(tree, "Site")
    for anchor in studio_links:
        name = clean_text(anchor.text_content())
        if name:
            result["studio"] = {"name": name}
            break
    if "studio" not in result:
        result["studio"] = {"name": STUDIO_NAME}
    tag_values: List[str] = []
    for label in ("Categories", "Tags"):
        for anchor in _item_links(tree, label):
            text = clean_text(anchor.text_content())
            if text:
                tag_values.append(text)
    if tag_values:
        tags = normalise_tag_list(tag_values)
        if tags:
            result["tags"] = tags
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in _item_links(tree, "Models"):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    submitted = first_text(tree, [
        "//span[starts-with(normalize-space(.),'Submitted:')]/em",
        "//div[contains(@class,'item')]/span[starts-with(normalize-space(.),'Submitted:')]",
    ])
    if not submitted:
        block = _item_block(tree, "Submitted")
        if block is not None:
            submitted = clean_text(block.text_content())
    date = _parse_date(submitted, now)
    if date:
        result["date"] = date
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, ["//h2"])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name, "gender": "Female"}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    image = first_attr(tree, [
        "//div[contains(@class,'block-model')]//img/@src",
        "//div[contains(@class,'block-model')]//img/@data-original",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    rows: Dict[str, str] = {}
    for item in tree.xpath("//ul[contains(@class,'model-list')]/li"):
        text = clean_text(item.text_content())
        if ":" not in text:
            continue
        label, value = text.split(":", 1)
        label = label.strip().casefold()
        value = value.strip()
        if label and value and label not in rows:
            rows[label] = value
    for field, keys in (
        ("height", ("height",)),
        ("weight", ("weight",)),
        ("measurements", ("parameters", "measurements")),
        ("eye_color", ("eye color", "eyes")),
        ("hair_color", ("hair color", "hair")),
        ("country", ("country", "nationality")),
    ):
        for key in keys:
            if rows.get(key):
                result[field] = rows[key]
                break
    for key in ("birthdate", "birth date", "date of birth", "born"):
        if rows.get(key):
            birthdate = _parse_absolute_date(rows[key])
            if birthdate:
                result["birthdate"] = birthdate
            break
    details = first_text(tree, ["//div[contains(@class,'desc')]"])
    if details and details.casefold() != "no description":
        result["details"] = details
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="slim4k")
    except WebError:
        return {}
    return parse_scene(markup, target)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="slim4k")
    except WebError:
        return {}
    return parse_performer(markup, target)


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
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
