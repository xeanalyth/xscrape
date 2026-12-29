#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the Family Therapy XXX WordPress network."""

from __future__ import annotations

import html
import json
import os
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
from xscrape_common.web import WebError, get_json

SITE_HOSTS = (
    "analtherapyxxx.com",
    "familytherapyxxx.com",
    "momcomesfirst.com",
    "perfectgirlfriend.com",
)
STUDIO_NAMES = {
    "analtherapyxxx.com": "Anal Therapy XXX",
    "familytherapyxxx.com": "Family Therapy XXX",
    "momcomesfirst.com": "Mom Comes First",
    "perfectgirlfriend.com": "Perfect Girlfriend",
}
POST_FIELDS = "title,content,date,link,_links,_embedded"


def site_host(url: str) -> Optional[str]:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    if host in SITE_HOSTS or host.endswith(".familytherapyxxx.com"):
        return host if host in SITE_HOSTS else "familytherapyxxx.com"
    return host if host in SITE_HOSTS else None


def is_site_url(url: str) -> bool:
    return site_host(url) is not None


def scene_slug(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return parts.path.strip("/").split("/")[0] if parts.path.strip("/") else ""


def api_url(host: str, slug: Optional[str] = None,
            search: Optional[str] = None) -> str:
    base = f"https://{host}/wp-json/wp/v2/posts"
    if slug:
        query = urllib.parse.urlencode(
            {"_embed": "1", "_fields": POST_FIELDS, "slug": slug})
    else:
        query = urllib.parse.urlencode(
            {"_embed": "1", "_fields": POST_FIELDS, "search": search or "",
             "per_page": "10"})
    return f"{base}?{query}"


def _decode_entities(value: Any) -> str:
    text = html.unescape(str(value or ""))
    named = {
        "\u2018": "‘", "\u2019": "’", "\u201c": "“", "\u201d": "”",
        "\u2013": "–", "\u2014": "—", "\u2026": "…", "\u00a0": " ",
    }
    for key, replacement in named.items():
        text = text.replace(key, replacement)
    return text


def _strip_tags(value: Any) -> str:
    return re.sub(r"<[^>]+>", "", str(value or ""))


def clean_title(value: Any) -> str:
    text = _decode_entities(_strip_tags(value))
    return " ".join(text.split())


def clean_details(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<span[^>]*kgvid_title[^>]*>[^<]*</span>", "", text,
                  flags=re.I | re.S)
    text = re.sub(r"(?i)</p>|<br\s*/?>", "\n", text)
    text = _decode_entities(_strip_tags(text))
    text = re.sub(r"\*+[^*]*\*+", "", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    result: List[str] = []
    for line in lines:
        if not line:
            result.append("")
        else:
            result.append(line)
    return "\n".join(result).strip()


def parse_performers(content: str) -> List[Dict[str, str]]:
    raw = str(content or "")
    match = re.search(
        r"(?is)^.*\*+ *(?:[^*<>]*?sta[r]+ing)? *:? *([^*<>]+?) *\*+.*$",
        raw)
    if not match:
        return []
    value = _decode_entities(match.group(1))
    value = re.sub(r"\s*(?:&|,)\s*", " & ", value)
    value = re.sub(r" *& *[^A-Z\s][^&]*", "", value)
    value = value.strip(" &")
    if not value:
        return []
    performers: List[Dict[str, str]] = []
    seen = set()
    for name in re.split(r"\s+&\s+", value):
        name = " ".join(name.split()).strip(" &")
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performers.append({"name": name})
    return performers


def parse_scene(item: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(item, dict):
        return {}
    title = clean_title((item.get("title") or {}).get("rendered"))
    content = str((item.get("content") or {}).get("rendered") or "")
    link = str(item.get("link") or "").strip()
    if not title and not link:
        return {}
    urls = [link] if link else []
    result: Dict[str, Any] = {"title": title, "urls": urls}
    date = str(item.get("date") or "").strip()
    if date:
        match = re.match(r"(\d{4}-\d{2}-\d{2})", date)
        if match:
            result["date"] = match.group(1)
    details = clean_details(content)
    if details:
        result["details"] = details
    performers = parse_performers(content)
    if performers:
        result["performers"] = performers
    embedded = item.get("_embedded") or {}
    tags: List[Dict[str, Any]] = []
    for group in embedded.get("wp:term") or []:
        if isinstance(group, dict):
            group = [group]
        for term in group or []:
            if isinstance(term, dict) and term.get("name"):
                tags.append({"name": _decode_entities(term["name"])})
    if tags:
        result["tags"] = normalise_tag_list(tags)
    media = embedded.get("wp:featuredmedia") or []
    if isinstance(media, list) and media and isinstance(media[0], dict):
        image = str(media[0].get("source_url") or "").strip()
        if not image:
            media_details = media[0].get("media_details") or {}
            image = str(media_details.get("source_url") or "").strip()
        if image:
            result["image"] = image
    host = site_host(link or "")
    if host:
        result["studio"] = {"name": STUDIO_NAMES.get(host, host)}
    return result


def fetch_scene_by_url(url: str) -> Dict[str, Any]:
    host = site_host(url)
    if not host:
        return {}
    slug = scene_slug(url)
    if not slug:
        return {}
    try:
        data = get_json(api_url(host, slug=slug), site="familytherapyxxx")
    except WebError:
        return {}
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        return {}
    result = parse_scene(data[0])
    if result and not result.get("urls"):
        result["urls"] = [url]
    return result


def search_scenes(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for host in SITE_HOSTS:
        try:
            data = get_json(api_url(host, search=text),
                            site="familytherapyxxx")
        except WebError:
            continue
        if not isinstance(data, list):
            continue
        for item in data:
            scene = parse_scene(item)
            if not scene:
                continue
            url = (scene.get("urls") or [""])[0]
            if not url or url in seen:
                continue
            seen.add(url)
            results.append(scene)
            if len(results) >= limit:
                return results
    return results


def _urls_from_payload(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            urls.append(value.strip())
        elif isinstance(value, list):
            urls.extend(str(v).strip() for v in value if str(v).strip())
    return urls


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls_from_payload(payload):
        if is_site_url(url):
            scene = fetch_scene_by_url(url)
            if scene:
                return scene
    query = str(payload.get("title") or payload.get("name") or "").strip()
    if query:
        results = search_scenes(query)
        best = pick_best(results, query)
        if best:
            return best
        if results:
            return results[0]
    return {}


def scene_by_name(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    query = str(payload.get("name") or payload.get("title") or "").strip()
    return search_scenes(query)


def _index_file():
    entries = []
    for host in SITE_HOSTS:
        try:
            data = get_json(api_url(host, search=""), site="familytherapyxxx")
        except WebError:
            continue
        for item in data or []:
            scene = parse_scene(item)
            if scene.get("urls"):
                entries.append({"url": scene["urls"][0],
                                "title": scene.get("title", "")})
    return entries


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    _index_result = run_index_cli(arguments, __file__)
    if _index_result is not None:
        return _index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene_by_url(
            str(p.get("url") or "")),
        "sceneByName": scene_by_name,
        "sceneByFragment": scene_from_fragment,
        "sceneByQueryFragment": scene_from_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result,
                         search_actions=("sceneByName",), argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
