#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the AdultEmpireCash storefront sites."""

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
    get_text_with_age_confirmation, parse_html,
)

BASE = "https://18lust.com"
SITE_DOMAINS = {
    "18lust.com", "blackmassivecocks.com", "braziliantransgirls.com",
    "bruthasinc.com", "concoxxxion.com", "elegantangel.com",
    "evasiveangles.com", "forbiddenfruitsfilms.com", "helixstudios.com",
    "hornyhousehold.com", "jayspov.net", "jodiwest.com",
    "jonathanjordanxxx.com", "kingsoffetish.com", "latinoguysporn.com",
    "lewood.com", "only3x.com", "reaganfoxx.com", "rodneymoorestore.com",
    "sinematica.com", "spankmonster.com", "starstroker.com",
    "stephousexxx.com", "store.evilangel.com", "store.evilangelvideo.com",
    "store.freeones.com", "store18.com", "streaming.iafd.com", "taboolu.com",
    "thirdworldxxx.com", "transationalfantasies.com", "wcpclub.com",
    "westcoastproductions.com",
}
LISTING_PREFIXES = (
    "/account", "/join", "/help", "/terms", "/privacy", "/cart", "/shop",
    "/watch", "/search", "/login", "/signup", "/streaming-scene-tags",
    "/18-lust-porn-stars", "/porn-stars", "/browse", "/categories",
)
STUDIO_MAP = {
    "Belladonna": "Belladonna Entertainment",
    "Christoph Clark": "Christoph Clark Online",
    "Jay Sin": "Jay Sin XXX",
    "Jonni Darkko": "Jonni Darkko XXX",
    "Nacho Vidal": "Nacho Vidal Hardcore",
    "Jay Rock Clips": "Jay's POV",
    "LeWood Productions": "LeWood",
    "LeWood Selects": "LeWood",
}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    try:
        host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def is_site_url(url: str) -> bool:
    host = _host(url)
    return host in SITE_DOMAINS


def is_scene_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    path = urllib.parse.urlsplit(text).path or "/"
    if path == "/" or any(path.startswith(prefix) for prefix in LISTING_PREFIXES):
        return False
    segments = [segment for segment in path.split("/") if segment]
    if len(segments) < 2:
        return False
    if re.search(r"\d", segments[0]):
        return True
    return (len(segments) >= 3
            and segments[0].casefold() in
            {"video", "videos", "scene", "scenes", "clip", "clips"}
            and segments[1].isdigit())


def _base_url(url: str) -> str:
    text = _normalise(url)
    if text:
        parts = urllib.parse.urlsplit(text)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return BASE


