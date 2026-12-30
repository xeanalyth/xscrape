#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for XXXBios performer biographies."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://xxxbios.com"
SITE = "xxxbios"
SITE_HOSTS = {"xxxbios.com", "www.xxxbios.com"}
RESERVED_PREFIXES = (
    "/about", "/author/", "/category/", "/contact", "/feed", "/newsletter",
    "/page/", "/privacy", "/tag/", "/wp-", "/xmlrpc",
)
SOCIAL_HOSTS = (
    "twitter.com", "x.com", "instagram.com", "onlyfans.com", "tiktok.com",
    "reddit.com", "youtube.com", "facebook.com", "threads.net",
    "linktr.ee", "twitch.tv", "snapchat.com",
)
SOCIAL_LABELS = {
    "female-pornstar": "Female",
    "ts-pornstar": "Transgender Female",
    "trans-pornstar": "Transgender Female",
    "male-pornstar": "Male",
    "male": "Male",
    "female": "Female",
    "transgender female": "Transgender Female",
    "transgender male": "Transgender Male",
    "non-binary": "Non-Binary",
    "nonbinary": "Non-Binary",
}
COUNTRY_MAP = {
    "us": "United States",
    "usa": "United States",
    "united states": "United States",
    "uk": "United Kingdom",
    "gb": "United Kingdom",
    "united kingdom": "United Kingdom",
    "ca": "Canada",
    "canada": "Canada",
    "au": "Australia",
    "australia": "Australia",
    "nz": "New Zealand",
}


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
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    if not path.strip("/"):
        return False
    lowered = path.lower()
    if any(lowered.startswith(prefix) for prefix in RESERVED_PREFIXES):
        return False
    return True


def _normalise_label(value: str) -> str:
    text = clean_text(value).casefold()
    text = re.sub(r"[\s:：]+", "", text)
    return text


def _entry_fields(tree: Any) -> Dict[str, str]:
    entry = tree.xpath("//div[contains(@class,'entry-content')]")
    scope = entry[0] if entry else tree
    fields: Dict[str, str] = {}
    for strong in scope.xpath(".//strong"):
        label_raw = clean_text(strong.text_content())
        if not label_raw:
            continue
        parent = strong.getparent()
        if parent is None:
            continue
        parent_text = clean_text(parent.text_content())
        value = parent_text
        if value.casefold().startswith(label_raw.casefold()):
            value = value[len(label_raw):]
        value = value.lstrip(" :：-–—").strip()
        key = _normalise_label(label_raw)
        if key and key not in fields and value:
            fields[key] = value
    return fields


def _field(fields: Dict[str, str], *names: str) -> str:
    for name in names:
        value = fields.get(_normalise_label(name))
        if value:
            return value
    return ""


def _parse_birthdate(value: str) -> str:
    text = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", value, flags=re.I)
    text = clean_text(text).replace(" ,", ",")
    for fmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y",
                "%Y-%m-%d", "%d %B %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _parse_height(value: str) -> str:
    match = re.search(r"(\d+(?:\.\d+)?)\s*m\b", value, re.I)
    if match:
        return str(int(round(float(match.group(1)) * 100)))
    match = re.search(r"(\d+)\s*['’]\s*(\d+)", value)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        return str(int(round((feet * 12 + inches) * 2.54)))
    return ""


def _parse_career(value: str) -> Dict[str, str]:
    matches = re.findall(r"\b(?:19|20)\d{2}\b", value)
    result: Dict[str, str] = {}
    if matches:
        result["career_start"] = matches[0]
        if len(matches) > 1:
            result["career_end"] = matches[-1]
    return result


def _parse_country(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"\(([^()]+)\)\s*$", text)
    if match:
        text = clean_text(match.group(1))
    elif "," in text:
        text = clean_text(text.rsplit(",", 1)[-1])
    return COUNTRY_MAP.get(text.casefold(), text)


def _parse_gender(tree: Any, fields: Dict[str, str]) -> str:
    raw = _field(fields, "Gender", "Sex")
    if raw:
        mapped = SOCIAL_LABELS.get(raw.casefold())
        if mapped:
            return mapped
        return raw
    categories: List[str] = []
    for article in tree.xpath("//article"):
        for token in str(article.get("class") or "").split():
            if token.startswith("category-"):
                categories.append(token[len("category-"):].casefold())
    for anchor in tree.xpath(
            "//a[@rel='category tag']"):
        href = str(anchor.get("href") or "")
        match = re.search(r"/category/([^/]+)/?", href)
        if match:
            categories.append(match.group(1).casefold())
    for category in categories:
        if "ts-" in category or "trans" in category:
            return "Transgender Female"
        if "female" in category:
            return "Female"
        if "male" in category:
            return "Male"
    for heading in tree.xpath("//article//h1"):
        text = clean_text(heading.text_content())
        if re.match(r"^TS\s+", text, re.I):
            return "Transgender Female"
    return ""


