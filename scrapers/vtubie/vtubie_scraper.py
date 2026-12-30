#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for vTubie performer profiles."""

from __future__ import annotations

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://vtubie.com"
SITE = "vtubie"
SITE_HOSTS = {"vtubie.com", "www.vtubie.com"}
RESERVED_SLUGS = {
    "about", "add-vtuber", "allvtubers", "contact", "discord", "groups",
    "guestedit", "login", "privacy", "search", "spotlight", "spotlighted",
    "terms", "vtubers", "vtubers-live", "vtubers-live-english",
    "vtubers-live-japanese", "wp-admin", "wp-content", "wp-json",
    "wp-login.php",
}
GENDER_MAP = {
    "male": "Male",
    "man": "Male",
    "female": "Female",
    "woman": "Female",
    "non-binary": "Non-Binary",
    "non binary": "Non-Binary",
    "nonbinary": "Non-Binary",
    "enby": "Non-Binary",
    "trans female": "Transgender Female",
    "transgender female": "Transgender Female",
    "trans male": "Transgender Male",
    "transgender male": "Transgender Male",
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
    parts = urllib.parse.urlsplit(_normalise(url))
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) != 1:
        return False
    return segments[0].casefold() not in RESERVED_SLUGS


def _canonical_url(tree: Any, url: str) -> str:
    for node in tree.xpath('//link[@rel="canonical"]/@href') \
            if tree is not None else []:
        candidate = absolute_url(BASE, node)
        if is_performer_url(candidate):
            return candidate
    text = _normalise(url)
    if is_performer_url(text):
        return text.split("#", 1)[0]
    return ""


def _section_content(tree: Any, label: str) -> List[Any]:
    wanted = label.casefold()
    for title in tree.xpath(
            "//div[contains(@class,'ma-section-title')]"):
        raw = title.xpath(
            ".//text()[not(ancestor::span[contains(@class,'ma-edit-section')])]")
        heading = clean_text(" ".join(str(part) for part in raw))
        if heading.casefold() != wanted and \
                not heading.casefold().startswith(wanted + " "):
            continue
        contents = title.xpath(
            "following-sibling::div[contains(@class,'ma-section-content')][1]")
        if contents:
            return contents
    return []


def _section_text(tree: Any, label: str) -> str:
    contents = _section_content(tree, label)
    if not contents:
        return ""
    return clean_text(" ".join(
        clean_text(node.text_content()) for node in contents))


def _section_values(tree: Any, label: str) -> List[str]:
    contents = _section_content(tree, label)
    values: List[str] = []
    for content in contents:
        anchors = content.xpath(".//a")
        if anchors:
            for anchor in anchors:
                text = clean_text(anchor.text_content())
                if text and text.casefold() not in ("+ add", "add"):
                    values.append(text)
            continue
        for item in content.xpath(".//li"):
            text = clean_text(item.text_content())
            if text:
                values.append(text)
        if not content.xpath(".//li"):
            text = clean_text(content.text_content())
            if text:
                values.append(text)
    return values


def _gender(tree: Any) -> str:
    values = _section_values(tree, "Gender")
    if not values:
        return ""
    raw = values[0]
    return GENDER_MAP.get(raw.casefold(), raw)


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        "//h1[contains(@class,'ma-nov-page-title')]",
        "//h1",
        '//meta[@property="og:title"]/@content',
    ])
    if not name:
        title = first_text(tree, ["//title"])
        name = re.sub(r"\s*[–—-]\s*vTubie.*$", "", title).strip()
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = _canonical_url(tree, url)
    if canonical:
        result["urls"] = [canonical]

    aliases: List[str] = []
    for anchor in tree.xpath(
            "//div[contains(@class,'ma-aname-content')]//a | "
            "//a[contains(@href,'/aname/')]"):
        text = clean_text(anchor.text_content())
        if text and not text.startswith("+") and text not in aliases:
            aliases.append(text)
    if aliases:
        result["aliases"] = ", ".join(aliases)

    images: List[str] = []
    for image in (
            first_attr(tree, ['//link[@rel="image_src"]/@href']),
            first_attr(tree, ['//meta[@property="og:image"]/@content']),
            first_attr(tree, ["//div[contains(@class,'ma-n-img')]//img/@src"]),
    ):
        if image:
            absolute = absolute_url(BASE, image)
            if absolute and absolute not in images:
                images.append(absolute)
            break
    if images:
        result["images"] = images

    gender = _gender(tree)
    if gender:
        result["gender"] = gender

    urls = list(result.get("urls") or [])
    for content in _section_content(tree, "Twitter"):
        for href in content.xpath(".//a/@href"):
            value = absolute_url(BASE, href)
            if value and value.startswith("http") and value not in urls:
                urls.append(value)
    if urls:
        result["urls"] = urls

    tag_values: List[str] = []
    for label in ("Type", "Group", "Genre", "Tags"):
        tag_values.extend(_section_values(tree, label))
    if tag_values:
        tags = normalise_tag_list(tag_values)
        if tags:
            result["tags"] = tags

    debut = _section_text(tree, "Debut")
    match = re.search(r"\b(19|20)\d{2}\b", debut)
    if match:
        result["career_start"] = match.group(0)
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site=SITE)
    except WebError:
        return {}
    return parse_performer(markup, url)


def parse_search_nonce(markup: str) -> str:
    tree = parse_html(markup)
    if tree is None:
        return ""
    values = tree.xpath('//input[@name="ma_s_nonce"]/@value')
    if values:
        return str(values[0]).strip()
    match = re.search(r'name=["\']ma_s_nonce["\'][^>]*value=["\']([^"\']+)',
                      markup)
    return match.group(1) if match else ""


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            "//a[contains(@class,'ma-s-ajax-result-item-link')]"):
        href = absolute_url(BASE, anchor.get("href"))
        if not href or not is_site_url(href) or href in seen:
            continue
        title = clean_text(anchor.get("title"))
        if not title:
            title = clean_text(anchor.text_content())
        if not title:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"name": title, "urls": [href]}
        style = first_attr(anchor, [
            ".//div[contains(@class,'ma-s-ajax-result-item-image')]/@style"])
        match = re.search(r"url\(['\"]?([^'\")]+)", style)
        if match:
            image = absolute_url(BASE, match.group(1))
            if image:
                card["images"] = [image]
        results.append(card)
    return results


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    try:
        home = get_text(BASE + "/", site=SITE)
    except WebError:
        return []
    nonce = parse_search_nonce(home)
    params = {"s": text, "action": "ma_s_ajax"}
    if nonce:
        params["ma_s_nonce"] = nonce
    url = BASE + "/wp-admin/admin-ajax.php?" + urllib.parse.urlencode(params)
    headers = {
        "X-Requested-With": "XMLHttpRequest",
        "Referer": BASE + "/",
    }
    try:
        markup = get_text(url, site=SITE, headers=headers)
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
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("query") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         search_actions=("performerByName",),
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