def _merge_urls(*values: str) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"^(?:Released|Release Date|Date)\s*:?\s*", "", text, flags=re.I)
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return iso.group(0)
    month = re.search(
        r"\b([A-Za-z]{3,9}\.?)\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if month:
        month_name = month.group(1).rstrip(".")
        for fmt in ("%b %d %Y", "%B %d %Y"):
            try:
                return dt.datetime.strptime(
                    f"{month_name} {month.group(2)} {month.group(3)}",
                    fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    numeric = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if numeric:
        for fmt in ("%m/%d/%Y", "%d/%m/%Y"):
            try:
                return dt.datetime.strptime(numeric.group(0), fmt).strftime(
                    "%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _clean_studio(value: str) -> str:
    text = clean_text(value)
    text = re.sub(r"^Studio\s*:?\s*", "", text, flags=re.I)
    text = re.sub(r"^Evil Angel\s*-\s*", "", text)
    text = STUDIO_MAP.get(text, text)
    text = re.sub(r"\s+Clips$", "", text)
    return text.strip()


def _studio(tree: Any) -> Dict[str, Any]:
    for node in tree.xpath('//div[contains(@class,"studio")]'):
        text = clean_text(node.text_content())
        if text:
            name = _clean_studio(text)
            if name:
                result: Dict[str, Any] = {"name": name}
                link = node.xpath(".//a/@href")
                if link:
                    result["urls"] = [absolute_url(BASE, link[0])]
                return result
    value = first_text(tree, [
        '//div[@id="video-container-details"]//div[contains(@class,"studio")]',
        '//div[contains(@class,"studio")]',
    ])
    if value:
        name = _clean_studio(value)
        if name:
            return {"name": name}
    return {}


def _synopsis(tree: Any) -> str:
    nodes = tree.xpath('//div[contains(@class,"synopsis")]')
    if not nodes:
        return ""
    node = nodes[0]
    paragraphs = [clean_text(p.text_content()) for p in node.xpath(".//p")]
    paragraphs = [p for p in paragraphs if p]
    if paragraphs:
        return "\n\n".join(paragraphs)
    return clean_text(node.text_content())


def _scene_image(tree: Any) -> str:
    for style in tree.xpath("//style"):
        text = style.text_content()
        if ("empire-player-video-container" in text or
                "poster-image-background" in text):
            match = re.search(
                r"background(?:-image)?\s*:\s*url\(\s*['\"]?([^'\")]+)",
                text)
            if match:
                return match.group(1).strip()
    return first_attr(tree, [
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
        '//link[@rel="image_src"]/@href',
    ])


def _parse_performer_anchors(anchors: List[Any], base: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    seen = set()
    for anchor in anchors:
        name_node = anchor.xpath('.//*[contains(@class,"performer-name")]')
        name = (clean_text(name_node[0].text_content()) if name_node
                else clean_text(anchor.text_content()))
        if not name:
            name = clean_text(anchor.get("title") or "")
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base, href)]
        result.append(performer)
    return result


def _duration_parts(text: str) -> Dict[str, int]:
    cleaned = clean_text(text)
    cleaned = re.sub(r"^(?:Length|Runtime)\s*:?\s*", "", cleaned, flags=re.I)
    hours = 0
    minutes = 0
    seconds = 0
    match = re.search(r"(\d+)\s*hrs?", cleaned, re.I)
    if match:
        hours = int(match.group(1))
    match = re.search(r"(\d+)\s*mins?", cleaned, re.I)
    if match:
        minutes = int(match.group(1))
    if not hours and not minutes:
        match = re.match(r"^(\d+):(\d{2})(?::(\d{2}))?$", cleaned)
        if match:
            if match.group(3) is not None:
                hours, minutes, seconds = (
                    int(match.group(1)), int(match.group(2)),
                    int(match.group(3)))
            else:
                minutes, seconds = int(match.group(1)), int(match.group(2))
    return {"hours": hours, "minutes": minutes, "seconds": seconds}


def _scene_duration(tree: Any) -> int:
    for node in tree.xpath('//div[contains(@class,"release-date")]'):
        text = clean_text(node.text_content())
        if not re.search(r"length|runtime", text, re.I):
            continue
        parts = _duration_parts(text)
        total = (parts["hours"] * 3600 + parts["minutes"] * 60 +
                 parts["seconds"])
        if total:
            return total
    return 0


def _movie_duration(tree: Any) -> str:
    for node in tree.xpath('//span[@itemprop="duration"]'):
        text = clean_text(node.text_content())
        text = re.sub(r"^Runtime\s*:?\s*", "", text, flags=re.I).strip()
        if re.match(r"^\d+:\d{2}(?::\d{2})?$", text):
            return text
        parts = _duration_parts(text)
        if parts["hours"] or parts["minutes"] or parts["seconds"]:
            return (f"{parts['hours']}:{parts['minutes']:02d}:"
                    f"{parts['seconds']:02d}")
    for node in tree.xpath('//div[contains(@class,"release-date")]'):
        text = clean_text(node.text_content())
        if not re.search(r"length|runtime", text, re.I):
            continue
        parts = _duration_parts(text)
        if parts["hours"] or parts["minutes"] or parts["seconds"]:
            return (f"{parts['hours']}:{parts['minutes']:02d}:"
                    f"{parts['seconds']:02d}")
    return ""


def _director(tree: Any) -> str:
    for node in tree.xpath('//div[contains(@class,"director")]'):
        text = clean_text(node.text_content())
        text = re.sub(r"^Director\s*:?\s*", "", text, flags=re.I)
        text = re.sub(r"\s+,", ",", text)
        text = re.sub(r"\s{2,}", " ", text).strip(" ,")
        if text and text.casefold() != "unknown":
            return text
    span = first_text(tree, [
        '//span[@itemprop="director"]/a/span',
        '//span[@itemprop="director"]',
    ])
    return "" if not span or span.casefold() == "unknown" else span


def _canonical_urls(tree: Any, url: str, base: str) -> List[str]:
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ])
    if canonical:
        canonical = absolute_url(base, canonical)
    return _merge_urls(canonical, _normalise(url) if url else "")


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    base = _base_url(url)
    title = first_text(tree, [
        '//h1[contains(@class,"description")]',
        '//h1[not(contains(.,"PPM minutes"))]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    urls = _canonical_urls(tree, url, base)
    if urls:
        result["urls"] = urls

    date_text = first_text(tree, [
        '//div[contains(@class,"release-date")][1]',
    ])
    if date_text:
        date = _parse_date(date_text)
        if date:
            result["date"] = date

    details = _synopsis(tree)
    if details:
        result["details"] = details

    tag_nodes = tree.xpath(
        '//div[contains(@class,"tags")]//a | '
        '//div[contains(@class,"categories")]//a | '
        '//a[@data-label="Attribute" or @data-label="Tag"]')
    tag_values = []
    seen_tags = set()
    for node in tag_nodes:
        name = clean_text(node.text_content())
        if not name or name.casefold() in seen_tags:
            continue
        if name.casefold() in {"tags", "categories"}:
            continue
        seen_tags.add(name.casefold())
        tag_values.append(name)
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)

    anchors = tree.xpath(
        '//a[@label="Clip Attribute - Performer"] | '
        '//a[@data-label="Performer"] | '
        '//div[contains(@class,"video-performer")]//a | '
        '//div[contains(@class,"video-performer-container")]//a')
    performers = _parse_performer_anchors(anchors, base)
    if performers:
        result["performers"] = performers

    studio = _studio(tree)
    if studio:
        result["studio"] = studio

    image = _scene_image(tree)
    if image:
        result["image"] = absolute_url(base, image)

    code_source = first_attr(tree, [
        '//meta[@property="og:url"]/@content',
        '//link[@rel="canonical"]/@href',
    ]) or _normalise(url)
    code_match = re.search(r"^https?://[^/]+/(?:shop/)?(\d+)/", code_source)
    if not code_match:
        code_match = re.search(
            r"^https?://[^/]+/(?:video|videos|scene|scenes|clip|clips)/"
            r"(\d+)/", code_source, re.I)
    if code_match:
        result["code"] = code_match.group(1)

    director = _director(tree)
    if director:
        result["director"] = director

    duration = _scene_duration(tree)
    if duration:
        result["duration"] = duration

    groups: List[Dict[str, Any]] = []
    seen_groups = set()
    for anchor in tree.xpath(
            '//h1[contains(@class,"description")]/following-sibling::p//a'):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen_groups:
            continue
        seen_groups.add(name.casefold())
        group: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            group["urls"] = [absolute_url(base, href)]
        groups.append(group)
    if groups:
        result["groups"] = groups
    return result


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    base = _base_url(url)
    name = first_text(tree, [
        '//h1[contains(@class,"description")]',
        '//h1[not(contains(.,"PPM minutes"))]',
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    urls = _canonical_urls(tree, url, base)
    for href in tree.xpath(
            '//div[contains(@class,"w3-container")]//a[@target="_blank"]'
            '[@rel="nofollow"]/@href'):
        external = re.sub(r"\?(?:refId|partner_id)=.+$", "",
                          str(href).strip())
        if external:
            urls = _merge_urls(*urls, external)
    if urls:
        result["urls"] = urls

    date_text = first_text(tree, [
        '//div[contains(@class,"release-date")][1]',
        '//div[@class="w3-container w3-padding"]/text()[3]',
    ])
    if date_text:
        date = _parse_date(date_text)
        if date:
            result["date"] = date

    synopsis = _synopsis(tree)
    if not synopsis:
        synopsis = first_text(tree, ['//p[@itemprop="description"]'])
    if synopsis:
        result["synopsis"] = synopsis

    director = _director(tree)
    if director:
        result["director"] = director

    duration = _movie_duration(tree)
    if duration:
        result["duration"] = duration

    studio = _studio(tree)
    if studio:
        result["studio"] = studio

    front = first_attr(tree, [
        '//link[@rel="image_src"]/@href',
        '//meta[@property="og:image"]/@content',
        '//meta[@name="og:image"]/@content',
    ])
    if not front:
        for src in tree.xpath('//div[contains(@class,"carousel-item")]//img/@data-src'):
            if "v=back" not in src:
                front = src
                break
    if front:
        result["front_image"] = absolute_url(base, front)

    back = ""
    for src in tree.xpath('//div[contains(@class,"carousel-item")]//img/@data-src'):
        if "v=back" in src:
            back = src
            break
    if not back:
        sources = [
            src for src in tree.xpath(
                '//div[contains(@class,"carousel-item")]//img/@data-src')
            if src and src != front
        ]
        if sources:
            back = sources[0]
    if back:
        result["back_image"] = absolute_url(base, back)
    return result


def _fetch(url: str) -> str:
    return get_text_with_age_confirmation(url, site="adultempirecash",
                                          timeout=40.0)


def fetch_scene(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_scene_url(text):
        return {}
    try:
        markup = _fetch(text)
    except WebError:
        return {}
    return parse_scene(markup, text)


def fetch_group(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_scene_url(text):
        return {}
    try:
        markup = _fetch(text)
    except WebError:
        return {}
    return parse_group(markup, text)


def _urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(item).strip() for item in value if str(item).strip())
    return values


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    return {}


def group_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_scene_url(url):
            group = fetch_group(url)
            if group:
                return group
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
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