def _canonical_url(tree: Any, url: str) -> str:
    for value in tree.xpath('//link[@rel="canonical"]/@href') \
            if tree is not None else []:
        candidate = absolute_url(BASE, value)
        if is_performer_url(candidate):
            return candidate
    text = _normalise(url)
    return text.split("#", 1)[0] if is_performer_url(text) else ""


def _social_urls(tree: Any, canonical: str) -> List[str]:
    urls: List[str] = []
    if canonical:
        urls.append(canonical)
    scope = tree.xpath("//div[contains(@class,'entry-content')]")
    nodes = scope[0] if scope else tree
    for href in nodes.xpath(".//a/@href") if nodes is not None else []:
        url = absolute_url(BASE, href)
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        host = re.sub(r"^www\.", "", host)
        if not any(host == allowed or host.endswith("." + allowed)
                   for allowed in SOCIAL_HOSTS):
            continue
        if url not in urls:
            urls.append(url)
    return urls


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    fields = _entry_fields(tree)
    name = _field(fields, "Name")
    if not name:
        heading = first_text(tree, ["//article//h1", "//h1"])
        name = re.sub(r"\s+Biography$", "", heading, flags=re.I)
        name = re.sub(r"^TS\s+", "", name, flags=re.I).strip()
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}

    canonical = _canonical_url(tree, url)
    urls = _social_urls(tree, canonical)
    if urls:
        result["urls"] = urls

    birthdate = _parse_birthdate(_field(
        fields, "Date of Birth", "Birthdate", "Birth Date", "Born"))
    if birthdate:
        result["birthdate"] = birthdate
    death_date = _parse_birthdate(_field(
        fields, "Date of Death", "Death Date", "Died"))
    if death_date:
        result["death_date"] = death_date

    country = _parse_country(_field(
        fields, "Hometown", "Home Town", "Country", "Nationality",
        "Birth Place", "Birthplace"))
    if country:
        result["country"] = country

    gender = _parse_gender(tree, fields)
    if gender:
        result["gender"] = gender

    measurements = _field(fields, "Measurements")
    if measurements:
        result["measurements"] = re.sub(r"\s+", "", measurements)

    height = _parse_height(_field(fields, "Height"))
    if height:
        result["height"] = height

    hair = _field(fields, "Hair Colour", "Hair Color")
    if hair:
        result["hair_color"] = hair
    eyes = _field(fields, "Eye Colour", "Eye Color")
    if eyes:
        result["eye_color"] = eyes
    tattoos = _field(fields, "Tattoos", "Tattoo")
    if tattoos:
        result["tattoos"] = tattoos
    piercings = _field(fields, "Piercings", "Piercing")
    if piercings:
        result["piercings"] = piercings

    result.update(_parse_career(_field(
        fields, "Years Active", "Career Length", "Years Active In Porn")))

    aliases = _field(fields, "Aliases", "Also Known As", "AKA")
    if aliases:
        result["aliases"] = aliases

    image = first_attr(tree, ['//meta[@property="og:image"]/@content']) \
        or first_attr(tree, [
            "//div[contains(@class,'entry-content')]//img/@src",
            "//article//img/@src",
        ])
    if image:
        result["images"] = [absolute_url(BASE, image)]
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    target = _normalise(url)
    if not is_performer_url(target):
        return {}
    try:
        markup = get_text(target, site=SITE)
    except WebError:
        return {}
    return parse_performer(markup, target)


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath("//a[@href]"):
        href = absolute_url(BASE, anchor.get("href"))
        if not is_performer_url(href):
            continue
        path = urllib.parse.urlsplit(href).path.rstrip("/")
        if not re.search(r"-biography$", path, re.I):
            continue
        if href in seen:
            continue
        title = clean_text(anchor.text_content())
        title = re.sub(r"\s+Biography$", "", title, flags=re.I).strip()
        if not title:
            slug = path.rsplit("/", 1)[-1]
            slug = re.sub(r"-biography$", "", slug, flags=re.I)
            title = " ".join(part.capitalize()
                             for part in slug.split("-") if part)
        if not title:
            continue
        seen.add(href)
        results.append({"name": title, "urls": [href]})
    return results


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/?" + urllib.parse.urlencode({"s": text})
    try:
        markup = get_text(url, site=SITE)
    except WebError:
        return []
    return parse_search_results(markup)[:max(1, limit)]


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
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
    for url in _payload_urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    query = str(payload.get("name") or payload.get("title")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    results = search_performers(query)
    best = pick_best(results, query, keys=("name", "title"))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        performer = fetch_performer(url)
        if performer:
            return performer
    return best if best.get("name") else {}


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
