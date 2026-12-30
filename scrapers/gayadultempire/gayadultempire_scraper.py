#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for GayAdultEmpire (Gay DVD Empire / Gay Empire)."""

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
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    get_text_with_age_confirmation, parse_html,
)

BASE = "https://www.gaydvdempire.com"
SITE_HOSTS = {
    "gaydvdempire.com", "www.gaydvdempire.com",
    "gayempire.com", "www.gayempire.com",
}
CLIP_RE = re.compile(r"^/clip/(?P<id>\d+)/", re.I)
LISTING_PATHS = (
    "/vod/search", "/performer/search", "/clips", "/clips_by_category",
    "/all-clips", "/movies", "/pornstars", "/studios", "/categories",
    "/account",
)
ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")


def _normalise_url(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").lower()
    netloc = parts.netloc
    if host in ("gayempire.com", "www.gayempire.com"):
        netloc = "www.gaydvdempire.com"
    return urllib.parse.urlunsplit((
        parts.scheme or "https", netloc, parts.path, parts.query, ""))


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in SITE_HOSTS


def is_clip_url(url: str) -> bool:
    return bool(
        is_site_url(url) and
        CLIP_RE.match(urllib.parse.urlsplit(_normalise_url(url)).path))


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise_url(url)).path
    if any(path.startswith(prefix) for prefix in LISTING_PATHS):
        return False
    if CLIP_RE.match(path):
        return True
    return (
        path.endswith(".html") and
        ("-porn-videos" in path or re.match(r"^/\d+/", path) is not None)
    )


def is_group_url(url: str) -> bool:
    return is_scene_url(url) and not is_clip_url(url)


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    for fmt in (
            "%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(
                text.replace(",", ""), fmt.replace(",", "")).strftime(
                    "%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _movie_title(tree: Any) -> str:
    nodes = tree.xpath(
        '//h1[contains(@class,"movie-page__heading__title")]')
    if nodes:
        node = nodes[0]
        title = clean_text(node.text_content())
        for sale in node.xpath('.//span[contains(@class,"sale")]'):
            sale_text = clean_text(sale.text_content())
            if sale_text:
                title = clean_text(title.replace(sale_text, ""))
        if title:
            return title
    return first_text(tree, ["//h1", "//h1/text()"])


def _paragraphs(tree: Any, xpaths: List[str]) -> str:
    for xpath in xpaths:
        nodes = tree.xpath(xpath)
        if not nodes:
            continue
        texts = [clean_text(node.text_content()) for node in nodes]
        texts = [text for text in texts if text]
        if texts:
            return "\n\n".join(texts)
    return ""


def _performers(tree: Any, xpaths: List[str], base: str) -> List[Dict[str, Any]]:
    anchors = []
    for xpath in xpaths:
        anchors.extend(tree.xpath(xpath))
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in anchors:
        name = normalise_performer_name(clean_text(anchor.text_content()))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base, href)]
        results.append(performer)
    return results


def _duration_from_text(value: Any) -> int:
    text = clean_text(value)
    match = re.search(
        r"(?:(\d+)\s*hrs?\.?\s*)?(\d+)\s*mins?", text, re.I)
    if not match:
        return 0
    return int(match.group(1) or 0) * 3600 + int(match.group(2)) * 60


def parse_movie_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = _movie_title(tree)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ]) or (_normalise_url(url) if url else "")
    if canonical:
        result["urls"] = [canonical]
    details = _paragraphs(tree, [
        '//div[contains(@class,"synopsis-content")]//p',
        '//div[contains(@class,"synopsis-content")]',
    ])
    details = re.sub(r"(\s*Show (?:Less|More))+$", "", details).strip()
    if details:
        result["details"] = details
    date = _parse_date(first_text(tree, [
        '//small[contains(text(),"Released")]/following-sibling::text()[1]',
    ]))
    if date:
        result["date"] = date
    production = first_text(tree, [
        '//li[small[contains(text(),"Production Year")]]',
    ])
    match = re.search(r"\d{4}", production)
    if match:
        result["production_date"] = match.group(0)
    directors: List[str] = []
    for node in tree.xpath('//a[@label="Director"]'):
        name = clean_text(node.text_content())
        if name and name.casefold() not in {d.casefold() for d in directors}:
            directors.append(name)
    if directors:
        result["director"] = ", ".join(directors)
    image = first_attr(tree, [
        '//a[@id="front-cover"]/@data-href',
        '//a[@id="front-cover"]//img/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio = first_text(tree, [
        '//a[@label="Studio"]',
        '//small[contains(text(),"Studio")]/following-sibling::a[1]',
    ])
    if studio:
        result["studio"] = {"name": studio}
    performers = _performers(
        tree, ['//a[@label="Performer"]'], BASE)
    if performers:
        result["performers"] = performers
    tags = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//div[h2[contains(.,"Categories")]]//a[@label="Category"]')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    group: Dict[str, Any] = {"name": title}
    if result.get("urls"):
        group["urls"] = list(result["urls"])
    result["groups"] = [group]
    return result


