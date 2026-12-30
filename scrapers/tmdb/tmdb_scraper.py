#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for TheMovieDB public movie pages."""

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
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.themoviedb.org"
SITE = "tmdb"
HEADERS = {
    "User-Agent": "stash-scraper/1.0.0",
    "Accept-Language": "en-US,en;q=0.9",
}
# Ask TMDB for English/US metadata and include adult titles.
PREFERENCES = (
    "%7B%22adult%22%3Atrue%2C%22i18n_fallback_language%22%3A%22en-US%22%2C"
    "%22locale%22%3A%22en-US%22%2C%22country_code%22%3A%22US%22%2C"
    "%22timezone%22%3A%22America%2FPacific%22%7D"
)
COOKIES = {"preferences": PREFERENCES}
SITE_HOSTS = {"themoviedb.org", "www.themoviedb.org"}
CONTENT_PATH_RE = re.compile(r"^/(?:movie|tv)/\d+(?:-|/|$)")
ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?"
    r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$")


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_tmdb_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host in SITE_HOSTS


def _content_url(url: str, fallback: str = "") -> str:
    text = _normalise(url)
    if not is_tmdb_url(text):
        return ""
    parts = urllib.parse.urlsplit(text)
    if not CONTENT_PATH_RE.match(parts.path or ""):
        return ""
    return urllib.parse.urlunsplit(("https", "www.themoviedb.org",
                                    parts.path.rstrip("/"), "", ""))


def _parse_date_text(value: Any) -> str:
    text = clean_text(value)
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    if not text:
        return ""
    for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _iso_date(value: Any) -> str:
    match = re.search(r"(\d{4}-\d{2}-\d{2})", str(value or ""))
    return match.group(1) if match else ""


