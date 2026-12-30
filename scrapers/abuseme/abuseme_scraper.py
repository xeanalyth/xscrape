#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AbuseMe (abuseme.net)."""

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

BASE = "https://abuseme.net"
SITE_HOSTS = {"abuseme.net", "www.abuseme.net", "abuseme.com", "www.abuseme.com"}
NON_SCENE_PREFIXES = (
    "/latest", "/trending", "/models", "/keyword", "/tag", "/category",
    "/go", "/wp-json", "/wp-content", "/wp-admin", "/feed", "/search",
)


def _normalise_url(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(_normalise_url(url)).hostname or "").lower()
    except ValueError:
        return ""


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    text = _normalise_url(url)
    if not is_site_url(text):
        return False
    parts = urllib.parse.urlsplit(text)
    path = parts.path or "/"
    if parts.hostname and parts.hostname.lower().endswith("abuseme.com"):
        return path.startswith("/video")
    if any(path.startswith(prefix) for prefix in NON_SCENE_PREFIXES):
        return False
    segments = [segment for segment in path.split("/") if segment]
    return bool(segments)


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    clean = re.sub(r"^[A-Za-z ]+:\s*", "", text).replace("\xa0", " ")
    clean = re.sub(r"\s+", " ", clean).strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
                "%d %B %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _merge_urls(*values: str) -> List[str]:
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _json_ld(markup: str) -> Dict[str, Any]:
    for match in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', markup or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("@type") == "VideoObject":
                return item
            graph = item.get("@graph")
            if isinstance(graph, list):
                for entry in graph:
                    if isinstance(entry, dict) and entry.get("@type") == "VideoObject":
                        return entry
    return {}


def _legacy_performers(markup: str) -> List[str]:
    names: List[str] = []
    for script in re.findall(r"<script[^>]*>(.*?)</script>", markup or "",
                             re.S | re.I):
        if "bbGaParams.shootModels" not in script:
            continue
        for match in re.finditer(r'["\'](\d+)\s*:\s*([^"\']+)["\']', script):
            name = clean_text(match.group(2))
            if name and name not in names:
                names.append(name)
    return names


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    video_ld = _json_ld(markup)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
        '//meta[@name="og:url"]/@content',
    ])
    if canonical and _host(canonical) not in SITE_HOSTS:
        # The old abuseme.com addresses redirect to an unrelated tube network.
        return {}
    title = first_text(tree, [
        '//h1[@class="shoot-title"]',
        '//div[contains(@class,"video-info")]//h2',
        '//h1[contains(@class,"entry-title")]',
        '//h1',
    ]) or clean_text(video_ld.get("name"))
    if title:
        title = re.sub(r"\s+[-|]\s+Abuse Me$", "", title).strip()
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    source_url = url.strip()
    canonical_url = canonical or source_url
    urls = _merge_urls(canonical_url, source_url)
    if urls:
        result["urls"] = urls

    date = ""
    if video_ld.get("uploadDate"):
        date = _parse_date(str(video_ld.get("uploadDate")))
    if not date:
        date = _parse_date(first_text(tree, [
            '//span[contains(@class,"time-full")]',
            '//div[contains(@class,"playerHdr_rgt")]',
            '//time/@datetime',
        ]))
    if date:
        result["date"] = date

    details = clean_text(video_ld.get("description"))
    if not details:
        details = first_text(tree, [
            '//div[contains(@class,"video-description")]',
            '//div[@class="playerTxt"]',
        ]) or first_attr(tree, [
            '//meta[@property="og:description"]/@content',
            '//meta[@name="description"]/@content',
        ])
    if details:
        result["details"] = details

    image = video_ld.get("thumbnailUrl")
    if isinstance(image, list):
        image = image[0] if image else ""
    if not image:
        image = first_attr(tree, [
            '//video/@poster',
            '//img[@class="playerPic"]/@src',
            '//meta[@property="og:image"]/@content',
        ])
    if image:
        result["image"] = absolute_url(canonical_url or BASE, str(image))

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//div[contains(@class,"video-cast")]//a[contains(@class,"cast-pill")]'):
        classes = str(anchor.get("class") or "")
        if "cast-more-toggle" in classes:
            continue
        name = first_text(anchor, ['.//span[contains(@class,"cp-name")]'])
        if not name:
            name = clean_text(anchor.text_content())
        name = re.sub(r"\s*·\s*\d+$", "", name).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(canonical_url or BASE, href)]
        performers.append(performer)
    if not performers:
        for name in _legacy_performers(markup):
            if name.casefold() in seen:
                continue
            seen.add(name.casefold())
            performers.append({"name": name})
    if performers:
        result["performers"] = performers

    tag_values: List[str] = []
    class_blob = " ".join(tree.xpath('//body/@class')) + " " + " ".join(
        tree.xpath('//*[contains(@class,"ve_keyword-")]/@class'))
    for match in re.finditer(r"ve_keyword-([a-z0-9-]+)", class_blob, re.I):
        tag_values.append(match.group(1).replace("-", " "))
    keywords = first_attr(tree, [
        '//meta[@name="keywords"]/@content',
        '//meta[@http-equiv="keywords"]/@content',
    ])
    if keywords:
        for item in keywords.split(","):
            item = item.strip()
            if item and not re.search(r"\babuse\s*me\b", item, re.I):
                tag_values.append(item)
    if tag_values:
        result["tags"] = normalise_tag_list(tag_values)

    result["studio"] = {"name": "Abuse Me"}
    return result


