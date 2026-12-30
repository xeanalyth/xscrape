#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for FetishNetwork tour scene pages."""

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
from xscrape_common.index import run_index_cli
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://fetishnetwork.com"
IMAGE_BASE = "https://www.fetishnetwork.com/t2/"
SITE_HOSTS = {"fetishnetwork.com", "www.fetishnetwork.com"}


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
    if not path.startswith("/t2/showgal"):
        return False
    return True


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"(?i)^Added:\s*", "", text).strip()
    text = re.sub(r"(?i)(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    text = text.replace("\ufffd", "").strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%b. %d, %Y",
                "%d %B %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b([A-Za-z]{3,9}\.?\s+\d{1,2},\s+\d{4})\b", text)
    if match:
        candidate = match.group(1).replace(".", "")
        for fmt in ("%B %d, %Y", "%b %d, %Y"):
            try:
                return dt.datetime.strptime(candidate, fmt).strftime(
                    "%Y-%m-%d")
            except ValueError:
                continue
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    return match.group(1) if match else ""


def _clean_studio(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"Scene\s+by\s+(.+)$", text, re.I)
    if match:
        text = match.group(1)
    text = re.sub(r"\s+Videos\b", "", text, flags=re.I)
    text = re.sub(r"\.com\b", "", text, flags=re.I)
    text = text.replace("BDSM", "Bdsm").replace("FemDom", "Femdom")
    return " ".join(text.split()).strip(" -|")


def _studio(tree: Any) -> Dict[str, Any]:
    name = _clean_studio(first_text(tree, [
        "//span[@class='white-text']",
        "//div[@id='header'][1]/h1/a",
        "//span[contains(@class,'vg_attribute-title') and "
        "contains(normalize-space(.),'Site')]/following-sibling::a[1]",
    ]))
    if not name:
        name = _clean_studio(first_text(tree, ["//title"]))
    if not name:
        return {}
    return {"name": name}


def _title(tree: Any) -> str:
    title = first_text(tree, [
        "//div[contains(@class,'video-name-area')]//h3",
        "//h3[contains(@class,'light-grey')]",
        "//h1",
    ])
    if title:
        return title
    raw = first_text(tree, ["//title"])
    if not raw:
        return ""
    return re.sub(r"\s*\|.*$", "", raw).strip()


def _details(tree: Any) -> str:
    text = first_text(tree, [
        "//div[contains(@class,'description-long-text')]",
        "//span[contains(@class,'vg_description-scene')]",
        "//span[contains(@class,'strong') and "
        "contains(normalize-space(.),'Description')]/following-sibling::text()",
        "//div[contains(@class,'description')]"
        "//div[contains(@class,'scene-desc')]",
    ])
    text = text.replace("\ufffd", "")
    text = re.sub(r"^\s*Description:\s*", "", text, flags=re.I)
    text = re.sub(r"\s*Read\s+(?:More|Less)\s*$", "", text, flags=re.I)
    return text.strip()


def _date(tree: Any) -> str:
    text = first_text(tree, [
        "//div[contains(@class,'date-section')]"
        "/h4[contains(@class,'light-grey')]",
        "//span[contains(@class,'vg_dateadded')]",
        "//span[contains(normalize-space(.),'Added')]",
        "//div[contains(@class,'date-views')]/span[1]",
    ])
    return _parse_date(text)


def _image(tree: Any) -> str:
    value = first_attr(tree, [
        "//video/@poster",
        "//div[contains(@class,'banner-img-single')]/img/@src",
        "//div[contains(@class,'banner-img') and "
        "contains(@class,'banner-img-one')]/img/@src",
        "//div[contains(@class,'display-panel')]/img/@src",
        "(//img[contains(@src,'content/flash/')]/@src)[1]",
    ])
    if not value:
        return ""
    return absolute_url(IMAGE_BASE, value)


def _tags(tree: Any) -> List[Dict[str, str]]:
    names: List[str] = []
    for selector in (
        "//span[contains(normalize-space(.),'Genres')]"
        "/following-sibling::span[1]//a",
        "//h3[.//span[contains(normalize-space(.),'Genres')]]//a",
        "//ul[contains(@class,'tags')]//a",
        "//div[contains(@class,'tags')]//a",
    ):
        for anchor in tree.xpath(selector):
            name = clean_text(anchor.text_content())
            if name:
                names.append(name)
    return normalise_tag_list(names)


def _titlecase_name(value: str) -> str:
    name = normalise_performer_name(value)
    words = []
    for word in name.split():
        if word.isupper() and len(word) > 1:
            words.append(word)
        else:
            words.append(word[:1].upper() + word[1:])
    return " ".join(words)


def _performers(tree: Any) -> List[Dict[str, Any]]:
    names: List[str] = []
    for value in tree.xpath(
            "//a[contains(text(),'Lesbian')]/following::h3/text()"
            "[contains(., ', ')]"):
        for part in str(value).split(", "):
            if clean_text(part):
                names.append(clean_text(part))
    poster = first_attr(tree, [
        "//video/@poster",
        "//div[contains(@class,'display-panel')]/img/@src",
    ])
    if poster:
        match = re.match(
            r"^.*\d_(.*?)(?:_\d+)?(?:_video/thumbs|_1//thumbs).+$",
            poster)
        if match:
            raw = match.group(1).replace("_", " ").strip()
            if raw:
                names.append(_titlecase_name(raw))
    performers: List[Dict[str, Any]] = []
    seen = set()
    for name in names:
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performers.append({"name": name})
    return performers


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = _title(tree)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or str(url or "").strip()
    if canonical:
        result["urls"] = [absolute_url(BASE, canonical)]

    details = _details(tree)
    if details:
        result["details"] = details

    date = _date(tree)
    if date:
        result["date"] = date

    image = _image(tree)
    if image:
        result["image"] = image

    studio = _studio(tree)
    if studio:
        result["studio"] = studio

    tags = _tags(tree)
    if tags:
        result["tags"] = tags

    performers = _performers(tree)
    if performers:
        result["performers"] = performers
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="fetishnetwork")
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
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    return {}


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
