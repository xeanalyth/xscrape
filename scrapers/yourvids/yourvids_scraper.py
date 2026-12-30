#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for YourVids scenes and creators."""

from __future__ import annotations

import datetime as dt
import json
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
    WebError, absolute_url, clean_text, first_attr, first_text, get_json,
    get_text, parse_html,
)

BASE = "https://yourvids.com"
SITE = "yourvids"
SITE_HOSTS = {"yourvids.com", "www.yourvids.com"}
HEADERS = {"User-Agent": "stash-scraper/1.0"}
COOKIES = {"ageVerified": "true"}
API_SEARCH_URL = BASE + "/api/search/results"
RESERVED_SLUGS = {"categories", "category", "search", "tag", "tags"}
GENDER_MAP = {
    "she/her": "Female",
    "she / her": "Female",
    "he/him": "Male",
    "he / him": "Male",
    "they/them": "Non-Binary",
    "they / them": "Non-Binary",
    "female": "Female",
    "woman": "Female",
    "male": "Male",
    "man": "Male",
    "non-binary": "Non-Binary",
    "non binary": "Non-Binary",
    "nonbinary": "Non-Binary",
}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def _content_slug(url: str, prefix: str) -> str:
    if not is_site_url(url):
        return ""
    path = (urllib.parse.urlsplit(_normalise(url)).path or "").rstrip("/")
    match = re.fullmatch(r"/{}/{}".format(
        prefix, r"([^/]+)"), path)
    if not match:
        return ""
    slug = match.group(1).casefold()
    return "" if slug in RESERVED_SLUGS else slug


def is_scene_url(url: str) -> bool:
    return bool(_content_slug(url, "vids"))


def is_performer_url(url: str) -> bool:
    return bool(_content_slug(url, "creators"))


def _canonical(tree: Any, fallback: str, predicate) -> str:
    for value in (first_attr(tree, [
            '//link[@rel="canonical"]/@href']),
        first_attr(tree, ['//meta[@property="og:url"]/@content']),
        fallback):
        candidate = absolute_url(BASE, value) if value else ""
        if candidate and predicate(candidate):
            return urllib.parse.urlsplit(candidate)._replace(
                query="", fragment="").geturl()
    return ""


def _json_ld_data(tree: Any) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    if tree is None:
        return found
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        queue = data if isinstance(data, list) else [data]
        while queue:
            item = queue.pop(0)
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("@graph"), list):
                queue.extend(item["@graph"])
            found.append(item)
    return found


def _ld_object(tree: Any, kind: str) -> Dict[str, Any]:
    for item in _json_ld_data(tree):
        item_type = item.get("@type")
        if item_type == kind:
            return item
    return {}


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//div[contains(@class,'video-details')]//h1",
        "//h1",
    ]) or first_attr(tree, ['//meta[@property="og:title"]/@content'])
    title = re.sub(r"\s*[|—-]\s*YourVids\s*$", "", clean_text(title),
                   flags=re.I).strip()
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    date_text = first_attr(tree, [
        '//meta[@property="video:release_date"]/@content',
    ]) or clean_text(_ld_object(tree, "VideoObject").get("uploadDate"))
    match = re.search(r"(\d{4}-\d{2}-\d{2})", date_text)
    if match:
        result["date"] = match.group(1)

    details = first_text(tree, [
        "//div[@id='videoDescription']"
        "//div[contains(@class,'rich-text-content')]",
        "//div[@id='videoDescription']",
    ])
    if details:
        result["details"] = details

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            "//div[contains(@class,'video-creator-group')]"
            "//a[contains(@class,'video-creator-identity')]"):
        href = absolute_url(BASE, anchor.get("href"))
        name = clean_text(anchor.get("title"))
        if not name:
            name = clean_text((anchor.xpath(".//p") or [anchor])[0]
                              .text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        if is_performer_url(href):
            performer["urls"] = [href]
        performers.append(performer)
    if performers:
        result["performers"] = performers
        result["studio"] = {"name": performers[0]["name"]}

    tags: List[str] = []
    for anchor in tree.xpath("//a[contains(@href,'/vids/tag/')]"):
        tag = clean_text(anchor.text_content())
        tag = re.sub(r"^[#\s]+", "", tag)
        if tag:
            tags.append(tag)
    if tags:
        normalised_tags = normalise_tag_list(tags)
        if normalised_tags:
            result["tags"] = normalised_tags

    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
    ]) or clean_text(_ld_object(tree, "VideoObject").get("thumbnailUrl"))
    if image:
        result["image"] = absolute_url(BASE, image)

    canonical = _canonical(tree, url, is_scene_url)
    if canonical:
        result["urls"] = [canonical]
    return result


def _labelled_value(scope: Any, labels: List[str]) -> str:
    if scope is None:
        return ""
    wanted = {clean_text(label).casefold() for label in labels}
    for node in scope.xpath(".//p | .//span | .//dt | .//h3 | .//h4"):
        text = clean_text(node.text_content())
        if not text or text.casefold() not in wanted:
            continue
        siblings = node.xpath("following-sibling::*[1]")
        for sibling in siblings:
            value = clean_text(sibling.text_content())
            if value and value.casefold() not in wanted:
                return value
        parent = node.getparent()
        if parent is None:
            continue
        for sibling in parent.xpath(".//p | .//span"):
            if sibling is node:
                continue
            also_parent = False
            for ancestor in sibling.iterancestors():
                if ancestor is node:
                    also_parent = True
                    break
            if also_parent:
                continue
            value = clean_text(sibling.text_content())
            if value and value.casefold() not in wanted and value != text:
                return value
    return ""


