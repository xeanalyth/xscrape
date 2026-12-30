#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ModelMayhem performer profiles."""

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
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.modelmayhem.com"
SITE_HOSTS = {"modelmayhem.com", "www.modelmayhem.com"}
PROFILE_RE = re.compile(r"^/(?:profile/)?([A-Za-z0-9_.-]+)/?$")
RESERVED_PATHS = {
    "about", "account", "browse", "casting", "contact", "faq", "help",
    "join", "login", "logout", "models", "notices", "photos", "portfolio",
    "privacy", "register", "search", "settings", "signup", "terms", "upload",
    "videos",
}
GENDER_MAP = {
    "female model": "female",
    "male model": "male",
    "female photographer": "female",
    "male photographer": "male",
    "female makeup artist": "female",
    "male makeup artist": "male",
    "female stylist": "female",
    "male stylist": "male",
    "transgender female": "transgender_female",
    "transgender male": "transgender_male",
    "trans female": "transgender_female",
    "trans male": "transgender_male",
    "non-binary": "non_binary",
    "non binary": "non_binary",
    "intersex": "intersex",
}
ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
MONTH_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}\b")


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
    path = urllib.parse.urlsplit(_normalise(url)).path or "/"
    match = PROFILE_RE.match(path)
    if not match:
        return False
    return match.group(1).casefold() not in RESERVED_PATHS


def _field_nodes(tree: Any, labels: List[str]) -> List[Any]:
    wanted = {label.casefold().rstrip(":") for label in labels}
    nodes: List[Any] = []
    for node in tree.xpath('//div[contains(@class,"field-name")]'):
        label = clean_text(node.text_content()).rstrip(":").strip().casefold()
        if label not in wanted:
            continue
        data_nodes = node.xpath(
            'following-sibling::div[contains(@class,"field-data")][1]')
        if not data_nodes:
            parent = node.getparent()
            if parent is not None:
                data_nodes = parent.xpath(
                    './div[contains(@class,"field-data")]')
        nodes.extend(data_nodes)
    return nodes


def _field_value(tree: Any, labels: List[str],
                 attr: Optional[str] = None) -> str:
    for node in _field_nodes(tree, labels):
        if attr:
            value = str(node.get(attr) or "").strip()
            if value:
                return clean_text(value)
            continue
        value = clean_text(node.text_content())
        if value:
            return value
    return ""


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    match = MONTH_DATE_RE.search(text)
    if match:
        text = match.group(0)
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    for fmt in (
            "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
            "%d %B %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(
                text.replace(",", ""), fmt.replace(",", "")).strftime(
                    "%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _parse_height(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    match = re.search(
        r"(\d+)\s*(?:'|ft|feet)\s*(\d+(?:\.\d+)?)?", text, re.I)
    if match:
        feet = int(match.group(1))
        inches = float(match.group(2) or 0)
        return str(int(round((feet * 12 + inches) * 2.54)))
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if match:
        number = float(match.group(1))
        if number < 100:
            # A bare small number is normally a decimal-inch value.
            return str(int(round(number * 2.54)))
        return str(int(round(number)))
    return ""


def _parse_weight(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lb|lbs|pounds?)\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)) * 0.45359237)))
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if match:
        return str(int(round(float(match.group(1)))))
    return ""


def _measurements(tree: Any) -> str:
    bust = _field_value(tree, ["Bust"], "us") or _field_value(tree, ["Bust"])
    cup = _field_value(tree, ["Cup"])
    waist = _field_value(tree, ["Waist"], "us") or _field_value(
        tree, ["Waist"])
    hips = _field_value(tree, ["Hips"], "us") or _field_value(tree, ["Hips"])
    bust = re.sub(r'["\s]+', "", bust)
    cup = re.sub(r'["\s]+', "", cup)
    waist = re.sub(r'["\s]+', "", waist)
    hips = re.sub(r'["\s]+', "", hips)
    if not any((bust, cup, waist, hips)):
        return _field_value(tree, ["Measurements"])
    parts: List[str] = []
    if bust and cup:
        parts.append(bust + cup)
    elif bust:
        parts.append(bust)
    elif cup:
        parts.append(cup)
    for value in (waist, hips):
        if value:
            parts.append(value)
    combined = "-".join(parts)
    if combined and combined.isdigit():
        return ""
    return combined


