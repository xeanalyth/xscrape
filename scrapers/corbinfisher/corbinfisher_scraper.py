#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Corbin Fisher public trailer/model pages."""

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

SITE_HOSTS = {"corbinfisher.com", "www.corbinfisher.com",
              "bicollegefucks.com", "www.bicollegefucks.com",
              "hotcollegefucks.com", "www.hotcollegefucks.com"}
STUDIO_RE = re.compile(
    r"^/(?:sfw/|tour/)?(?:trailers|models)/", re.I)


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(url).path
    return "/trailers/" in path.lower() or path.lower().endswith(".html")


def is_performer_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(url).path
    return "/models/" in path.lower()


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, ["//h1/text()"])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    added = first_text(tree, ['//div[@class="added"]'])
    date_match = re.search(r"([A-Z][a-z]+ \d{1,2}, \d{4})", added)
    if date_match:
        try:
            result["date"] = dt.datetime.strptime(
                date_match.group(1), "%B %d, %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
    length = re.search(r"Video Length:\s*(\d{1,2}):(\d{2})", added)
    if length:
        result["duration"] = int(length.group(1)) * 60 + int(length.group(2))
    details = first_attr(tree, [
        '//meta[@property="og:description"]/@content',
        '//meta[@name="description"]/@content',
    ])
    if details:
        result["details"] = clean_text(details)
    performers: List[Dict[str, Any]] = []
    for anchor in tree.xpath('//div[@class="modelFeaturing"]//a'):
        name = clean_text(anchor.text_content())
        if not name:
            continue
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url("https://www.corbinfisher.com/", href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    image = first_attr(tree, [
        '//div[@class="player-thumb"]//img/@src0_1x',
        '//div[@class="player-thumb"]//img/@src',
    ])
    if image:
        result["image"] = absolute_url("https://www.corbinfisher.com/", image)
    studio = first_attr(tree, [
        '//img[contains(@src,"logo")][1]/@alt',
    ]) or "Corbin Fisher"
    result["studio"] = {"name": clean_text(studio)}
    canonical = first_attr(tree, ['//link[@rel="canonical"]/@href'])
    tags = []
    if re.search(r"(?i)-(?:remastered|rm)-?\.html", canonical or url):
        tags = ["Remaster", "Re-Release"]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    return result


def _field(tree: Any, label: str) -> str:
    return first_text(tree, [
        f'//div[contains(@class,"modelBioDetails")]//li[span[contains(text(),"{label}")]]',
    ])


def _field_value(tree: Any, label: str) -> str:
    text = _field(tree, label)
    return text.split(":", 1)[1].strip() if ":" in text else text.strip()


def _feet_to_cm(value: str) -> str:
    match = re.search(r"(\d+)\s*'\s*(\d+)?", value.replace("''", '"'))
    if not match:
        return ""
    feet = int(match.group(1))
    inches = int(match.group(2) or 0)
    return str(int(round((feet * 12 + inches) * 2.54)))


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        '//div[contains(@class,"modelBioDetails")]//h2',
        "//h1/text()",
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    if url:
        result["urls"] = [url]
    labels = {}
    for li in tree.xpath(
            '//div[contains(@class,"modelBioDetails")]//li[span]'):
        span = li.xpath("./span")
        if not span:
            continue
        key = clean_text(span[0].text_content()).rstrip(":").upper()
        value = clean_text(li.text_content())
        if ":" in value:
            value = value.split(":", 1)[1].strip()
        labels[key] = value
    if "BREAST SIZE" in labels:
        result["gender"] = "Female"
    elif "COCK THICKNESS" in labels or "COCK SIZE" in labels or labels:
        result["gender"] = "Male"
    if labels.get("HAIR COLOR"):
        result["hair_color"] = labels["HAIR COLOR"]
    if labels.get("EYES"):
        result["eye_color"] = labels["EYES"]
    if labels.get("WEIGHT"):
        match = re.search(r"(\d+)", labels["WEIGHT"])
        if match:
            result["weight"] = str(int(round(int(match.group(1)) * 0.45359237)))
    if labels.get("HEIGHT"):
        height = _feet_to_cm(labels["HEIGHT"])
        if height:
            result["height"] = height
    if labels.get("COCK SIZE"):
        penis = _feet_to_cm("0'" + labels["COCK SIZE"].lstrip("'\""))
        if penis:
            result["penis_length"] = penis
    measurements = []
    for key in ("COCK THICKNESS", "BREAST SIZE", "HIP SIZE"):
        if labels.get(key):
            measurements.append(labels[key].capitalize())
    if measurements:
        result["measurements"] = "-".join(measurements)
    if labels.get("CUT"):
        result["circumcised"] = "Cut" if "YES" in labels["CUT"].upper() else "Uncut"
    elif "COCK THICKNESS" in labels:
        result["circumcised"] = "Uncut"
    details = first_text(tree, [
        '//div[contains(@class,"modelContent")]//div[contains(@class,"modelContentBlur")]',
    ])
    if details and "Lorem ipsum" not in details:
        result["details"] = details
    image = first_attr(tree, [
        '//div[@class="modelBioPic"]/img/@src0_1x',
        '//div[@class="modelBioPic"]/img/@src',
    ])
    if image:
        result["images"] = [absolute_url("https://www.corbinfisher.com/", image)]
    studio = first_attr(tree, ['//img[contains(@src,"logo")][1]/@alt'])
    if studio:
        result["disambiguation"] = clean_text(studio)
    tags = []
    for key in ("EYES", "HAIR COLOR"):
        if labels.get(key):
            tags.append(labels[key].capitalize() + (" Eyes" if key == "EYES" else " Hair"))
    if "BODY BUILD" in labels:
        tags.append(labels["BODY BUILD"].capitalize())
    if tags:
        result["tags"] = normalise_tag_list(tags)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="corbinfisher")
    except WebError:
        return {}
    return parse_scene(markup, url)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="corbinfisher")
    except WebError:
        return {}
    return parse_performer(markup, url)


def _urls(payload: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
        elif isinstance(value, list):
            out.extend(str(v).strip() for v in value if str(v).strip())
    return out


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    return {}


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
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
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
