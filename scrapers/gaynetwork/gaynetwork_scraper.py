#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for GayNetwork partner sites."""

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
from xscrape_common.names import normalise_performer_name
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.alphamales.com"
SITE_DOMAINS = {
    "alphamales.com", "andolinixxl.com", "attackboys.com", "berryboys.fr",
    "bolatino.com", "bravofucker.com", "brett-tyler.com", "bulldogxxx.com",
    "cadinot.fr", "cazzofilm.com", "citebeur.com", "clairprod.com",
    "cocksuckerprod.com", "crunchboy.com", "darkcruising.com",
    "enzorimenez.com", "eurocreme.com", "frenchporn.fr", "gayarabclub.com",
    "gayfrenchkiss.fr", "gaynetwork.com", "hardkinks.com", "harlemsex.com",
    "hotcast.fr", "jessroyan.com", "jnrc.fr", "kinkytwink.com",
    "mackstudio.com", "maxence-angel.com", "menoboy.com", "mika-ayden.com",
    "militarygayxxx.com", "mistermale.com", "philippwants.com",
    "rawfuck.com", "sketboy.com", "universblack.com", "viktor-rom.com",
    "vintagegaymovies.com", "wantonboy.com", "wurstfilm.com",
}
ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_DOMAINS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path.lower()
    return "/videos/detail/" in path


