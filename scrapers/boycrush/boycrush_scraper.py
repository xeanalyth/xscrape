#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the BoyCrush Network tour pages."""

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
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://tour.boycrush.com"
SITE_HOSTS = ("boycrush.com",)
SCENE_PATH_RE = re.compile(
    r"^/boy-crush-watch-gay-movies/[^/]+/[^/]+/?$", re.I)
STUDIO_BY_PREFIX = {
    "bc": "BoyCrush",
    "bt": "BareTwinks",
    "hmt": "HomeMadeTwinks",
    "tast": "TastyTwink",
    "bf": "BoyFeast",
}
TRACKING_PARAMS = {"nats", "ref", "referrer", "utm_source", "utm_medium",
                   "utm_campaign", "utm_term", "utm_content"}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _canonical_url(url: str) -> str:
    text = _normalise(url)
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(
            parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS
    ]
    return urllib.parse.urlunsplit((
        parts.scheme, parts.netloc, parts.path,
        urllib.parse.urlencode(query), ""))


def is_site_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    return bool(SCENE_PATH_RE.match(path))


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    head_title = first_text(tree, ['//title'])
    match = re.search(r"showing\s+(.*?)\s+featuring", head_title, re.I)
    title = clean_text(match.group(1)) if match else ""
    if not title:
        heading = first_text(tree, ['//h2[contains(@class,"fsize16")]'])
        title_match = re.match(r"^.+?\s+-\s+(.+)$", heading)
        title = clean_text(title_match.group(1)) if title_match else heading
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    source_url = _normalise(url)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if canonical or source_url:
        canonical = _canonical_url(
            absolute_url(source_url or BASE, canonical or source_url))
        result["urls"] = [canonical]

    date_text = first_text(tree, ['//h2[contains(@class,"fsize16")]'])
    date_match = re.match(r"^(.+?)\s+-\s+.+$", date_text)
    date = _parse_date(date_match.group(1) if date_match else date_text)
    if date:
        result["date"] = date

    details = first_text(tree, [
        '//div[contains(@class,"diary-descr")]',
    ])
    if details:
        result["details"] = details

    image = first_attr(tree, [
        '//div[contains(@class,"flv-player-holder")]//video/@poster',
        '//div[contains(@class,"flv-player-holder") and not(.//video)]'
        '//img/@src',
        '//div[contains(@class,"flv-player-holder")]//img/@src',
        '//meta[@property="og:image"]/@content',
    ])
    if image:
        image = absolute_url(source_url or BASE, image)
        result["image"] = image
        code_match = re.search(r"/largethumbs/([^_]+)_", image)
        if code_match:
            result["code"] = code_match.group(1)
        studio_match = re.search(r"/largethumbs/([a-z]+)", image, re.I)
        if studio_match:
            studio = STUDIO_BY_PREFIX.get(studio_match.group(1).lower())
            if studio:
                result["studio"] = {"name": studio}
    if "studio" not in result:
        host = (urllib.parse.urlsplit(source_url or BASE).hostname or "").lower()
        if "boycrush" in host:
            result["studio"] = {"name": "BoyCrush"}

    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//div[contains(@class,"models-name")]//h2//a'):
        name = clean_text(anchor.text_content())
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [_canonical_url(
                absolute_url(source_url or BASE, href))]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    tags = normalise_tag_list([
        clean_text(anchor.text_content())
        for anchor in tree.xpath(
            '//div[contains(@class,"models-name")]//h4//a')
        if clean_text(anchor.text_content())
    ])
    if tags:
        result["tags"] = tags
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="boycrush")
    except WebError:
        return {}
    return parse_scene(markup, url)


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
    return {}


def _stash_result(value: Any) -> Any:
    result = _normalise_stash_result(value)
    if isinstance(result, dict) and isinstance(result.get("tags"), list):
        result["tags"] = normalise_tag_list(result["tags"])
    return result


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
