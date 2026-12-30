#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Aussie Fellatio Queens (ModelCentro site)."""

from __future__ import annotations

import datetime as dt
import html as _html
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
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_json,
    get_text, parse_html,
)

BASE = "https://aussiefellatioqueens.com"
SITE_HOSTS = {
    "aussiefellatioqueens.com", "www.aussiefellatioqueens.com",
    "aussiefellatioqueens.com",
}
API_URL = BASE + "/api.php"
STUDIO_NAME = "Aussie Fellatio Queens"
SCENE_FIELDS = [
    "id", "title", "description", "length", "rating", "format",
    "sites.publishDate", "tags.alias",
]
ALIAS_STRIP_RE = re.compile(
    r"['\"\\;,~`:№;!@#$%^&*\[\]\.\{\}\+\(\)<>\?\|/]")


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
    return bool(re.match(r"^/scene/\d+(?:[-/]|$)", path))


def _scene_id_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(_normalise(url)).path or ""
    match = re.match(r"^/scene/(\d+)(?:[-/]|$)", path)
    return match.group(1) if match else ""


def _navigator_alias(title: str) -> str:
    text = ALIAS_STRIP_RE.sub("", str(title or ""))
    text = re.sub(r"^[_\s]+|[_\s]+$", "", text)
    text = re.sub(r"[-_\s]+", "-", text)
    return text.lower()


def _canonical_scene_url(scene_id: Any, title: str) -> str:
    if not scene_id:
        return ""
    base = f"{BASE}/scene/{scene_id}"
    slug = _navigator_alias(title)
    return f"{base}/{slug}" if slug else base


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
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    match = re.search(
        r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if match:
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    f"{match.group(1)} {match.group(2)} {match.group(3)}",
                    fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return ""


def _display_model_name(alias: str) -> str:
    value = re.sub(r"^model\s*-\s*", "", str(alias or ""), flags=re.I)
    value = clean_text(value)
    if not value:
        return ""
    if value != value.lower() and value != value.upper():
        return value
    return " ".join(part[:1].upper() + part[1:] for part in value.split())


def parse_scene_item(item: Dict[str, Any], url: str = "") -> Dict[str, Any]:
    if not isinstance(item, dict):
        return {}
    title = clean_text(item.get("title"))
    if not title:
        return {}
    scene_id = item.get("id")
    result: Dict[str, Any] = {"title": title}
    source = _normalise(url)
    canonical = _canonical_scene_url(scene_id, title)
    urls = _merge_urls(canonical, source)
    if urls:
        result["urls"] = urls

    sites = item.get("sites")
    date = ""
    if isinstance(sites, dict):
        collection = sites.get("collection")
        if isinstance(collection, dict):
            for entry in collection.values():
                if isinstance(entry, dict) and entry.get("publishDate"):
                    date = _parse_date(str(entry["publishDate"]))
                    if date:
                        break
    if date:
        result["date"] = date

    details = clean_text(item.get("description"))
    if details:
        result["details"] = details

    length = item.get("length")
    if isinstance(length, (int, float)) and not isinstance(length, bool):
        if int(length) > 0:
            result["duration"] = int(length)
    elif isinstance(length, str) and length.strip().isdigit():
        if int(length.strip()) > 0:
            result["duration"] = int(length.strip())

    tags = item.get("tags")
    tag_names: List[str] = []
    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    if isinstance(tags, dict):
        collection = tags.get("collection")
        values = (collection.values() if isinstance(collection, dict)
                  else collection if isinstance(collection, list) else [])
        for tag in values:
            if not isinstance(tag, dict):
                continue
            alias = clean_text(tag.get("alias") or tag.get("name"))
            if not alias:
                continue
            if re.match(r"^model\s*-\s*", alias, re.I):
                name = _display_model_name(alias)
                if name and name.casefold() not in seen_performers:
                    seen_performers.add(name.casefold())
                    performers.append({"name": name})
            else:
                tag_names.append(alias)
    if tag_names:
        result["tags"] = normalise_tag_list(tag_names)
    if performers:
        result["performers"] = performers
    result["studio"] = {"name": STUDIO_NAME}
    return result


def parse_api_response(data: Any, url: str = "",
                       scene_id: str = "") -> Dict[str, Any]:
    if not isinstance(data, dict) or not data.get("status"):
        return {}
    response = data.get("response")
    if not isinstance(response, dict):
        return {}
    collection = response.get("collection")
    if not isinstance(collection, list):
        return {}
    chosen = None
    if scene_id:
        for item in collection:
            if isinstance(item, dict) and str(item.get("id")) == str(scene_id):
                chosen = item
                break
    if chosen is None and collection and isinstance(collection[0], dict):
        chosen = collection[0]
    if chosen is None:
        return {}
    return parse_scene_item(chosen, url)


def parse_scene_html(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, ['//h2[contains(@class,"video-title")]//span[2]'])
    if not title:
        raw_title = first_text(tree, ['//title'])
        title = re.sub(
            r"\s*-\s*Sex Movies Featuring.*$", "", raw_title, flags=re.I).strip()
    if not title:
        return {}
    result: Dict[str, Any] = {"title": _html.unescape(title)}
    source = _normalise(url)
    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ])
    if not canonical and source:
        canonical = _canonical_scene_url(
            _scene_id_from_url(source), title)
    urls = _merge_urls(canonical, source)
    if urls:
        result["urls"] = urls
    details = first_text(tree, [
        "//h3[contains(@class,'text-video-desc') and "
        "not(contains(@class,'short-desc'))]/span",
    ])
    if details:
        result["details"] = details
    tags = [
        clean_text(node.text_content())
        for node in tree.xpath(
            "//div[contains(@class,'tags') and contains(@class,'content-info')]"
            "/h4/span/a/span")
    ]
    if tags:
        result["tags"] = normalise_tag_list(tags)
    performers = [
        clean_text(node.text_content())
        for node in tree.xpath(
            "//span[contains(@class,'models')]//a//span | "
            "//span/span/a/span")
    ]
    performers = [name for name in performers if name]
    if performers:
        result["performers"] = [{"name": name} for name in performers]
    result["studio"] = {"name": STUDIO_NAME}
    return result


