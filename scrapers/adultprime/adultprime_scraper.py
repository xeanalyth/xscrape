#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultPrime (legacy studio site and adult-prime.com)."""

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

BASE = "https://adult-prime.com"
SITE_HOSTS = {
    "adultprime.com", "www.adultprime.com",
    "adult-prime.com", "www.adult-prime.com",
}
LANGUAGES = ("de", "nl")
# The old spider scoped this cookie to adult-prime.com only.  Send the English
# language preference explicitly to both domains and request the English route
# for adult-prime.com language-prefixed URLs.
COOKIE_HEADERS = {"Cookie": "ap_lang=en"}
LANGUAGE_PATH_RE = re.compile(r"^/(de|nl)(?=/|$)", re.I)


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


def _host_without_www(url: str) -> str:
    host = _host(url)
    return host[4:] if host.startswith("www.") else host


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    text = _normalise(url)
    if not is_site_url(text):
        return False
    parts = urllib.parse.urlsplit(text)
    path = parts.path or ""
    host = _host_without_www(text)
    if host == "adultprime.com":
        return path.startswith("/studios/video") and len(
            [part for part in path.split("/") if part]) >= 3
    clean_path = LANGUAGE_PATH_RE.sub("", path)
    if clean_path.startswith("/videos"):
        return False
    if clean_path.startswith("/video/") and len(clean_path) > len("/video/"):
        return True
    if clean_path == "/video.php" and parts.query:
        return True
    return False


def language_for_url(url: str) -> str:
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    match = LANGUAGE_PATH_RE.match(path)
    return match.group(1).lower() if match else "en"