def _duration_seconds(value: Any) -> Optional[int]:
    text = clean_text(value)
    if not text:
        return None
    iso = ISO_DURATION_RE.match(text.replace(" ", ""))
    if iso:
        days = int(iso.group("days") or 0)
        hours = int(iso.group("hours") or 0)
        minutes = int(iso.group("minutes") or 0)
        seconds = int(iso.group("seconds") or 0)
        total = days * 86400 + hours * 3600 + minutes * 60 + seconds
        return total or None
    clock = re.search(
        r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?", text, re.I)
    if clock and any(clock.groups()):
        hours = int(clock.group(1) or 0)
        minutes = int(clock.group(2) or 0)
        seconds = int(clock.group(3) or 0)
        total = hours * 3600 + minutes * 60 + seconds
        return total or None
    if re.fullmatch(r"\d+:\d+(?::\d+)?", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    return None


def _json_ld_movie(tree: Any) -> Dict[str, Any]:
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()') \
            if tree is not None else []:
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        queue = data if isinstance(data, list) else [data]
        while queue:
            item = queue.pop(0)
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                queue.extend(item["@graph"])
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(value) in ("Movie", "TVMovie", "TVSeries")
                   for value in kinds):
                return item
    return {}


def _ld_names(value: Any) -> List[str]:
    items = value if isinstance(value, list) else [value]
    names: List[str] = []
    for item in items:
        if isinstance(item, dict):
            name = clean_text(item.get("name"))
        else:
            name = clean_text(item)
        if name and name not in names:
            names.append(name)
    return names


def _upgrade_image(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    text = re.sub(r"(?<![A-Za-z0-9])w300(?=[_/])", "w600", text)
    text = re.sub(r"(?<![A-Za-z0-9])h450(?=[_/])", "h900", text)
    return text


def _title(tree: Any, movie: Dict[str, Any]) -> str:
    title = first_text(tree, [
        "(//h2/a)[1]",
        "//div[contains(@class,'title')]//h1",
        "//div[contains(@class,'header')]//h1",
    ])
    if title:
        return title
    meta = first_attr(tree, ['//meta[@property="og:title"]/@content'])
    if meta:
        return meta
    ld_name = clean_text(movie.get("name"))
    if ld_name:
        return ld_name
    raw_title = first_text(tree, ["//title"])
    raw_title = re.sub(r"\s*[—-]\s*The Movie Database.*$", "", raw_title)
    return re.sub(r"\s*\(\d{4}\)\s*$", "", raw_title).strip()


def _image(tree: Any, movie: Dict[str, Any]) -> str:
    image = first_attr(tree, [
        "(//img[contains(@class,'poster')]/@src)[1]",
        "//div[contains(@class,'poster')]//img/@src",
        '//meta[@property="og:image"]/@content',
    ])
    if not image:
        image = clean_text(movie.get("image"))
    return _upgrade_image(absolute_url(BASE, image)) if image else ""


def _details(tree: Any, movie: Dict[str, Any]) -> str:
    return first_text(tree, [
        "//div[@class='header_info']/div[@class='overview']/p",
        "//div[contains(@class,'overview')]//p",
    ]) or clean_text(movie.get("description"))


def _directors(tree: Any, movie: Dict[str, Any]) -> str:
    names: List[str] = []
    for node in tree.xpath(
            "//ol[contains(@class,'people')]/li[contains(@class,'profile')]"
            "[p[contains(@class,'character') and contains(.,'Director')]]"
            "/p[1]/a") if tree is not None else []:
        name = clean_text(node.text_content())
        if name and name not in names:
            names.append(name)
    if not names:
        names = _ld_names(movie.get("director"))
    return ", ".join(names)


def _cast(tree: Any, movie: Dict[str, Any]) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for card in tree.xpath(
            "//ol[contains(@class,'people') and contains(@class,'scroller')]"
            "/li[contains(@class,'card')]") if tree is not None else []:
        name = clean_text((card.xpath("./p[1]") or [None])[0]
                          .text_content() if card.xpath("./p[1]") else "")
        if not name:
            image = card.xpath(".//img/@alt")
            name = clean_text(image[0] if image else "")
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = card.xpath(".//a/@href")
        if href:
            url = absolute_url(BASE, href[0])
            if url:
                performer["urls"] = [url]
        performers.append(performer)
    if performers:
        return performers
    for item in movie.get("actor") or []:
        if not isinstance(item, dict):
            continue
        name = clean_text(item.get("name"))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer = {"name": name}
        if item.get("url"):
            performer["urls"] = [absolute_url(BASE, item.get("url"))]
        performers.append(performer)
    return performers


def _studio(tree: Any, movie: Dict[str, Any]) -> Dict[str, Any]:
    name = first_text(tree, [
        "//a[@label='Studio']",
        "//a[contains(@href,'/company/')]",
    ])
    if not name:
        names = _ld_names(movie.get("productionCompany"))
        name = names[0] if names else ""
    return {"name": name} if name else {}


def _urls(tree: Any, url: str) -> List[str]:
    candidates = [
        first_attr(tree, ['//link[@rel="canonical"]/@href']),
        first_attr(tree, ['//meta[@property="og:url"]/@content']),
        url,
    ]
    for candidate in candidates:
        content = _content_url(candidate)
        if content:
            return [content]
    if is_tmdb_url(url):
        return [_normalise(url)]
    return []


def _parse_common(tree: Any, url: str) -> Dict[str, Any]:
    if tree is None:
        return {}
    movie = _json_ld_movie(tree)
    title = _title(tree, movie)
    if not title:
        return {}
    date_text = first_text(tree, ["//span[contains(@class,'release')]"])
    date = (_parse_date_text(date_text)
            or _iso_date(first_attr(tree, [
                '//meta[@property="video:release_date"]/@content'])))
    if not date:
        date = _iso_date(movie.get("datePublished"))
    runtime_text = first_text(tree, ["//span[contains(@class,'runtime')]"])
    duration = _duration_seconds(runtime_text) \
        or _duration_seconds(movie.get("duration"))
    return {
        "title": title,
        "date": date,
        "details": _details(tree, movie),
        "director": _directors(tree, movie),
        "image": _image(tree, movie),
        "studio": _studio(tree, movie),
        "performers": _cast(tree, movie),
        "urls": _urls(tree, url),
        "duration": duration,
    }


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    data = _parse_common(tree, url)
    if not data:
        return {}
    result: Dict[str, Any] = {"title": data["title"]}
    for key in ("date", "details", "director", "image", "duration"):
        if data.get(key):
            result[key] = data[key]
    if data.get("studio"):
        result["studio"] = data["studio"]
    if data.get("performers"):
        result["performers"] = data["performers"]
    if data.get("urls"):
        result["urls"] = data["urls"]
    return result


def parse_group(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    data = _parse_common(tree, url)
    if not data:
        return {}
    result: Dict[str, Any] = {"name": data["title"]}
    if data.get("date"):
        result["date"] = data["date"]
    if data.get("details"):
        result["synopsis"] = data["details"]
    if data.get("director"):
        result["director"] = data["director"]
    if data.get("duration"):
        result["duration"] = str(data["duration"])
    if data.get("image"):
        result["front_image"] = data["image"]
    if data.get("studio"):
        result["studio"] = data["studio"]
    if data.get("urls"):
        result["urls"] = data["urls"]
    return result


def _fetch(url: str) -> str:
    return get_text(url, site=SITE, headers=HEADERS, cookies=COOKIES)


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_tmdb_url(url):
        return {}
    try:
        markup = _fetch(_normalise(url))
    except WebError:
        return {}
    return parse_scene(markup, url)


def fetch_group(url: str) -> Dict[str, Any]:
    if not is_tmdb_url(url):
        return {}
    try:
        markup = _fetch(_normalise(url))
    except WebError:
        return {}
    return parse_group(markup, url)


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    cards = tree.xpath("//div[contains(@class,'comp:media-card')]")
    if not cards:
        cards = tree.xpath(
            "//div[contains(@class,'card') and .//a[contains(@href,'/movie/')]]")
    for card in cards:
        href = ""
        for value in card.xpath(
                ".//a[contains(@href,'/movie/') or contains(@href,'/tv/')]"
                "/@href"):
            if CONTENT_PATH_RE.match(urllib.parse.urlsplit(
                    absolute_url(BASE, value)).path or ""):
                href = value
                break
        if not href:
            continue
        url = _content_url(absolute_url(BASE, href))
        if not url or url in seen:
            continue
        title = ""
        for anchor in card.xpath(
                ".//a[contains(@href,'/movie/') or contains(@href,'/tv/')]"):
            text = clean_text(anchor.text_content())
            if text:
                title = text
                break
        if not title:
            title = first_attr(card, [".//img/@alt"])
        if not title:
            continue
        seen.add(url)
        item: Dict[str, Any] = {"title": title, "urls": [url]}
        date = _parse_date_text(first_text(card, [
            ".//span[contains(@class,'release_date')]",
        ]))
        if date:
            item["date"] = date
        image = first_attr(card, [
            ".//img[contains(@class,'poster')]/@src",
            ".//img/@src",
        ])
        if image:
            item["image"] = absolute_url(BASE, image)
        results.append(item)
    return results


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/search?" + urllib.parse.urlencode({"query": text})
    try:
        markup = _fetch(url)
    except WebError:
        return []
    return parse_search_results(markup)[:max(1, limit)]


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
        if is_tmdb_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    results = search_scenes(query)
    best = pick_best(results, query)
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best if best.get("title") else {}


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
