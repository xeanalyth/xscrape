#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Assylum BDSM sessions."""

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_text,
    parse_html,
)

BASE = "https://www.assylum.com"
SESSION_RE = re.compile(r"^/session/[^/]+/(?:.*/)?(?P<id>\d+)/?$", re.I)


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    return host in ("assylum.com", "www.assylum.com")


def is_scene_url(url: str) -> bool:
    return bool(is_site_url(url) and "/session/" in
                urllib.parse.urlsplit(url).path.lower())


def _performers_from_text(value: str) -> List[Dict[str, Any]]:
    text = str(value or "")
    text = re.sub(r"(?i)^.*?referer:\s*'[^']*/session/([^/']*)/.*$", r"\1",
                  text, flags=re.S)
    text = re.sub(
        r"(?i)^(?:behind-the-scenes?(?:-discussion)?|directors-cut)$"
        r"|^.*-BTS-with-|-Uncensored$|-aka-.*$", "", text).strip()
    text = re.sub(r"(?i)-(?:and|vs|with)-", ",", text)
    text = re.sub(r"[-_]", " ", text)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for name in text.split(","):
        name = " ".join(name.split()).strip(" /'")
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performers.append({"name": name})
    return performers


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        '//h3[contains(concat(" ", normalize-space(@class), " "), " mas_title ")]',
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if url:
        result["urls"] = [url]
    details = first_text(tree, [
        '//div[contains(@class,"description")]//p[contains(@class,"mas_longdescription")]',
        '//div[contains(@class,"description")]',
    ])
    if details:
        result["details"] = details
    date_text = first_text(tree, [
        '//div[contains(@class,"lch")]/span[contains(@class,"lc_info")]',
    ])
    date_match = re.search(r"([A-Z][a-z]+ \d{1,2}, \d{4})", date_text)
    if date_match:
        try:
            result["date"] = dt.datetime.strptime(
                date_match.group(1), "%B %d, %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass
    image = ""
    markup_match = re.search(r"splash:\s*'([^']+\.jpg)'", markup)
    if markup_match:
        image = markup_match.group(1)
    if not image:
        image = first_attr(tree, [
            '//div[contains(@class,"jwpContainer")]//script[contains(.,"splash:")]/text()',
        ])
        if image:
            text_match = re.search(r"splash:\s*'([^']+\.jpg)'", image)
            image = text_match.group(1) if text_match else ""
    if image:
        result["image"] = absolute_url(BASE, image)
    result["studio"] = {"name": "Assylum"}
    tag_text = first_text(tree, [
        '//div[@id="caseContainer"]/div/p[contains(@class,"tags")]',
    ])
    if tag_text:
        tag_text = re.sub(r"^\s*Tags:\s*", "", tag_text, flags=re.I)
        parts = [part.strip() for part in tag_text.split(",") if part.strip()]
        if parts:
            result["tags"] = normalise_tag_list(parts)
    referer = re.search(r"referer:\s*'([^']+)'", markup)
    if referer:
        performers = _performers_from_text("referer: '" + referer.group(1) + "'")
        if not performers:
            match = re.search(r"/session/([^/]+)/", urllib.parse.urlsplit(
                referer.group(1)).path)
            if match:
                performers = _performers_from_text(match.group(1))
    else:
        performers = []
        if url:
            match = re.search(r"/session/([^/]+)/", urllib.parse.urlsplit(url).path)
            if match:
                performers = _performers_from_text(match.group(1))
    if performers:
        result["performers"] = performers
    code = first_attr(tree, ['//div[@id="caseContainer"]/@data-lid'])
    if not code and url:
        match = SESSION_RE.match(urllib.parse.urlsplit(url).path)
        code = match.group("id") if match else ""
    if code:
        result["code"] = code
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="assylum")
    except WebError:
        return {}
    return parse_scene(markup, url)


def _search_form_fields(markup: str) -> Dict[str, str]:
    tree = parse_html(markup)
    fields: Dict[str, str] = {}
    if tree is None:
        return fields
    for inp in tree.xpath('//form[@id="form"]//input[@type="hidden"]'):
        name = str(inp.get("name") or "").strip()
        if name:
            fields[name] = str(inp.get("value") or "")
    fields.setdefault("q", "")
    fields.setdefault("search", "")
    return fields


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    try:
        home = get_text(BASE + "/?home", site="assylum")
    except WebError:
        return []
    fields = _search_form_fields(home)
    fields["q"] = text
    try:
        markup = get_text(
            BASE + "/search.php", site="assylum",
            data=urllib.parse.urlencode(fields),
            referer=BASE + "/?home",
            headers={"Content-Type": "application/x-www-form-urlencoded"})
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    cards = tree.xpath(
        '//div[contains(concat(" ", normalize-space(@class), " "), " item ")]')
    for card in cards:
        anchors = card.xpath('.//a[contains(@href,"/session/")]')
        href = ""
        for anchor in anchors:
            candidate = absolute_url(BASE, anchor.get("href"))
            if is_scene_url(candidate):
                href = candidate
                break
        if not href or href in seen:
            continue
        titles = [
            clean_text(anchor.text_content()) for anchor in anchors
            if clean_text(anchor.text_content())
        ]
        if not titles:
            titles = [clean_text(node.text_content()) for node in card.xpath(
                './/h4//text()') if clean_text(node.text_content())]
        title = max(titles, key=len) if titles else ""
        if not title:
            image_node = card.xpath('.//img/@alt')
            title = clean_text(image_node[0]) if image_node else ""
        if not title:
            continue
        seen.add(href)
        entry: Dict[str, Any] = {"title": title, "urls": [href]}
        image = ""
        for img in card.xpath('.//img'):
            for attr in ("data-src", "data-original", "data-lazy-src", "src"):
                candidate = str(img.get(attr) or "").strip()
                if candidate and not candidate.startswith("data:"):
                    image = absolute_url(BASE, candidate)
                    break
            if image:
                break
        if image:
            entry["image"] = image
        results.append(entry)
        if len(results) >= limit:
            break
    if results:
        return results

    # Fallback for card markup without div.item wrappers.
    grouped: Dict[str, List[str]] = {}
    order: List[str] = []
    for anchor in tree.xpath('//a[contains(@href,"/session/")]'):
        href = absolute_url(BASE, anchor.get("href"))
        if not is_scene_url(href):
            continue
        if href not in grouped:
            grouped[href] = []
            order.append(href)
        label = clean_text(anchor.text_content())
        if label:
            grouped[href].append(label)
    for href in order:
        title = max(grouped[href], key=len) if grouped[href] else ""
        results.append({"title": title, "urls": [href]})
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