def request_url(url: str) -> str:
    text = _normalise(url)
    if _host_without_www(text) == "adult-prime.com":
        parts = urllib.parse.urlsplit(text)
        path = LANGUAGE_PATH_RE.sub("", parts.path or "/") or "/"
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, path, parts.query, ""))
    return text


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
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    month = re.search(
        r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if month:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    f"{month.group(1)} {month.group(2)} {month.group(3)}",
                    fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    numeric = re.search(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", text)
    if numeric:
        for fmt in ("%d-%m-%Y", "%m-%d-%Y"):
            try:
                return dt.datetime.strptime(numeric.group(0), fmt).strftime(
                    "%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _json_ld_video(markup: str) -> Dict[str, Any]:
    for match in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', markup or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "VideoObject":
                return item
            if isinstance(item, dict) and isinstance(item.get("@graph"), list):
                for entry in item["@graph"]:
                    if isinstance(entry, dict) and entry.get("@type") == "VideoObject":
                        return entry
    return {}


def _duration_seconds(value: str) -> int:
    text = clean_text(value)
    if not text:
        return 0
    iso = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text.upper())
    if iso:
        return (int(iso.group(1) or 0) * 3600 +
                int(iso.group(2) or 0) * 60 + int(iso.group(3) or 0))
    clock = re.fullmatch(r"(\d+):(\d{2})(?::(\d{2}))?", text)
    if clock:
        if clock.group(3) is not None:
            return (int(clock.group(1)) * 3600 +
                    int(clock.group(2)) * 60 + int(clock.group(3)))
        return int(clock.group(1)) * 60 + int(clock.group(2))
    match = re.search(r"(\d+)\s*min", text, re.I)
    return int(match.group(1)) * 60 if match else 0


def _background_url(value: str) -> str:
    match = re.search(r"url\(\s*['\"]?([^'\")]+)", value or "")
    return match.group(1).strip() if match else ""


def _label_anchors(tree: Any, labels: tuple) -> List[Any]:
    """Return anchors following a label element up to the next label."""
    result: List[Any] = []
    for label in tree.xpath('//b | //strong'):
        text = clean_text(label.text_content()).casefold()
        if not any(word in text for word in labels):
            continue
        sibling = label.getnext()
        while sibling is not None:
            tag = sibling.tag.lower() if isinstance(sibling.tag, str) else ""
            if tag in ("b", "strong"):
                break
            if tag == "a":
                result.append(sibling)
            elif tag in ("span", "div", "p"):
                result.extend(sibling.xpath(".//a"))
            sibling = sibling.getnext()
    return result


def _studio_value(tree: Any, video_ld: Dict[str, Any]) -> Dict[str, Any]:
    company = video_ld.get("productionCompany")
    name = ""
    if isinstance(company, dict):
        name = clean_text(company.get("name"))
    if not name:
        node = tree.xpath('//a[contains(@class,"vhero-eyebrow")]')
        if node:
            img_alt = node[0].xpath(".//img/@alt")
            name = clean_text(img_alt[0] if img_alt else node[0].text_content())
    if not name:
        anchors = _label_anchors(tree, ("studio",))
        if anchors:
            name = clean_text(anchors[0].text_content())
    if not name:
        return {}
    studio: Dict[str, Any] = {"name": name}
    anchor = tree.xpath('//a[contains(@class,"vhero-eyebrow")]/@href')
    if anchor:
        studio["urls"] = [absolute_url(BASE, anchor[0])]
    return studio


def _tag_names(tree: Any) -> List[str]:
    values: List[str] = []
    seen = set()
    anchors = _label_anchors(tree, ("niches", "tags", "categories"))
    anchors.extend(tree.xpath(
        '//div[contains(@class,"tags") or contains(@class,"categories")]//a'))
    for anchor in anchors:
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        values.append(name)
    if not values:
        keywords = first_attr(tree, [
            '//meta[@name="keywords"]/@content',
            '//meta[@name="description"]/@content',
        ])
        if keywords and "," in keywords:
            for item in keywords.split(","):
                item = item.strip()
                if item and item.casefold() not in seen:
                    seen.add(item.casefold())
                    values.append(item)
    return values


def _performers(tree: Any, video_ld: Dict[str, Any], base: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//a[contains(@class,"video-model-chip")]')
    anchors.extend(_label_anchors(tree, ("performer", "performers")))
    for anchor in anchors:
        span_text = first_text(anchor, ['.//span'])
        img_alt = first_attr(anchor, ['.//img/@alt'])
        name = span_text or img_alt or clean_text(anchor.text_content())
        name = re.sub(r"\s*\+\d+$", "", name).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(base, href)]
        result.append(performer)
    if not result:
        actors = video_ld.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        if isinstance(actors, list):
            for actor in actors:
                name = clean_text(actor.get("name") if isinstance(actor, dict)
                                  else actor)
                if not name or name.casefold() in seen:
                    continue
                seen.add(name.casefold())
                result.append({"name": name})
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    video_ld = _json_ld_video(markup)
    source = _normalise(url)
    base = _base_url(source)
    title = first_text(tree, [
        '//h1[contains(@class,"vhero-title")]',
        '//div[contains(@class,"ap-breadcrumbs")]//li[contains(@class,"active-crumb")]',
        '//div[contains(@class,"video-title")]',
        '//h1',
    ]) or clean_text(video_ld.get("name"))
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical:
        canonical = absolute_url(base, canonical)
    urls = _merge_urls(canonical, source)
    if urls:
        result["urls"] = urls

    date = ""
    if video_ld.get("uploadDate"):
        date = _parse_date(str(video_ld.get("uploadDate")))
    if not date:
        for node in tree.xpath(
                '//span[contains(@class,"vhero-meta-item")] | '
                '//div[@id="theatre-row"]//span[contains(@class,"description-releasedate")]'):
            date = _parse_date(node.text_content())
            if date:
                break
    if date:
        result["date"] = date

    details = clean_text(video_ld.get("description"))
    if not details:
        details = first_text(tree, [
            '//p[contains(@class,"vhero-desc")]',
            '//p[contains(@class,"ap-limited-description-text")]',
        ])
    if details:
        result["details"] = details

    image = video_ld.get("thumbnailUrl")
    if isinstance(image, list):
        image = image[0] if image else ""
    if not image:
        image = first_attr(tree, [
            '//img[contains(@class,"vhero-bg")]/@src',
            '//div[@id="theatre-row"]//video/@poster',
            '//meta[@property="og:image"]/@content',
        ])
    if not image:
        for node in tree.xpath(
                '//div[@id="theatre-row"]//div[contains(@style,"background-image")]/@style'):
            candidate = _background_url(node)
            if candidate and "player-placeholder" not in candidate:
                image = candidate
                break
    if image:
        result["image"] = absolute_url(base, str(image))

    performers = _performers(tree, video_ld, base)
    if performers:
        result["performers"] = performers

    studio = _studio_value(tree, video_ld)
    if studio:
        result["studio"] = studio

    tags = _tag_names(tree)
    if tags:
        result["tags"] = normalise_tag_list(tags)

    code_source = first_attr(tree, [
        '//meta[@property="og:url"]/@content',
        '//link[@rel="canonical"]/@href',
    ]) or source
    code_path = urllib.parse.urlsplit(code_source).path
    code_match = None
    if code_path.startswith("/studios/video/"):
        code_match = re.search(r"(\d+)$", code_path.rstrip("/"))
    if not code_match and image:
        code_match = re.search(r"/(\d+)/[^/]*$", str(image))
    if not code_match:
        code_match = re.search(r"(\d+)$", code_path.rstrip("/"))
    if code_match:
        result["code"] = code_match.group(1)

    seconds = _duration_seconds(str(video_ld.get("duration") or ""))
    if not seconds:
        for node in tree.xpath(
                '//span[contains(@class,"vhero-meta-item")] | '
                '//div[contains(@class,"video-meta")]//span[contains(@class,"video-meta-chip")]'):
            text = clean_text(node.text_content())
            if re.fullmatch(r"\d+:\d{2}(?::\d{2})?", text):
                seconds = _duration_seconds(text)
                break
    if seconds:
        result["duration"] = seconds
    return result


def _parse_search(markup: str, base: str) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    cards = tree.xpath(
        '//a[contains(@class,"card") and contains(@href,"/video/")]')
    if not cards:
        cards = tree.xpath('//a[contains(@href,"/video/") or contains(@href,"/studios/video/")]')
    for anchor in cards:
        href = str(anchor.get("href") or "").strip()
        if not href:
            continue
        url = absolute_url(base, href)
        if url in seen:
            continue
        title = first_attr(anchor, ['.//img/@alt'])
        if not title:
            title = first_text(anchor, ['.//*[contains(@class,"description-title")]'])
        if not title:
            title = first_text(anchor, ['.//*[contains(@class,"title")]//span'])
        if not title:
            title = clean_text(anchor.text_content())
            title = re.sub(r"^\d{1,2}:\d{2}\s*(?:Watch Video\s*)?", "", title).strip()
        if not title:
            continue
        seen.add(url)
        card: Dict[str, Any] = {"title": title, "urls": [url]}
        image = first_attr(anchor, [
            './/img/@src',
            './/*[contains(@class,"ap-slider-img")]/@data-src',
        ])
        if image:
            card["image"] = absolute_url(base, image)
        date = first_text(anchor, [
            './/*[contains(@class,"description-releasedate")]',
            './/span[contains(@class,"date")]',
        ])
        if date:
            parsed = _parse_date(date)
            if parsed:
                card["date"] = parsed
        results.append(card)
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search/?" + urllib.parse.urlencode({"q": text})
    try:
        markup = get_text(url, site="adultprime", headers=COOKIE_HEADERS)
    except WebError:
        return []
    return _parse_search(markup, BASE)[:max(0, int(limit or 20))]


def fetch_scene(url: str) -> Dict[str, Any]:
    source = _normalise(url)
    if not is_scene_url(source):
        return {}
    target = request_url(source)
    try:
        markup = get_text(target, site="adultprime", headers=COOKIE_HEADERS)
    except WebError:
        return {}
    return parse_scene(markup, source)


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
    query = str(payload.get("title") or payload.get("name") or "").strip()
    if not query:
        return {}
    results = search_scenes(query)
    if not results:
        return {}
    best = pick_best(results, query) or results[0]
    urls = best.get("urls") or []
    if urls:
        full = fetch_scene(urls[0])
        if full:
            return full
    return best if isinstance(best, dict) else {}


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
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
