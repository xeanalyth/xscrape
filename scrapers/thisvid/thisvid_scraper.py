#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ThisVid scenes and member profiles."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://thisvid.com"
SITE_HOSTS = {"thisvid.com", "www.thisvid.com"}
STUDIO_NAME = "ThisVid"
COUNTRY_MAP = {"United States": "USA"}
DATE_FORMATS = (
    "%d %B, %Y", "%d %B %Y", "%B %d, %Y", "%B %d %Y",
    "%Y-%m-%d",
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
    return (len(segments) == 2 and segments[0].lower() == "members"
            and segments[1].isdigit())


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
    return ""


def _json_ld(tree: Any) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for node in tree.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(node.text_content())
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items.append(data)
        elif isinstance(data, list):
            items.extend(item for item in data if isinstance(item, dict))
    return items


def _relative_date(value: Any, now: Optional[dt.datetime] = None) -> str:
    text = clean_text(value).casefold()
    if not text:
        return ""
    reference = now or dt.datetime.now(dt.timezone.utc)
    if text in {"today", "just now"}:
        return reference.strftime("%Y-%m-%d")
    if text == "yesterday":
        return (reference - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    match = re.search(
        r"(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago", text)
    if not match:
        return ""
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "year":
        try:
            result = reference.replace(year=reference.year - amount)
        except ValueError:
            result = reference.replace(
                year=reference.year - amount, day=28)
    elif unit == "month":
        result = reference - dt.timedelta(days=30 * amount)
    elif unit == "week":
        result = reference - dt.timedelta(weeks=amount)
    elif unit == "day":
        result = reference - dt.timedelta(days=amount)
    elif unit == "hour":
        result = reference - dt.timedelta(hours=amount)
    elif unit == "minute":
        result = reference - dt.timedelta(minutes=amount)
    else:
        result = reference - dt.timedelta(seconds=amount)
    return result.strftime("%Y-%m-%d")


def _duration_seconds(value: Any) -> int:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return 0
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0))
    )
    return total if total > 0 else 0


def _video_models(tree: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    # Some videos expose model names in the player flashvars.
    for script in tree.xpath("//script"):
        text = script.text_content()
        match = re.search(r"video_models\s*:\s*'([^']*)'", text)
        if not match:
            continue
        for part in match.group(1).split(","):
            name = clean_text(part)
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                performers.append({"name": name})
        if performers:
            break
    for anchor in tree.xpath(
            "//ul[contains(@class,'description')]//a"
            "[contains(@href,'/models/') or contains(@href,'/pornstars/')]"):
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        performers.append(performer)
    return performers


def parse_scene(markup: str, url: str = "", *,
                now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//div[contains(@class,'container')]"
        "//div[contains(@class,'headline')]//h1",
        "//h1",
    ])
    if not title:
        title = first_attr(tree, [
            '//meta[@property="og:title"]/@content',
        ])
        title = re.sub(r"\s*-\s*ThisVid\.com\s*$", "", title,
                       flags=re.I).strip()
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    description_block = first_text(tree, [
        "//ul[@class='description']//li//p",
        "//ul[@class='description']//li[1]",
    ])
    # Avoid treating labels such as "Categories:" as a description.
    if description_block and not re.match(
            r"^(Categories|Tags|Added by)\s*:", description_block, re.I):
        result["details"] = description_block
    tag_values = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            "//ul[@class='description']//a[contains(@href,'/tags/') "
            "or contains(@href,'/categories/')]")
    ]
    video = next(
        (item for item in _json_ld(tree)
         if item.get("@type") == "VideoObject"), {})
    if not tag_values and video.get("keywords"):
        tag_values = [
            part.strip() for part in str(video["keywords"]).split(",")
            if part.strip()
        ]
    tag_values = [value for value in tag_values if value]
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)
    performers = _video_models(tree)
    if not performers:
        uploader = tree.xpath(
            "//ul[@class='description']//a[contains(@class,'author')]"
            "|//ul[@class='description']//li[contains(.,'Added by')]//a[1]")
        for anchor in uploader[:1]:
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
    code = ""
    embed_url = first_attr(tree, [
        '//meta[@property="og:video:url"]/@content',
        '//meta[@property="og:video"]/@content',
    ]) or str(video.get("embedUrl") or "")
    match = re.search(r"/(\d+)/?$", embed_url)
    if match:
        code = match.group(1)
    if not code:
        video_id = first_attr(tree, [
            "//div[contains(@class,'video-id')]/@data-video-id",
        ])
        if video_id.isdigit():
            code = video_id
    if code:
        result["code"] = code
    date = ""
    if video.get("uploadDate"):
        date = _parse_date(str(video["uploadDate"]).split("T", 1)[0])
    if not date:
        added = re.search(
            r"Added:\s*([^<]+?)(?:\s*Duration:|\s*Viewed:|$)",
            clean_text(tree.text_content()))
        if added:
            date = _relative_date(added.group(1), now)
    if date:
        result["date"] = date
    duration = _duration_seconds(video.get("duration"))
    if duration:
        result["duration"] = duration
    result["studio"] = {"name": STUDIO_NAME, "url": BASE + "/"}
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        "//div[@class='profile']//div[@class='case']"
        "//div[@class='case-left']//span[contains(text(),'Name')]/strong",
        "//div[@class='profile-menu']//div[@class='headline']//h2",
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]
    birthdate_text = first_text(tree, [
        "//div[@class='profile']//div[@class='case']"
        "//div[@class='case-left']//span[contains(text(),'Birth')]/strong",
    ])
    birthdate = _parse_date(birthdate_text)
    if birthdate:
        result["birthdate"] = birthdate
    country_text = first_text(tree, [
        "//div[@class='profile']//div[@class='case']"
        "//div[@class='case-left']"
        "//span[contains(text(),'Country') or contains(text(),'Location')]"
        "/strong",
    ])
    if country_text:
        country = re.sub(r"^.*,\s*", "", country_text).strip()
        country = COUNTRY_MAP.get(country, country)
        if country:
            result["country"] = country
    gender = first_text(tree, [
        "//div[@class='profile']//div[@class='case']"
        "//div[@class='case-right']//span[contains(text(),'Gender')]/strong",
    ])
    if gender:
        result["gender"] = gender
    image = first_attr(tree, [
        "//div[@class='avatar']/img[not(contains(@src,'no-avatar'))]/@src",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="thisvid")
    except WebError:
        return {}
    return parse_scene(markup, target)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    target = _normalise_url(url)
    try:
        markup = get_text(target, site="thisvid")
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