def parse_clip(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//h1[contains(@class,"clip-page__detail__title__primary")]',
        '//div[contains(@class,"clip-page__detail__title")]'
        '[not(contains(@class,"secondary"))]//h1',
    ])
    if not title:
        match = re.search(
            r'<h1[^>]*class="[^"]*clip-page__detail__title__primary[^"]*"[^>]*>'
            r'([^<]+)', markup)
        title = clean_text(match.group(1)) if match else ""
    if not title:
        return {}
    studio_name = ""
    group_name = ""
    group_url = ""
    for node in tree.xpath(
            '//div[contains(@class,"clip-page__detail__title__secondary")]'):
        text = clean_text(node.text_content())
        anchors = node.xpath(".//a")
        if text.casefold().startswith("from "):
            group_name = clean_text(
                anchors[0].text_content()) if anchors else text[5:].strip()
            if anchors and anchors[0].get("href"):
                group_url = absolute_url(BASE, anchors[0].get("href"))
        elif text.casefold().startswith("by "):
            studio_name = clean_text(
                anchors[0].text_content()) if anchors else text[3:].strip()
    if re.match(r"^Scene\s+\d+$", title, re.I) and group_name:
        title = f"{title}, {group_name}"
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or (_normalise_url(url) if url else "")
    if canonical:
        result["urls"] = [canonical]
    if studio_name:
        result["studio"] = {"name": studio_name}
    if group_name:
        group: Dict[str, Any] = {"name": group_name}
        if group_url:
            group["urls"] = [group_url]
        result["groups"] = [group]
    date = _parse_date(first_text(tree, [
        '//strong[contains(text(),"Released")]/following-sibling::text()[1]',
    ]))
    if date:
        result["date"] = date
    production = first_text(tree, [
        '//li[strong[contains(text(),"Production Year")]]',
        '//li[strong[contains(.,"Production Year")]]',
    ])
    match = re.search(r"\d{4}", production)
    if match:
        result["production_date"] = match.group(0)
    performers = _performers(tree, [
        '//a[@label="Clip Performer"]',
        '//strong[contains(text(),"Starring")]/following-sibling::a',
    ], BASE)
    if performers:
        result["performers"] = performers
    tags = [
        clean_text(anchor.text_content())
        for anchor in tree.xpath('//a[@label="Clip Attribute"]')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    image = first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//link[@rel="image_src"]/@href',
        '//a[@id="front-cover"]//img/@src',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    length = first_text(tree, [
        '//li[strong[contains(text(),"Length")]]',
        '//strong[contains(text(),"Length")]/following-sibling::text()[1]',
    ])
    duration = _duration_from_text(length)
    if duration:
        result["duration"] = duration
    return result


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    scene = parse_movie_scene(markup, url)
    if not scene:
        return {}
    result: Dict[str, Any] = {"name": scene["title"]}
    if scene.get("urls"):
        result["urls"] = list(scene["urls"])
    for source, target in (
            ("director", "director"), ("date", "date"),
            ("details", "synopsis"), ("tags", "tags"),
            ("studio", "studio")):
        if scene.get(source):
            result[target] = scene[source]
    tree = parse_html(markup)
    if tree is not None:
        length = first_text(tree, [
            '//small[contains(text(),"Length")]/following-sibling::text()[1]',
        ])
        duration = _duration_from_text(length)
        if duration:
            result["duration"] = duration
        front = first_attr(tree, [
            '//a[@id="front-cover"]/@data-href',
            '//a[@id="front-cover"]//img/@src',
        ])
        if front:
            result["front_image"] = absolute_url(BASE, front)
        back = first_attr(tree, ['//a[@id="back-cover"]/@href'])
        if back:
            result["back_image"] = absolute_url(BASE, back)
    return result


def _fetch(url: str) -> str:
    if not is_site_url(url):
        raise WebError("not a GayAdultEmpire URL")
    return get_text_with_age_confirmation(
        _normalise_url(url), site="gayadultempire", timeout=40.0)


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
    if not is_group_url(url):
        return {}
    try:
        markup = _fetch(url)
    except WebError:
        return {}
    return parse_group(markup, url)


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
        images = anchor.xpath(".//img")
        image = ""
        if images:
            img = images[0]
            title = clean_text(
                img.get("title") or img.get("alt") or anchor.get("aria-label")
                or anchor.text_content())
            src = str(img.get("src") or "").strip()
            if src:
                image = absolute_url(BASE, src)
        else:
            title = clean_text(
                anchor.get("title") or anchor.get("aria-label")
                or anchor.text_content())
        if not title:
            continue
        seen.add(href)
        card: Dict[str, Any] = {"title": title, "urls": [href]}
        if image:
            card["image"] = image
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


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name") or "").strip()
    if not query:
        return {}
    results = search_scenes(query)
    if not results:
        return {}
    best = pick_best(results, query, keys=("title",)) or results[0]
    for url in best.get("urls") or []:
        if is_scene_url(url):
            full = fetch_scene(url)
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
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByName": lambda p: search_scenes(
            str(p.get("name") or p.get("title") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "groupByURL": lambda p: fetch_group(str(p.get("url") or "")),
    }
    return run_stash_cli(
        handlers, script_file=__file__,
        search_actions=("sceneByName",),
        normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
