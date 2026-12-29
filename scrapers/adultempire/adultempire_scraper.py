#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Adult Empire."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

BASE = "https://www.adultempire.com"
SITE_HOSTS = {"adultempire.com", "www.adultempire.com",
              "adultdvdempire.com", "www.adultdvdempire.com"}
COOKIE_HEADERS = {"Cookie": "ageConfirmed=true"}
CLIP_RE = re.compile(r"^/clip/(?P<id>\d+)/", re.I)
PERFORMER_RE = re.compile(
    r"^/(?:porn-videos/)?\d+/[^/]*-pornstars\.html$|^/(?:pornstar|performer)/",
    re.I)
LISTING_PATHS = ("/vod/search", "/performer/search", "/clips", "/movies",
                 "/pornstars", "/studios", "/categories", "/account")


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(url).path
    if any(path.startswith(prefix) for prefix in LISTING_PATHS):
        return False
    if CLIP_RE.match(path):
        return True
    if PERFORMER_RE.match(path):
        return False
    return path.endswith(".html") and ("-porn-videos" in path or
                                       re.match(r"^/\d+/", path) is not None)


def is_clip_url(url: str) -> bool:
    return bool(is_scene_url(url) and CLIP_RE.match(
        urllib.parse.urlsplit(url).path))


def is_performer_url(url: str) -> bool:
    return bool(is_site_url(url) and PERFORMER_RE.match(
        urllib.parse.urlsplit(url).path))


def _date(value: str) -> str:
    text = " ".join(str(value or "").split())
    for fmt in ("%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _performers(tree: Any, xpath: str) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(xpath):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(BASE, href)]
        results.append(performer)
    return results


def parse_movie_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//div[contains(@class,"title-rating-section")]//h1/text()[normalize-space()]',
        '//div[contains(@class,"title-rating-section")]//h1',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ]) or url
    if canonical:
        result["urls"] = [canonical]
    details = first_text(tree, [
        '//div[contains(@class,"synopsis-content")]',
    ])
    if details:
        details = re.sub(r"\s*Show (?:Less|More)$", "", details).strip()
        if details:
            result["details"] = details
    date = first_text(tree, [
        '//small[contains(text(),"Released")]/following-sibling::text()[1]',
    ])
    if _date(date):
        result["date"] = _date(date)
    prod = first_text(tree, [
        '//li[small[text()="Production Year:"]]',
    ])
    prod_match = re.search(r"(\d{4})", prod)
    if prod_match:
        result["production_date"] = prod_match.group(1)
    director = first_text(tree, ['//a[@label="Director"]/text()'])
    if director:
        result["director"] = director
    image = first_attr(tree, [
        '//a[@id="front-cover"]/@data-href',
        '//a[@id="front-cover"]/img/@src',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio = first_text(tree, [
        '//small[contains(text(),"Studio")]/following-sibling::a/text()[1]',
    ])
    if studio:
        result["studio"] = {"name": studio}
    performers = _performers(tree, '//a[@label="Performer"]')
    if performers:
        result["performers"] = performers
    tags = all_texts(tree, [
        '//div[h2[contains(.,"Categories")]]//a[@label="Category"]/text()',
    ])
    if tags:
        result["tags"] = normalise_tag_list(tags)
    if title:
        result["groups"] = [{"name": title, "urls": result.get("urls", [])}]
    return result


def parse_clip(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//h1[contains(@class,"clip-page__detail__title__primary")]',
        '//div[contains(@class,"clip-page__detail__title")][not(contains(@class,"secondary"))]/h1',
    ])
    if not title:
        match = re.search(
            r'<h1 class="clip-page__detail__title__primary">([^<]+)', markup)
        title = clean_text(match.group(1)) if match else ""
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or url
    if canonical:
        result["urls"] = [canonical]
    title_div = tree.xpath(
        '//div[contains(@class,"clip-page__detail__title__secondary")]')
    studio_name = ""
    group_name = ""
    for node in title_div:
        text = clean_text(node.text_content())
        if text.casefold().startswith("by "):
            studio_name = text[3:].strip()
        elif text.casefold().startswith("from "):
            group_name = text[5:].strip()
    if studio_name:
        result["studio"] = {"name": studio_name}
    if group_name:
        result["groups"] = [{"name": group_name}]
    date = first_text(tree, [
        '//strong[contains(text(),"Released")]/following-sibling::text()[1]',
    ])
    if _date(date):
        result["date"] = _date(date)
    prod = first_text(tree, [
        '//li[strong[contains(text(),"Production Year")]]',
    ])
    match = re.search(r"(\d{4})", prod)
    if match:
        result["production_date"] = match.group(1)
    performers = _performers(
        tree, '//strong[contains(text(),"Starring")]/following-sibling::a')
    if performers:
        result["performers"] = performers
    tags = all_texts(tree, ['//a[@label="Clip Attribute"]/text()'])
    if tags:
        result["tags"] = normalise_tag_list(tags)
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//link[@rel="image_src"]/@href',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    clip = CLIP_RE.match(urllib.parse.urlsplit(url or "").path)
    if clip:
        result["code"] = clip.group("id")
    return result


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    scene = parse_movie_scene(markup, url)
    if not scene:
        return {}
    result: Dict[str, Any] = {"name": scene["title"]}
    if scene.get("urls"):
        result["urls"] = scene["urls"]
    for source, target in (("director", "director"), ("date", "date"),
                           ("details", "synopsis"), ("tags", "tags")):
        if scene.get(source):
            result[target] = scene[source]
    if scene.get("studio"):
        result["studio"] = scene["studio"]
    tree = parse_html(markup)
    if tree is not None:
        duration = first_text(tree, [
            '//small[contains(text(), "Length")]/following-sibling::text()[1]',
        ])
        match = re.search(r"(?:(\d+)\s*hrs?\.?\s*)?(\d+)\s*mins?", duration)
        if match:
            result["duration"] = int(match.group(1) or 0) * 3600 + int(match.group(2)) * 60
        front = first_attr(tree, ['//a[@id="front-cover"]/@data-href'])
        back = first_attr(tree, ['//a[@id="back-cover"]/@href'])
        if front:
            result["front_image"] = absolute_url(BASE, front)
        if back:
            result["back_image"] = absolute_url(BASE, back)
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, ["//main//h1", "//h1"])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or url
    if canonical:
        result["urls"] = [canonical]
    for li in tree.xpath('//div[@id="profileModal"]//li'):
        text = clean_text(li.text_content())
        if text.startswith("Height:"):
            match = re.search(r"(\d+)\s*ft\.?\s*(\d+)?", text)
            if match:
                result["height"] = str(int(round(
                    (int(match.group(1)) * 12 + int(match.group(2) or 0)) * 2.54)))
        elif text.startswith("Weight:"):
            match = re.search(r"(\d+)", text)
            if match:
                result["weight"] = str(int(round(int(match.group(1)) * 0.45359237)))
        elif text.startswith("Eyes:"):
            result["eye_color"] = re.sub(r"^Eyes:\s*|\s+Eyes$", "", text).strip()
        elif text.startswith("From:"):
            country = text.split(":", 1)[1].strip()
            result["country"] = country.rsplit(",", 1)[-1].strip()
        elif text.startswith("Measurements:"):
            match = re.search(r"(\d\w*)\D+(\d+)\D+(\d+)", text)
            if match:
                result["measurements"] = "-".join(match.groups())
    alias = first_text(tree, [
        '//h1/following-sibling::div[contains(text(), "Alias:")]',
    ])
    if alias:
        result["aliases"] = re.sub(r"^Alias:\s*", "", alias).strip()
    details = first_text(tree, [
        '//div[@id="profileModal"]//div[contains(@class,"modal-body")]/node()[self::text() or self::i]',
        '//div[@id="profileModal"]//div[contains(@class,"modal-body")]',
    ])
    if details:
        details = re.sub(r"\s*Biography Text ©.*$", "", details).strip()
        details = re.sub(r"\s+([,.])", r"\1", details)
        if details:
            result["details"] = details
    image = first_attr(tree, [
        '//main//a[@label="Headshot"]/@href',
        '//a[@label="Headshot"]/@href',
    ])
    if image:
        result["images"] = [absolute_url(BASE, image)]
    return result


