#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the AdultSiteRunner network."""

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

BASE = "https://daddycarl.com"
STUDIO_MAP = {
    "blackboyaddictionz": "Black Boy Addictionz",
    "blacksondaddies": "Blacks on Daddies",
    "boundjocks": "Bound Jocks",
    "boyshalfwayhouse": "Boys Halfway House",
    "coltstudiogroup": "Colt Studio Group",
    "daddycarl": "Daddy Carl",
    "daddyluiggi": "Daddy Luiggi",
    "daddyraw": "Daddy Raw",
    "hotoldermale": "Hot Older Male",
    "monstercub": "Monster Cub",
    "myfirstdaddy": "My First Daddy",
    "mystepfucker": "My Step Fucker",
    "older4me": "Older4Me",
    "playdaddy": "Play Daddy",
    "raunchybastards": "Raunchy Bastards",
    "stockydudes": "Stocky Dudes",
    "toplatindaddies": "Top Latin Daddies",
}
SITE_HOSTS = {f"{key}.com" for key in STUDIO_MAP} | {
    f"www.{key}.com" for key in STUDIO_MAP}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    except ValueError:
        return ""


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(re.match(r"^/scene/\d+(?:-|/|$)", path))


def is_performer_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(re.match(r"^/profile/\d+(?:-|/|$)", path))


def _base_url(url: str) -> str:
    text = _normalise(url)
    if text:
        parts = urllib.parse.urlsplit(text)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return BASE


def _domain_key(url: str) -> str:
    host = _host(url)
    if host.startswith("www."):
        host = host[4:]
    for key in STUDIO_MAP:
        if host == f"{key}.com" or host.endswith(f".{key}.com"):
            return key
    return ""


def _studio(url: str) -> Dict[str, Any]:
    key = _domain_key(url)
    if not key:
        return {}
    origin = f"https://{key}.com"
    return {"name": STUDIO_MAP[key], "urls": [origin]}


def _merge_urls(*values: str) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _canonical_urls(tree: Any, url: str, base: str) -> List[str]:
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical:
        canonical = absolute_url(base, canonical)
    source = _normalise(url) if url else ""
    return _merge_urls(canonical, source)


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    match = re.search(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if match:
        for fmt in ("%b %d %Y", "%B %d %Y"):
            try:
                return dt.datetime.strptime(
                    f"{match.group(1)} {match.group(2)} {match.group(3)}",
                    fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _duration_seconds(value: str) -> int:
    text = clean_text(value)
    match = re.search(r"(\d+)\s*(?:hrs?|hours?)?\s*(?:(\d+)\s*)?min", text, re.I)
    if not match:
        return 0
    hours = int(match.group(1)) if re.search(r"hrs?|hours?", text, re.I) else 0
    minutes = int(match.group(2) if hours and match.group(2) else match.group(1))
    return hours * 3600 + minutes * 60


def _scene_date(tree: Any) -> str:
    for node in tree.xpath(
            '//h5[contains(normalize-space(.),"Details")] | '
            '//span[contains(@class,"sceneDetails")]'):
        text = clean_text(node.text_content())
        text = re.sub(r"^Details\s*:\s*", "", text, flags=re.I)
        date = _parse_date(text)
        if date:
            return date
    for node in tree.xpath('//div[contains(@class,"sceneDetails")]'):
        date = _parse_date(node.text_content())
        if date:
            return date
    return ""


def _new_scene_performers(tree: Any, details_nodes: List[Any],
                          base_url: str) -> List[Dict[str, Any]]:
    anchors = []
    for node in details_nodes:
        anchors.extend(node.xpath(
            './/span[contains(@class,"perfImage")]/a'))
    if not anchors:
        anchors = tree.xpath('//span[contains(@class,"perfImage")]/a')
    result: List[Dict[str, Any]] = []
    seen = set()
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        if not name:
            name = clean_text(anchor.get("title") or "")
        if not name and anchor.xpath(".//img/@alt"):
            name = re.sub(
                r"^Photo of\s+", "", clean_text(anchor.xpath(".//img/@alt")[0]),
                flags=re.I)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base_url, href)]
        result.append(performer)
    return result