def parse_scene(markup: Any, url: str = "") -> Dict[str, Any]:
    if isinstance(markup, dict):
        if "status" in markup and isinstance(markup.get("response"), dict):
            return parse_api_response(markup, url)
        return parse_scene_item(markup, url)
    text = str(markup or "")
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict):
            if "status" in data and isinstance(data.get("response"), dict):
                return parse_api_response(data, url)
            if "title" in data:
                return parse_scene_item(data, url)
    return parse_scene_html(text, url)


def _fetch_scene_via_api(scene_id: str, url: str) -> Dict[str, Any]:
    params = {
        "class": "Content",
        "filter": {"id": {"fields": ["id"], "values": [[int(scene_id)]]}},
        "fields": SCENE_FIELDS,
        "limit": 1,
        "offset": 0,
        "sorting": {},
        "metaFields": {},
    }
    query = urllib.parse.urlencode([
        ("_method", "content.load"),
        ("params", json.dumps(params)),
        ("transitParameters[preset]", "videos"),
    ])
    try:
        data = get_json(API_URL + "?" + query, site="aussiefelatioqueens")
    except WebError:
        return {}
    return parse_api_response(data, url, scene_id)


def fetch_scene(url: str) -> Dict[str, Any]:
    text = _normalise(url)
    if not is_scene_url(text):
        return {}
    scene_id = _scene_id_from_url(text)
    if not scene_id:
        return {}
    scene = _fetch_scene_via_api(scene_id, text)
    if scene:
        return scene
    try:
        markup = get_text(text, site="aussiefelatioqueens")
    except WebError:
        return {}
    return parse_scene_html(markup, text)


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
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