def parse_api_post(post: Dict[str, Any], url: str = "") -> Dict[str, Any]:
    if not isinstance(post, dict):
        return {}
    title_data = post.get("title")
    title = clean_text(title_data.get("rendered") if isinstance(title_data, dict)
                       else title_data)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    link = str(post.get("link") or "").strip()
    result["urls"] = _merge_urls(link, url)
    date = _parse_date(str(post.get("date") or ""))
    if date:
        result["date"] = date
    meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
    details = clean_text(meta.get("description"))
    if not details:
        excerpt = post.get("excerpt")
        details = clean_text(excerpt.get("rendered") if isinstance(excerpt, dict)
                             else excerpt)
    if details:
        result["details"] = details
    performers: List[Dict[str, Any]] = []
    tags: List[Dict[str, Any]] = []
    embedded = post.get("_embedded") if isinstance(post.get("_embedded"), dict) else {}
    for group in embedded.get("wp:term") or []:
        for term in group if isinstance(group, list) else []:
            if not isinstance(term, dict):
                continue
            name = clean_text(term.get("name"))
            if not name:
                continue
            if term.get("taxonomy") == "post_tag":
                performer: Dict[str, Any] = {"name": name}
                if term.get("link"):
                    performer["urls"] = [str(term["link"])]
                performers.append(performer)
            elif term.get("taxonomy") == "category" and name.casefold() != "episodes":
                tags.append({"name": name})
    image = ""
    media = embedded.get("wp:featuredmedia") or []
    if isinstance(media, list) and media and isinstance(media[0], dict):
        image = str(media[0].get("source_url") or "")
    if image:
        result["image"] = absolute_url(link or BASE, image)
    if performers:
        result["performers"] = performers
    if tags:
        result["tags"] = normalise_tag_list(tags)
    result["studio"] = {"name": "Abuse Me"}
    return result


def _fetch_api_scene(url: str) -> Dict[str, Any]:
    slug = urllib.parse.unquote(
        urllib.parse.urlsplit(_normalise_url(url)).path.rstrip("/").rsplit("/", 1)[-1])
    if not slug:
        return {}
    query = urllib.parse.urlencode({"slug": slug, "_embed": "1"})
    try:
        data = get_json(BASE + "/wp-json/wp/v2/posts?" + query, site="abuseme")
    except WebError:
        return {}
    posts = data if isinstance(data, list) else []
    if not posts:
        return {}
    return parse_api_post(posts[0], url)


def fetch_scene(url: str) -> Dict[str, Any]:
    text = _normalise_url(url)
    if not is_scene_url(text):
        return {}
    try:
        markup = get_text(text, site="abuseme")
    except WebError:
        markup = ""
    scene = parse_scene(markup, text) if markup else {}
    if scene:
        return scene
    if _host(text).endswith("abuseme.net"):
        return _fetch_api_scene(text)
    return {}


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    params = urllib.parse.urlencode({
        "search": text, "per_page": max(1, min(int(limit or 20), 50)),
        "_embed": "1",
    })
    try:
        data = get_json(BASE + "/wp-json/wp/v2/posts?" + params, site="abuseme")
    except WebError:
        return []
    results: List[Dict[str, Any]] = []
    for post in data if isinstance(data, list) else []:
        if not isinstance(post, dict):
            continue
        parsed = parse_api_post(post, "")
        if not parsed or not parsed.get("urls"):
            continue
        card = {"title": parsed["title"], "urls": parsed["urls"]}
        for key in ("date", "image"):
            if parsed.get(key):
                card[key] = parsed[key]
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
