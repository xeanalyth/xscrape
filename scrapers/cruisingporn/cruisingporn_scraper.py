#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for CruisingPorn performer pages."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://cruisingporn.com"
SITE_HOSTS = {"cruisingporn.com", "www.cruisingporn.com"}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def is_performer_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path
    if "/models/" not in path:
        return False
    if re.search(r"/models(?:/[a-z])?/models\.html$", path, re.I):
        return False
    tail = path.split("/models/", 1)[1].strip("/")
    if not tail or tail in {"models.html", "index.html"}:
        return False
    if re.fullmatch(r"[a-z]/models\.html", tail, re.I):
        return False
    return True


def _field_value(tree: Any, label: str) -> str:
    xpath = (
        "//span[span[contains(normalize-space(.), $label)]]"
        "/span[contains(@class,'modelfields_value_new')]"
    )
    try:
        nodes = tree.xpath(xpath, label=label)
    except Exception:
        nodes = []
    for node in nodes:
        value = clean_text(node.text_content())
        if value:
            return value
    # Some profiles put the label and value in sibling spans directly.
    try:
        nodes = tree.xpath(
            "//span[contains(normalize-space(.), $label)]"
            "/following-sibling::span[contains(@class,'modelfields_value_new')][1]",
            label=label,
        )
    except Exception:
        nodes = []
    for node in nodes:
        value = clean_text(node.text_content())
        if value:
            return value
    return ""


def _height_to_cm(value: str) -> str:
    text = clean_text(value).lower().replace("\u2032", "'").replace(
        "\u2033", '"')
    if not text:
        return ""
    cm_match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text)
    if cm_match:
        return str(round(float(cm_match.group(1))))
    feet_inches = re.search(
        r"(\d+)\s*(?:'|ft|feet)?\s*(\d+(?:\.\d+)?)?\s*(?:\"|in|inch)?",
        text)
    if not feet_inches:
        return ""
    feet = int(feet_inches.group(1) or 0)
    inches_text = feet_inches.group(2)
    if inches_text is None and "'" not in text and "ft" not in text \
            and "feet" not in text:
        # A bare number is a decimal-inch measurement.
        try:
            return str(round(float(text) * 2.54))
        except ValueError:
            return ""
    inches = float(inches_text or 0)
    return str(round((feet * 12 + inches) * 2.54))


def _length_to_cm(value: str) -> str:
    text = clean_text(value)
    match = re.search(r"(\d+(?:\.\d+)?)\s*(cm|cm\.|in|\"|'')?", text,
                      re.I)
    if not match:
        return ""
    number = float(match.group(1))
    unit = (match.group(2) or "").casefold()
    if unit.startswith("cm"):
        return str(round(number))
    return str(round(number * 2.54))


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y",
                "%d %B %Y", "%d %b %Y", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    return match.group(0) if match else ""


def _tidy_url(value: str) -> str:
    url = absolute_url(BASE, value)
    return re.sub(r"(?<!:)/{2,}", "/", url) if url else ""


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        "//div[contains(@class,'modelname_new_diane')]",
        "//h1",
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name, "gender": "Male"}

    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or str(url or "").strip()
    if canonical:
        result["urls"] = [_tidy_url(canonical)]

    country = _field_value(tree, "Nationality")
    if country:
        result["country"] = country

    height = _height_to_cm(_field_value(tree, "Height"))
    if height:
        result["height"] = height

    cock_size = _field_value(tree, "Cock Size")
    if cock_size:
        length = _length_to_cm(cock_size)
        if length:
            result["penis_length"] = length
        if re.search(r"\buncut\b", cock_size, re.I):
            result["circumcised"] = "Uncut"
        elif re.search(r"\bcut\b", cock_size, re.I):
            result["circumcised"] = "Cut"

    birth = _field_value(tree, "Birthdate") or _field_value(
        tree, "Date of Birth") or _field_value(tree, "Born")
    birthdate = _parse_date(birth)
    if birthdate:
        result["birthdate"] = birthdate

    roles = []
    for node in tree.xpath(
            "//span[span[contains(normalize-space(.), 'Role')]]"
            "/span[contains(@class,'modelfields_value_new')]"):
        value = clean_text(node.text_content())
        if value:
            roles.append(value)
    if roles:
        result["tags"] = normalise_tag_list(roles)

    details = first_text(tree, [
        "//div[contains(@class,'about_funfacts')]",
    ])
    details = re.sub(r"^\s*About:\s*", "", details).strip()
    if details:
        result["details"] = details

    image = first_attr(tree, [
        "//img[contains(@class,'model_bio_thumb_collage')]/@src0_3x",
        "//img[contains(@class,'model_bio_thumb_collage')]/@src0_2x",
        "//img[contains(@class,'model_bio_thumb_collage')]/@src0_1x",
        "//img[contains(@class,'model_bio_thumb_collage')]/@src",
        "//meta[@property='og:image']/@content",
    ])
    if image:
        result["image"] = _tidy_url(image)
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(url, site="cruisingporn")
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
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
    return values


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    return {}


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
