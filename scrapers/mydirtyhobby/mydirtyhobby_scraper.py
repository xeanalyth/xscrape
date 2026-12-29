#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for MyDirtyHobby."""

from __future__ import annotations

import datetime as dt
import json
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
from xscrape_common.names import normalise_performer_name
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_json,
    get_text, parse_html,
)

BASE = "https://www.mydirtyhobby.com"
SITE_HOSTS = {"mydirtyhobby.com", "www.mydirtyhobby.com",
              "mydirtyhobby.de", "www.mydirtyhobby.de",
              "de.mydirtyhobby.com", "fr.mydirtyhobby.com",
              "es.mydirtyhobby.com", "it.mydirtyhobby.com"}
COOKIE_HEADERS = {"Cookie": "AGEGATEPASSED=1"}
VIDEO_PATH_RE = re.compile(
    r"^/profil/(?P<uid>\d+)-(?P<nick>[^/]+)/videos/(?P<vid>\d+)-[^/?#]+/?$",
    re.I)
PROFILE_PATH_RE = re.compile(
    r"^/profil/(?P<uid>\d+)-(?P<nick>[^/]+)(?:/[^/]*)?/?$", re.I)


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    return bool(VIDEO_PATH_RE.match(urllib.parse.urlsplit(url).path))


def _uncensor_german(value: str) -> str:
    patterns = [
        (r"fi\*\*", "fick"), (r"pi\*\*", "piss"), (r"pu\*\*y", "pussy"),
        (r"lec\*", "leck"), (r"ti\*ten", "titten"),
        (r"schwä\*\*e", "schwänze"), (r"schw\*\*z", "schwanz"),
        (r"fo\*\*e", "fotze"), (r"ars\*\*", "arsch"),
        (r"musc\*\*", "muschi"), (r"w\*x", "wix"), (r"dil\*o", "dildo"),
        (r"ana\*", "anal"), (r"bl\*wjob", "blowjob"),
        (r"hard\*\*re", "hardcore"), (r"gangba\*g", "gangbang"),
        (r"s\*x", "sex"), (r"p\*rn", "porn"), (r"fu\*k", "fuck"),
        (r"ora\*", "oral"), (r"per\*\*\*se", "perverse"),
    ]
    result = str(value or "")
    for pattern, replacement in patterns:
        def repl(match, replacement=replacement):
            text = match.group(0)
            if text == text.upper() and text != text.lower():
                return replacement.upper()
            if text and text[0].isupper():
                return replacement[0].upper() + replacement[1:]
            return replacement
        result = re.sub(pattern, repl, result, flags=re.I)
    return result


def _profile_json(markup: str) -> Dict[str, Any]:
    marker = 'ReactViews.render(ReactViews.ActiveViews.ProfileVideo,"profile_page",'
    idx = markup.find(marker)
    if idx < 0:
        # fallback regex for the older profile_page script payload
        return {}
    try:
        data, _ = json.JSONDecoder().raw_decode(markup[idx + len(marker):])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    data = _profile_json(markup)
    content = data.get("content") if isinstance(data, dict) else {}
    content = content if isinstance(content, dict) else {}
    title = ""
    title_node = content.get("title")
    if isinstance(title_node, dict):
        title = clean_text(title_node.get("text"))
    if not title:
        title = first_attr(tree, ['//meta[@name="og:title"]/@content'])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    path = urllib.parse.urlsplit(url or "").path
    match = VIDEO_PATH_RE.match(path)
    profile_match = PROFILE_PATH_RE.match(path)
    uid = match.group("uid") if match else (
        profile_match.group("uid") if profile_match else "")
    vid = match.group("vid") if match else str(
        content.get("contentId") or "")
    nick = match.group("nick") if match else (
        profile_match.group("nick") if profile_match else "")
    canonical = url or ""
    if tree is not None:
        canonical = first_attr(tree, [
            '//link[@rel="canonical"]/@href',
            '//meta[@property="og:url"]/@content',
        ]) or url
    if canonical:
        result["urls"] = [canonical]
    date_text = ""
    subtitle = content.get("subtitle")
    if isinstance(subtitle, dict):
        date_text = clean_text(subtitle.get("text"))
    if date_text:
        for fmt in ("%d %b %Y", "%d %B %Y", "%d %b. %Y"):
            try:
                result["date"] = dt.datetime.strptime(
                    date_text, fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                continue
    details = clean_text(content.get("description"))
    if not details:
        details = first_attr(tree, ['//meta[@name="og:description"]/@content'])
    if details:
        result["details"] = details
    tags: List[str] = []
    categories = content.get("categories")
    if isinstance(categories, dict):
        for item in categories.get("items") or []:
            if isinstance(item, dict) and item.get("text"):
                tags.append(_uncensor_german(str(item["text"])))
    if tags:
        result["tags"] = normalise_tag_list(tags)
    performer_name = nick
    profile_text = re.search(
        r'window\.profile=\{nick:"([^"]*)"', markup)
    if profile_text:
        performer_name = profile_text.group(1)
    if performer_name:
        name = " ".join(word.capitalize() for word in
                        normalise_performer_name(performer_name).split())
        result["performers"] = [{"name": name}]
        result["studio"] = {"name": name}
    image = first_attr(tree, [
        '//meta[@name="og:image"]/@content',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        result["image"] = re.sub(r"_big\.", "_orig.", image)
    if vid:
        result["code"] = vid
    if match:
        thumb = content.get("videoNotPurchased", {})
        if isinstance(thumb, dict):
            duration = (((thumb.get("overlay") or {}).get("bottomRight") or {}).get("text"))
            if duration and re.match(r"^\d{1,2}:\d{2}(?::\d{2})?$", str(duration)):
                parts = [int(p) for p in str(duration).split(":")]
                seconds = 0
                for part in parts:
                    seconds = seconds * 60 + part
                result["duration"] = seconds
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="mydirtyhobby", headers=COOKIE_HEADERS)
    except WebError:
        return {}
    return parse_scene(markup, url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    try:
        data = get_json(
            BASE + "/content/api/v2/global-search/all",
            site="mydirtyhobby", headers=COOKIE_HEADERS,
            data=urllib.parse.urlencode({"query": text, "page": "1"}))
    except WebError:
        return []
    items = (((data or {}).get("videos") or {}).get("items") or [])
    results: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        uid = item.get("u_id")
        vid = item.get("uv_id")
        nick = str(item.get("nick") or "").strip()
        title = clean_text(item.get("title"))
        if not uid or not vid or not nick or not title:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
        slug = slug or "video"
        url = f"{BASE}/profil/{uid}-{nick}/videos/{vid}-{slug}"
        card: Dict[str, Any] = {"title": title, "urls": [url]}
        thumbnail = str(item.get("thumbnail") or "").strip()
        if thumbnail:
            card["image"] = thumbnail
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
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