def _fetch(url: str) -> str:
    if not is_site_url(url):
        raise WebError("not an Adult Empire URL")
    return get_text(url, site="adultempire", headers=COOKIE_HEADERS)


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    if is_clip_url(url):
        return parse_clip(markup, url)
    return parse_movie_scene(markup, url)


def fetch_group(url: str) -> Dict[str, Any]:
    if not is_scene_url(url) or is_clip_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    return parse_group(markup, url)


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    return parse_performer(markup, url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/vod/search?" + urllib.parse.urlencode({"q": text})
    try:
        markup = _fetch(url)
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//a[contains(@class,"boxcover")]'):
        href = absolute_url(BASE, anchor.get("href"))
        if not href or href in seen:
            continue
        img = anchor.xpath(".//img")
        if not img:
            continue
        title = clean_text(img[0].get("title") or img[0].get("alt") or
                           anchor.text_content())
        if not title:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"title": title, "urls": [href]}
        src = str(img[0].get("src") or "").strip()
        if src:
            card["image"] = absolute_url(BASE, src)
        results.append(card)
        if len(results) >= limit:
            break
    return results


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/performer/search?" + urllib.parse.urlencode({"q": text})
    try:
        markup = _fetch(url)
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//a[@href]'):
        href = absolute_url(BASE, anchor.get("href"))
        if not is_performer_url(href) or href in seen:
            continue
        name = clean_text(anchor.text_content())
        if not name:
            img = anchor.xpath(".//img")
            name = clean_text(img[0].get("alt") if img else "")
        if not name:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"name": name, "urls": [href]}
        img = anchor.xpath(".//img/@src")
        if img:
            card["images"] = [absolute_url(BASE, img[0])]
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
            values.extend(str(v).strip() for v in value if str(v).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name") or "").strip()
    results = search_scenes(query)
    return pick_best(results, query) or (results[0] if results else {})


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    query = str(payload.get("name") or payload.get("title") or "").strip()
    results = search_performers(query)
    return pick_best(results, query, keys=("name", "title")) or (
        results[0] if results else {})


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "groupByURL": lambda p: fetch_group(str(p.get("url") or "")),
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("title") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName", "performerByName"),
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