def is_group_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path.lower()
    return "/dvd/detail/" in path or "/dvds/detail/" in path


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = ISO_DATE_RE.search(text)
    if match:
        return match.group(1)
    for fmt in (
            "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(
                text.replace(",", ""), fmt.replace(",", "")).strftime(
                    "%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _iso_duration(value: Any) -> int:
    match = ISO_DURATION_RE.match(str(value or "").strip())
    if not match:
        return 0
    days, hours, minutes, seconds = match.groups()
    total = (int(days or 0) * 86400 + int(hours or 0) * 3600 +
             int(minutes or 0) * 60 + float(seconds or 0))
    return int(round(total))


def _ld_objects(tree: Any) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for text in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            continue
        stack: List[Any] = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                objects.append(item)
                for value in item.values():
                    if isinstance(value, (dict, list)):
                        stack.append(value)
    return objects


def _ld_matching(objects: List[Dict[str, Any]],
                 types: set) -> Dict[str, Any]:
    for obj in objects:
        kind = obj.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if any(str(value or "").casefold() in types for value in kinds):
            return obj
    return {}


def _ld_image(obj: Dict[str, Any]) -> str:
    for key in ("thumbnailUrl", "image"):
        value = obj.get(key)
        if isinstance(value, dict):
            value = value.get("url") or value.get("@id")
        if isinstance(value, list):
            value = value[0] if value else ""
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _ld_date(objects: List[Dict[str, Any]]) -> str:
    for obj in objects:
        for key in ("uploadDate", "datePublished", "dateCreated"):
            parsed = _parse_date(obj.get(key))
            if parsed:
                return parsed
    return ""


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


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    objects = _ld_objects(tree)
    video = _ld_matching(objects, {"videoobject"})
    title = first_text(tree, ["//h1"])
    if not title and isinstance(video.get("name"), str):
        title = clean_text(video.get("name"))
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="alternate" and @hreflang="en"]/@href',
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or (_normalise(url) if url else "")
    if canonical:
        result["urls"] = [canonical]
    details = first_text(tree, [
        '//p[contains(@class,"my-text")]',
        '//div[contains(@class,"my-text")]',
    ])
    if not details and isinstance(video.get("description"), str):
        details = clean_text(video.get("description"))
    if details:
        result["details"] = details
    date = _ld_date(objects) or _parse_date(first_attr(tree, [
        '//meta[@property="video:release_date"]/@content',
        '//time/@datetime',
    ]))
    if date:
        result["date"] = date
    image = _ld_image(video) or first_attr(tree, [
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    studio_name = first_text(tree, [
        '//*[i[contains(@class,"fa-video")]]/span',
    ])
    if not studio_name:
        publisher = video.get("publisher")
        if isinstance(publisher, dict):
            studio_name = clean_text(publisher.get("name"))
    if studio_name:
        result["studio"] = {"name": studio_name}
    groups: List[Dict[str, Any]] = []
    seen_groups = set()
    headings = tree.xpath(
        '//div[contains(@class,"row") and contains(@class,"mb-4")]'
        '//h3[i[contains(@class,"fa-scrubber")]]')
    if not headings:
        headings = tree.xpath('//h3[i[contains(@class,"fa-scrubber")]]')
    base_for_links = canonical or (_normalise(url) if url else BASE)
    for heading in headings:
        name = re.sub(r"^\s*DVD:\s*", "", clean_text(heading.text_content()),
                      flags=re.I)
        if not name or name.casefold() in seen_groups:
            continue
        seen_groups.add(name.casefold())
        group: Dict[str, Any] = {"name": name}
        hrefs = heading.xpath("ancestor::a[1]/@href")
        if hrefs:
            group["urls"] = [absolute_url(base_for_links, hrefs[0])]
        groups.append(group)
    if groups:
        result["groups"] = groups
    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    anchors = tree.xpath(
        '//div[contains(@class,"row") and contains(@class,"d-flex") '
        'and contains(@class,"justify-content-center") '
        'and contains(@class,"text-light")]/a')
    for anchor in anchors:
        imgs = anchor.xpath(".//img/@alt")
        name = clean_text(imgs[0] if imgs else anchor.text_content())
        name = normalise_performer_name(name)
        if not name or name.casefold() in seen_performers:
            continue
        seen_performers.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base_for_links, href)]
        performers.append(performer)
    if not performers:
        actors = video.get("actor") or []
        if isinstance(actors, dict):
            actors = [actors]
        for actor in actors if isinstance(actors, list) else []:
            if not isinstance(actor, dict):
                continue
            name = normalise_performer_name(clean_text(actor.get("name")))
            if not name or name.casefold() in seen_performers:
                continue
            seen_performers.add(name.casefold())
            performer = {"name": name}
            actor_id = actor.get("@id")
            if isinstance(actor_id, str) and actor_id.strip():
                performer["urls"] = [actor_id.strip()]
            performers.append(performer)
    if performers:
        result["performers"] = performers
    tags: List[str] = []
    tag_nodes = tree.xpath(
        '//div[contains(@class,"row") and contains(@class,"mb-4")]'
        '//h3[not(i)]')
    if not tag_nodes:
        tag_nodes = tree.xpath(
            '//div[@class="row mb-4 px-0"]//h3[not(i)]')
    for node in tag_nodes:
        name = clean_text(node.text_content())
        if name:
            tags.append(name)
    if tags:
        result["tags"] = normalise_tag_list(tags)
    return result


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    objects = _ld_objects(tree)
    movie = _ld_matching(objects, {"movie"})
    if not movie:
        for obj in objects:
            if obj.get("datePublished") or obj.get("duration"):
                movie = obj
                break
    name = clean_text(movie.get("name"))
    if not name:
        heading = first_text(tree, ["//h1"])
        if " - " in heading:
            heading = heading.rsplit(" - ", 1)[0]
        name = heading
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//link[@rel="alternate" and @hreflang="en"]/@href',
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or (_normalise(url) if url else "")
    if canonical:
        result["urls"] = [canonical]
    synopsis = first_text(tree, [
        '//div[contains(@class,"my-text")]',
        '//div[contains(@class,"text-justify")]',
    ])
    if not synopsis:
        synopsis = clean_text(movie.get("description") or movie.get("text"))
    if synopsis:
        result["synopsis"] = synopsis
    image = first_attr(tree, [
        '//div[contains(@class,"col-sm-8") and contains(@class,"col-lg-3")]'
        '//img/@src',
        '//div[contains(@class,"col-sm-8")]//img/@src',
        '//meta[@property="og:image"]/@content',
    ]) or _ld_image(movie)
    if image:
        result["front_image"] = absolute_url(BASE, image)
    date = _ld_date(objects) or _parse_date(first_attr(tree, [
        '//meta[@property="video:release_date"]/@content',
        '//time/@datetime',
    ]))
    if date:
        result["date"] = date
    studio = ""
    author = movie.get("author")
    if isinstance(author, dict):
        studio = clean_text(author.get("name"))
    if not studio:
        publisher = movie.get("publisher")
        if isinstance(publisher, dict):
            studio = clean_text(publisher.get("name"))
    if not studio:
        studio = first_text(tree, [
            '//*[i[contains(@class,"fa-video")]]/span',
        ])
    if not studio:
        studio = re.sub(
            r"\.com$", "", first_attr(tree, [
                '//meta[@property="og:site_name"]/@content',
            ]), flags=re.I).strip()
    if studio:
        result["studio"] = {"name": studio}
    duration = 0
    for node in tree.xpath('//*[contains(text(),"Time:")]'):
        match = re.search(
            r"Time:\s*(?:(\d+)\s*hours?)?\s*(?:(\d+)\s*minutes?)?",
            clean_text(node.text_content()), re.I)
        if match and (match.group(1) or match.group(2)):
            duration = (int(match.group(1) or 0) * 3600 +
                        int(match.group(2) or 0) * 60)
            break
    if not duration:
        duration = _iso_duration(movie.get("duration"))
    if duration:
        result["duration"] = duration
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    target = _normalise(url)
    try:
        markup = get_text(target, site="gaynetwork", timeout=40.0)
    except WebError:
        return {}
    scene = parse_scene(markup, url)
    groups = scene.get("groups") or []
    if groups:
        group_urls = groups[0].get("urls") or []
        if group_urls and is_group_url(group_urls[0]):
            try:
                group_markup = get_text(
                    _normalise(group_urls[0]), site="gaynetwork",
                    timeout=40.0)
            except WebError:
                group_markup = ""
            if group_markup:
                extra = parse_group(group_markup, group_urls[0])
                if extra.get("front_image"):
                    groups[0]["front_image"] = extra["front_image"]
    return scene


def fetch_group(url: str) -> Dict[str, Any]:
    if not is_group_url(url):
        return {}
    try:
        markup = get_text(_normalise(url), site="gaynetwork", timeout=40.0)
    except WebError:
        return {}
    return parse_group(markup, url)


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
        "groupByURL": lambda p: fetch_group(str(p.get("url") or "")),
    }
    return run_stash_cli(
        handlers, script_file=__file__, normaliser=_stash_result,
        argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