def _country(tree: Any) -> str:
    country = _field_value(tree, ["Country"])
    if country:
        return country
    location = _field_value(tree, ["Location", "Based In", "Hometown", "From"])
    if not location:
        return ""
    return location.rsplit(",", 1)[-1].strip()


def _birthdate(tree: Any) -> str:
    for labels in (
            ["Birthdate", "Birthday", "Date of Birth", "DOB", "Born"],
            ["Birth Year"]):
        value = _field_value(tree, labels)
        parsed = _parse_date(value)
        if parsed:
            return parsed
    return ""


def _gender(tree: Any) -> str:
    text = first_text(tree, [
        '//span[@id="user_type"]/a',
        '//span[@id="user_type"]',
    ])
    if not text:
        return ""
    key = text.casefold().strip()
    if key in GENDER_MAP:
        return GENDER_MAP[key]
    if "trans" in key and "female" in key:
        return "transgender_female"
    if "trans" in key and "male" in key:
        return "transgender_male"
    if "non" in key and "binary" in key:
        return "non_binary"
    if "intersex" in key:
        return "intersex"
    if "female" in key:
        return "female"
    if "male" in key:
        return "male"
    return ""


def _image(tree: Any, base: str) -> str:
    image = first_attr(tree, [
        '//div[contains(@class,"avatar-image-container")]//img/@data-src',
        '//div[contains(@class,"avatar-image-container")]//img/@src',
        '//img[contains(@class,"avatar")]/@data-src',
        '//img[contains(@class,"avatar")]/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if not image:
        return ""
    if image.startswith("data:"):
        return ""
    return absolute_url(base, image)


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        '//span[@id="user_name"]',
        '//h1[contains(@class,"user_name")]',
        "//h1",
    ])
    if not name:
        name = clean_text(first_attr(tree, [
            '//meta[@property="og:title"]/@content',
        ])).split(" - ")[0].strip()
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or (_normalise(url) if url else "")
    if canonical:
        result["urls"] = [canonical]
    gender = _gender(tree)
    if gender:
        result["gender"] = gender
    for source, target in (
            (["Ethnicity"], "ethnicity"),
            (["Eye Color", "Eyes"], "eye_color"),
            (["Hair Color", "Hair"], "hair_color"),
            (["Tattoos"], "tattoos"),
            (["Piercings"], "piercings")):
        value = _field_value(tree, source)
        if value:
            result[target] = value
    height = _parse_height(
        _field_value(tree, ["Height"], "metric") or
        _field_value(tree, ["Height"]))
    if height:
        result["height"] = height
    weight = _parse_weight(_field_value(tree, ["Weight"]))
    if weight:
        result["weight"] = weight
    measurements = _measurements(tree)
    if measurements:
        result["measurements"] = measurements
    country = _country(tree)
    if country:
        result["country"] = country
    birthdate = _birthdate(tree)
    if birthdate:
        result["birthdate"] = birthdate
    image = _image(tree, BASE)
    if image:
        result["image"] = image
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="modelmayhem", timeout=40.0)
    except WebError:
        return {}
    return parse_performer(markup, url)


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search?" + urllib.parse.urlencode({"q": text})
    try:
        markup = get_text(url, site="modelmayhem", timeout=40.0)
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath("//a[@href]"):
        target = absolute_url(BASE, anchor.get("href"))
        if not target or target in seen or not is_performer_url(target):
            continue
        images = anchor.xpath(".//img")
        image_url = ""
        name = ""
        if images:
            img = images[0]
            name = clean_text(img.get("alt") or img.get("title") or "")
            image = str(img.get("data-src") or img.get("src") or "").strip()
            if image and not image.startswith("data:"):
                image_url = absolute_url(BASE, image)
        if not name:
            name = clean_text(anchor.get("title") or anchor.text_content())
        name = normalise_performer_name(name)
        if not name:
            continue
        seen.add(target)
        card: Dict[str, Any] = {"name": name, "urls": [target]}
        if image_url:
            card["image"] = image_url
        results.append(card)
        if len(results) >= limit:
            break
    return results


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
    query = str(payload.get("name") or payload.get("title") or "").strip()
    if not query:
        return {}
    results = search_performers(query)
    if not results:
        return {}
    best = pick_best(results, query, keys=("name", "title")) or results[0]
    for url in best.get("urls") or []:
        if is_performer_url(url):
            full = fetch_performer(url)
            if full:
                return full
    return best


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("title") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(
        handlers, script_file=__file__,
        search_actions=("performerByName",),
        normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