def _old_scene_performers(tree: Any, base_url: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//div[contains(@class,"scenePerformers")]/a | '
        '//div[contains(@class,"scenePerformers")]//a[@class="scenePerfLnk"]')
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base_url, href)]
        result.append(performer)
    if result:
        return result
    for node in tree.xpath('//div[contains(@class,"scenePerf")]'):
        spans = node.xpath('.//span[contains(@class,"perfName")]')
        for span in spans:
            name = clean_text(span.text_content())
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            performer = {"name": name}
            href = (str(node.get("data-href") or "") or
                    str(span.get("data-href") or "")).strip()
            if href:
                performer["urls"] = [absolute_url(base_url, href)]
            result.append(performer)
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    source = _normalise(url)
    base = _base_url(source)
    new_details = tree.xpath('//div[contains(@class,"container_styled_1")]')
    title = ""
    if new_details:
        title = first_text(tree, [
            '//h2[contains(@class,"sectionMainTitle")]',
        ])
    if not title:
        title = first_text(tree, [
            '//div[contains(@class,"sceneTitle")]',
        ])
    if not title:
        title = first_text(tree, ['//h1', '//h2'])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    urls = _canonical_urls(tree, source, base)
    if urls:
        result["urls"] = urls
    canonical = urls[0] if urls else source
    base_for_links = _base_url(canonical or base)

    studio = _studio(canonical) or _studio(source)
    if studio:
        result["studio"] = studio

    code = ""
    if new_details:
        path = urllib.parse.urlsplit(canonical).path
        match = re.match(r"^/scene/(\d+)-", path)
        if match:
            code = match.group(1)
    if not code:
        raw_code = first_attr(tree, [
            '//div[contains(@class,"sceneImgBig")]/@id',
        ])
        digits = re.search(r"\d+", raw_code)
        if digits:
            code = digits.group(0)
    if not code:
        digits = re.search(r"/scene/(\d+)", urllib.parse.urlsplit(source).path)
        if digits:
            code = digits.group(1)
    if code:
        result["code"] = code

    date = _scene_date(tree)
    if date:
        result["date"] = date

    performers: List[Dict[str, Any]] = []
    tags: List[str] = []
    details = ""
    image = ""
    if new_details:
        container = new_details[0]
        performers = _new_scene_performers(tree, new_details, base_for_links)
        tag_nodes = container.xpath(
            './/h5[contains(normalize-space(.),"Categories")]//a')
        tags = [clean_text(node.text_content()) for node in tag_nodes]
        paragraphs = [clean_text(p.text_content())
                      for p in container.xpath(".//p")]
        details = "\n\n".join(p for p in paragraphs if p)
        image = first_attr(tree, [
            '//meta[@property="og:image"]/@content',
            '//meta[@name="og:image"]/@content',
        ]) or first_attr(container, ['.//img[contains(@class,"img-responsive")]/@src'])
        for node in container.xpath(
                './/h5[contains(normalize-space(.),"Details")]'):
            duration = _duration_seconds(node.text_content())
            if duration:
                result["duration"] = duration
                break
    else:
        performers = _old_scene_performers(tree, base_for_links)
        tags = [clean_text(node.text_content())
                for node in tree.xpath('//a[contains(@class,"sceneTagsLnk")]')]
        details = first_text(tree, [
            '//div[contains(@class,"sceneDescription")]',
        ])
        image = first_attr(tree, [
            '//div[contains(@class,"sceneImgBig")]//img/@src',
            '//video/@poster',
            '//meta[@property="og:image"]/@content',
        ])
        if not image:
            for style in tree.xpath(
                    '//div[contains(@style,"background-image")]/@style'):
                match = re.search(r'url\(["\']?([^"\')]+)', style)
                if match:
                    image = match.group(1)
                    break
    if performers:
        result["performers"] = performers
    if tags:
        result["tags"] = normalise_tag_list([tag for tag in tags if tag])
    if not details:
        details = first_attr(tree, [
            '//meta[@name="description"]/@content',
            '//meta[@property="og:description"]/@content',
        ])
    if details:
        result["details"] = details
    if image:
        result["image"] = absolute_url(base_for_links, image)
    return result


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    source = _normalise(url)
    base = _base_url(source)
    sidebars = tree.xpath('//div[contains(@class,"modelProfileSidebar")]')
    sidebar = sidebars[0] if sidebars else None
    name = first_text(tree, [
        '//div[contains(@class,"modelProfileSidebar")]//div[contains(@class,"main_title")]/h3',
        '//div[contains(@class,"main_title")]/h3',
    ])
    if not name:
        name = first_attr(tree, ['//meta[@property="og:title"]/@content'])
        name = re.sub(r"^Model\s*:\s*", "", name, flags=re.I)
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    urls = _canonical_urls(tree, source, base)
    if sidebar is not None:
        social = sidebar.xpath('.//a[contains(@href,"twitter.com")]/@href')
        urls = _merge_urls(*(urls + [str(item) for item in social]))
    if urls:
        result["urls"] = urls
    result["gender"] = "Male"

    values: Dict[str, str] = {}
    if sidebar is not None:
        for item in sidebar.xpath('.//ul/li'):
            label = clean_text(item.text_content())
            strong = item.xpath(".//strong/text()")
            value = clean_text(strong[-1] if strong else "")
            lowered = label.casefold()
            if lowered.startswith("height"):
                values["height"] = value
            elif lowered.startswith("weight"):
                values["weight"] = value
            elif "dick size" in lowered or "penis" in lowered:
                values["penis"] = value
            elif lowered.startswith("cut") or "circumcis" in lowered:
                values["cut"] = value

    height = values.get("height", "")
    if height:
        match = re.search(
            r"(\d+)\s*(?:'|′|ft|feet)?\s*(\d+(?:\.\d+)?)?", height, re.I)
        cm = None
        if match and match.group(1):
            if re.search(r"'|′|ft|feet", height, re.I):
                feet = int(match.group(1))
                inches = float(match.group(2) or 0)
                cm = round((feet * 12 + inches) * 2.54)
            elif "cm" in height.casefold():
                cm = round(float(match.group(1)))
            else:
                try:
                    cm = round(float(match.group(1)) * 2.54)
                except ValueError:
                    cm = None
        if cm:
            result["height"] = str(cm)

    weight = values.get("weight", "")
    if weight:
        match = re.search(r"(\d+(?:\.\d+)?)", weight)
        if match:
            number = float(match.group(1))
            if "kg" in weight.casefold():
                result["weight"] = str(round(number))
            else:
                result["weight"] = str(round(number * 0.45359237))

    penis = values.get("penis", "")
    if penis:
        match = re.search(r"(\d+(?:\.\d+)?)", penis)
        if match:
            number = float(match.group(1))
            if "cm" in penis.casefold():
                result["penis_length"] = str(round(number))
            else:
                result["penis_length"] = str(round(number * 2.54))

    cut = values.get("cut", "")
    if cut:
        if "uncut" in cut.casefold():
            result["circumcised"] = "Uncut"
        elif "cut" in cut.casefold():
            result["circumcised"] = "Cut"

    tags: List[str] = []
    if sidebar is not None:
        for anchor in sidebar.xpath(
                './/a[contains(@href,"/models/tag/") or '
                'contains(@class,"tagsRnd")]'):
            value = clean_text(anchor.text_content())
            if value:
                tags.append(value)
    if tags:
        result["tags"] = normalise_tag_list(tags)

    images: List[str] = []
    if sidebar is not None:
        for src in sidebar.xpath(
                './/div[contains(@class,"profile")]//img[contains(@class,"img-responsive")]/@src'):
            url_value = absolute_url(base, str(src).strip())
            if url_value and url_value not in images:
                images.append(url_value)
    if images:
        result["images"] = images

    details = ""
    if sidebar is not None:
        details = first_text(sidebar, [
            './/div[contains(@class,"main_title")]/p[not(@class)]',
        ])
    if details:
        result["details"] = details
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_scene_url(text):
        return {}
    try:
        markup = get_text(text, site="adultsiterunner")
    except WebError:
        return {}
    return parse_scene(markup, text)


def fetch_performer(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_performer_url(text):
        return {}
    try:
        markup = get_text(text, site="adultsiterunner")
    except WebError:
        return {}
    return parse_performer(markup, text)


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
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByURL": lambda p: fetch_performer(str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
