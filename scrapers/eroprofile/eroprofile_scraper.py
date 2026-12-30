#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for EroProfile scene pages."""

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

BASE = "https://www.eroprofile.com"
SITE_HOSTS = {"eroprofile.com", "www.eroprofile.com", "m.eroprofile.com"}
SCENE_PATH_RE = re.compile(r"^/(?:m|p)/videos/view/[^/?#]+/?$")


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
    path = urllib.parse.urlsplit(_normalise(url)).path
    return bool(SCENE_PATH_RE.match(path))


def _canonical_url(tree: Any, url: str) -> str:
    canonical = first_attr(tree, [
        "//link[@rel='canonical']/@href",
        "//meta[@property='og:url']/@content",
    ]) or str(url or "").strip()
    if not canonical:
        return ""
    parts = urllib.parse.urlsplit(canonical)
    query = [(key, value) for key, value in
             urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if key.casefold() != "lang"]
    cleaned = urllib.parse.urlunsplit((
        parts.scheme, parts.netloc, parts.path,
        urllib.parse.urlencode(query), ""))
    return cleaned


def _parse_date(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    candidates = [text]
    match = re.search(r"\b(\d{1,2}\s+[A-Za-z]+\s+\d{4})\b", text)
    if match and match.group(1) not in candidates:
        candidates.insert(0, match.group(1))
    match = re.search(r"\b([A-Za-z]+\s+\d{1,2},\s+\d{4})\b", text)
    if match and match.group(1) not in candidates:
        candidates.insert(0, match.group(1))
    for candidate in candidates:
        for fmt in ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y",
                    "%Y-%m-%d"):
            try:
                return dt.datetime.strptime(candidate, fmt).strftime(
                    "%Y-%m-%d")
            except ValueError:
                continue
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    return match.group(1) if match else ""


def _row_cells(tree: Any, label: str) -> List[Any]:
    cells = []
    for xpath in (
        "//td[contains(@class,'pr-s') and contains(normalize-space(.), $label)]"
        "/following-sibling::td[1]",
        "//th[contains(normalize-space(.), $label)]"
        "/following-sibling::td[1]",
    ):
        try:
            cells.extend(tree.xpath(xpath, label=label))
        except Exception:
            pass
    return cells


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//h1[contains(@class,'cap-multi-line')]",
        "//div[@class='pageTitle']",
    ])
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}

    canonical = _canonical_url(tree, url)
    if canonical:
        if not is_scene_url(canonical) and is_scene_url(url):
            canonical = str(url).strip()
        result["urls"] = [absolute_url(BASE, canonical)]

    details = first_text(tree, [
        "//h1[contains(@class,'cap-multi-line')]"
        "/following-sibling::div[contains(@class,'box-cnt')]/text()",
        "//th[contains(normalize-space(.),'Description:')]"
        "/following-sibling::td[1]",
    ])
    if details:
        result["details"] = details

    date_text = first_text(tree, [
        "//td[contains(@class,'pr-s') and contains(normalize-space(.),"
        "'Upload date')]/following-sibling::td[1]",
        "//th[contains(normalize-space(.),'Uploaded:')]"
        "/following-sibling::td[1]",
    ])
    date = _parse_date(date_text)
    if date:
        result["date"] = date

    tag_names: List[str] = []
    for xpath in (
        "//td[contains(@class,'pr-s') and contains(normalize-space(.),'Niche')]"
        "/following-sibling::td[1]//a",
        "//th[contains(normalize-space(.),'Niche:')]"
        "/following-sibling::td[1]//a",
    ):
        for node in tree.xpath(xpath):
            name = clean_text(node.text_content())
            if name:
                tag_names.append(name)
    tags = normalise_tag_list(tag_names)
    if tags:
        result["tags"] = tags

    image = first_attr(tree, [
        "//video[@id='vidVideoViewPlayer']/@poster",
        "//video[@id='vidPlayer']/@poster",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)

    # EroProfile is a member-upload tube. The uploader is the best available
    # creator/channel and often the performer for amateur uploads.
    performers: List[Dict[str, Any]] = []
    seen = set()
    uploader_cells = _row_cells(tree, "Uploaded by")
    for cell in uploader_cells:
        anchors = cell.xpath(".//a[@href]")
        if anchors:
            for anchor in anchors:
                name = clean_text(anchor.text_content())
                href = str(anchor.get("href") or "").strip()
                if not name:
                    continue
                key = name.casefold()
                if key in seen:
                    continue
                seen.add(key)
                person: Dict[str, Any] = {"name": name}
                if href:
                    person["urls"] = [absolute_url(BASE, href)]
                performers.append(person)
        else:
            name = clean_text(cell.text_content())
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                performers.append({"name": name})
    # Also honour explicit model rows on uploads that provide them.
    for label in ("Models", "Performer", "Performers", "Starring"):
        for cell in _row_cells(tree, label):
            for anchor in cell.xpath(".//a"):
                name = clean_text(anchor.text_content())
                if not name or name.casefold() in seen:
                    continue
                seen.add(name.casefold())
                person = {"name": name}
                href = str(anchor.get("href") or "").strip()
                if href:
                    person["urls"] = [absolute_url(BASE, href)]
                performers.append(person)

    result["studio"] = {"name": "EroProfile", "url": BASE + "/"}
    if performers:
        result["performers"] = performers
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="eroprofile")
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
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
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
