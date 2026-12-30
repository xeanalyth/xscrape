#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BoyFun and Jawked."""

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

BASE = "https://www.boyfun.com"
SITE_HOSTS = ("boyfun.com", "jawked.com")
PAGE_HEADERS = {"Cookie": "warningHidden=hide"}
SCENE_PATH_RE = re.compile(r"^/video/[^/]+/?$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/models?/[^/]+/?$", re.I)
STUDIO_BY_LABEL = {"boyfun": "BoyFun", "jawked": "Jawked"}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    return (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()


def is_site_url(url: str) -> bool:
    host = _host(url)
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    return bool(SCENE_PATH_RE.match(path))


def is_performer_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"(?i)(?<=\d)(st|nd|rd|th)\b", "", text)
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//span[@class="title"]',
        '//h1[contains(@class,"page-heading")]//span[@class="title"]',
        '//h1[contains(@class,"page-heading")]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    source_url = _normalise(url)
    base = source_url or BASE
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = absolute_url(base, canonical or source_url)
        result["urls"] = [canonical]

    image = first_attr(tree, [
        '//video/@poster',
        '//div[contains(@class,"video-poster")]/img/@src',
        '//img[contains(@class,"poster")]/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(base, image)

    date = _parse_date(first_text(tree, [
        '//span[contains(@class,"date")]/span[@class="content"]',
        '//*[span[@class="heading" and contains(.,"Added")]]'
        '/span[@class="content"]',
    ]))
    if date:
        result["date"] = date

    details = first_text(tree, [
        '//div[contains(@class,"tour-detail-description-body")]',
        '//div[@class="content-information-description"]/p',
        '//div[contains(@class,"content-information-description")]',
    ])
    if details:
        result["details"] = details

    performers: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//*[span[@class="heading" and contains(.,"Starring")]]'
        '/span[@class="content"]/a')
    if not anchors:
        anchors = tree.xpath(
            '//span[contains(@class,"models")]'
            '//span[contains(@class,"content")]//a')
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    logo_href = first_attr(tree, [
        '//div[contains(@class,"logo-holder")]/a/@href',
    ])
    studio_host = _host(logo_href) if logo_href else _host(source_url)
    if not studio_host and logo_href:
        studio_host = logo_href.casefold()
    for label, studio in STUDIO_BY_LABEL.items():
        if label in studio_host:
            result["studio"] = {"name": studio}
            break
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="boyfun", headers=PAGE_HEADERS)
    except WebError:
        return {}
    return parse_scene(markup, url)


def _to_cm(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    cm = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if cm:
        number = float(cm.group(1))
        return str(int(round(number))) if number.is_integer() else str(number)
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return ""
    number = float(match.group(1))
    has_inches = (
        '"' in text or "''" in text
        or re.search(r"\b(?:in|inch|inches)\b", text, re.I)
    )
    # A bare number on these profiles is an inch measurement.
    if has_inches or not re.search(r"[a-z]", text, re.I):
        return str(int(round(number * 2.54)))
    return ""


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_attr(tree, [
        '//section[contains(@class,"model-section")]//img/@alt',
        '//div[contains(@class,"model-thumb")]//img/@alt',
    ])
    if not name:
        name = first_text(tree, [
            '//section[contains(@class,"model-section")]//h1',
        ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}

    source_url = _normalise(url)
    base = source_url or BASE
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = absolute_url(base, canonical or source_url)
        result["urls"] = [canonical]

    image = first_attr(tree, [
        '//section[contains(@class,"model-section")]//img/@src',
        '//div[contains(@class,"model-thumb")]//img/@src',
    ])
    if image:
        result["image"] = absolute_url(base, image)

    labels: Dict[str, str] = {}
    roles: List[str] = []
    for item in tree.xpath(
            '//section[contains(@class,"model-section")]//li[span]'):
        spans = item.xpath('./span')
        if len(spans) < 2:
            continue
        key = clean_text(spans[0].text_content()).rstrip(":").casefold()
        value = clean_text(spans[-1].text_content())
        if not key or not value:
            continue
        labels[key] = value
        if key == "role":
            roles.extend(part.strip() for part in value.split(",")
                         if part.strip())

    country = labels.get("nationality") or labels.get("country")
    if country:
        result["country"] = country
    height = labels.get("height", "")
    match = re.search(r"(\d+)\s*cm\b", height, re.I)
    if match:
        result["height"] = match.group(1)
    weight = labels.get("weight", "")
    match = re.search(r"(\d+)\s*kg\b", weight, re.I)
    if match:
        result["weight"] = match.group(1)
    penis = labels.get("dick size") or labels.get("penis size") or labels.get(
        "cock size")
    if penis:
        converted = _to_cm(penis)
        if converted:
            result["penis_length"] = converted
    circumcised = labels.get("cut/uncut") or labels.get("cut")
    if circumcised:
        lowered = circumcised.casefold()
        if "uncut" in lowered:
            result["circumcised"] = "Uncut"
        elif "cut" in lowered:
            result["circumcised"] = "Cut"
        else:
            result["circumcised"] = circumcised
    if roles:
        result["tags"] = normalise_tag_list(roles)
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="boyfun", headers=PAGE_HEADERS)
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
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