def _parse_birthdate(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%d %B %Y",
                "%B %d %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _gender(scope: Any) -> str:
    raw = _labelled_value(scope, ["Pronouns", "Gender"])
    if not raw:
        return ""
    return GENDER_MAP.get(raw.casefold(), raw)


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    person = _ld_object(tree, "Person")
    name = first_text(tree, [
        "//h1[@id='creatorName']",
        "//h1",
    ]) or clean_text(person.get("name"))
    if not name:
        name = re.sub(
            r"\s*[|—-]\s*YourVids\s*$",
            "", first_attr(tree, ['//meta[@property="og:title"]/@content']),
            flags=re.I).strip()
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}

    subtitle = first_text(tree, ["//p[@id='creatorSubtitle']"])
    if subtitle:
        result["disambiguation"] = subtitle

    bio_scope = tree.xpath("//div[@id='content-bio']")
    scope = bio_scope[0] if bio_scope else tree
    paragraphs = []
    for node in scope.xpath(
            ".//div[contains(@class,'rich-text-content')]//p"):
        text = clean_text(node.text_content())
        if text:
            paragraphs.append(text)
    if not paragraphs:
        text = first_text(scope, [
            ".//div[contains(@class,'rich-text-content')]",
        ])
        if text:
            paragraphs.append(text)
    if paragraphs:
        result["details"] = "\n\n".join(paragraphs)

    country = _labelled_value(scope, ["Location", "Country"])
    if country:
        result["country"] = country
    ethnicity = _labelled_value(scope, ["Ethnicity"])
    if ethnicity:
        result["ethnicity"] = ethnicity
    birthdate = _parse_birthdate(_labelled_value(scope, [
        "Date of Birth", "Birthdate", "Birthday", "Born",
    ]))
    if birthdate:
        result["birthdate"] = birthdate
    gender = _gender(scope)
    if gender:
        result["gender"] = gender

    canonical = _canonical(tree, url, is_performer_url)
    urls: List[str] = []
    if canonical:
        urls.append(canonical)
    for href in scope.xpath(
            ".//a[starts-with(@href,'http') and "
            "not(contains(@href,'yourvids.com'))]/@href"):
        value = absolute_url(BASE, href)
        if value and value not in urls:
            urls.append(value)
    if urls:
        result["urls"] = urls

    image = first_attr(tree, [
        "(//div[contains(@class,'skeleton-avatar')]//img/@src)[1]",
        '//meta[@property="og:image"]/@content',
    ]) or clean_text(person.get("image"))
    if image:
        result["images"] = [absolute_url(BASE, image)]

    tags: List[str] = []
    for anchor in scope.xpath(
            ".//a[contains(@href,'/creators/tag/')]"):
        tag = clean_text(anchor.text_content())
        tag = re.sub(r"^[#\s]+", "", tag)
        if tag:
            tags.append(tag)
    if tags:
        normalised_tags = normalise_tag_list(tags)
        if normalised_tags:
            result["tags"] = normalised_tags
    return result


def _fetch_text(url: str) -> str:
    return get_text(url, site=SITE, headers=HEADERS, cookies=COOKIES)


def _fetch_json(url: str) -> Any:
    headers = dict(HEADERS)
    headers["Accept"] = "application/json"
    return get_json(url, site=SITE, headers=headers, cookies=COOKIES)


def fetch_scene(url: str) -> Dict[str, Any]:
    target = _normalise(url)
    if not is_scene_url(target):
        return {}
    try:
        markup = _fetch_text(target)
    except WebError:
        return {}
    return parse_scene(markup, target)


def fetch_performer(url: str) -> Dict[str, Any]:
    target = _normalise(url)
    if not is_performer_url(target):
        return {}
    try:
        markup = _fetch_text(target)
    except WebError:
        return {}
    return parse_performer(markup, target)


def parse_search_results(data: Any, kind: str = "videos") -> List[Dict[str, Any]]:
    items = (data or {}).get("items") if isinstance(data, dict) else []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        if kind == "creators":
            name = clean_text(item.get("name"))
            url = absolute_url(BASE, item.get("creatorUrl"))
            if not name or not is_performer_url(url):
                continue
            card: Dict[str, Any] = {"name": name, "urls": [url]}
            image = item.get("profileAvatar") or item.get("profileImage")
            if image:
                card["images"] = [absolute_url(BASE, image)]
        else:
            name = clean_text(item.get("title"))
            url = absolute_url(BASE, item.get("videoUrl")
                               or item.get("url"))
            if not name or not is_scene_url(url):
                continue
            card = {"title": name, "urls": [url]}
            image = item.get("thumbnail")
            if image:
                card["image"] = absolute_url(BASE, image)
        if url in seen:
            continue
        seen.add(url)
        results.append(card)
    return results


def _search(query: str, kind: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    params = {
        "q": text,
        "type": kind,
        "per_page": str(max(1, limit)),
        "sort": "relevancy",
    }
    url = API_SEARCH_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = _fetch_json(url)
    except WebError:
        return []
    return parse_search_results(data, kind=kind)[:max(1, limit)]


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    return _search(query, "videos", limit)


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    return _search(query, "creators", limit)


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


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    best = pick_best(search_scenes(query), query)
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best if best.get("title") else {}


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
    best = pick_best(search_performers(query), query,
                     keys=("name", "title"))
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
