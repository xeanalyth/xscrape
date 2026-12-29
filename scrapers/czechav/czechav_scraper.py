#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the CzechAV network."""

from __future__ import annotations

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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

BASE = "https://czechcasting.com"
SITE_HOSTS = set("""annalovesshemale.com creativeporn.com czechamateurs.com czechbangbus.com czechbitch.com czechcabins.com czechcasting.com czechcouples.com czechestrogenolit.com czechexperiment.com czechfantasy.com czechfirstvideo.com czechgangbang.com czechgardenparty.com czechgayamateurs.com czechgaycasting.com czechgaycouples.com czechgayfantasy.com czechgaymassage.com czechgaysolarium.com czechharem.com czechhomeorgy.com czechlesbians.com czechmassage.com czechmegaswingers.com czechorgasm.com czechparties.com czechpawnshop.com czechpool.com czechsauna.com czechsnooper.com czechsolarium.com czechspy.com czechstreets.com czechsupermodels.com czechtaxi.com czechwifeswap.com gayhorrorporn.com horrorporn.com lifepornstories.com monstercockgang.com movieporn.com perversefamily.com powerfetish.com r51.com redneckjohn.com unrealporn.com unusualpeople.com xvirtual.com selfiefetish.com""".split())
SCENE_PATH_RE = re.compile(r"^/(?:video|tour/preview)/[^/?#]+/?", re.I)


def is_site_url(url: str) -> bool:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    host = (urllib.parse.urlsplit(text).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    if not is_site_url(url):
        return False
    path = urllib.parse.urlsplit(url).path
    return bool(SCENE_PATH_RE.match(path))


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, [
        "//h1//*[not(@class='visually-hidden')]/text()",
        "//h1[@class='nice-title']/text()",
        "//h1//text()",
    ])
    if not title:
        return {}
    title = re.sub(r"^[A-Z][a-z0-9.]*(?: [A-Z][a-z0-9.]*)* \d+:\s*", "", title)
    title = re.sub(r"\s*in\s+180°$", "", title, flags=re.I).strip()
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, ['//link[@rel="canonical"]/@href'])
    result["urls"] = [canonical or url]
    code_raw = first_text(tree, ["//h1/span[@class='visually-hidden']"])
    part = re.search(r"(\d+)\s*-\s*PART\s*(\d+)", code_raw, re.I)
    if part:
        result["code"] = f"{part.group(1)}-{part.group(2)}"
    else:
        episode = re.search(r"(\d+)", code_raw)
        if episode:
            result["code"] = episode.group(1)
    details = first_text(tree, [
        '//div[contains(@class,"read-more ")]/div/p',
        '//div[@class="desc-text"]/p',
    ])
    if details:
        result["details"] = details
    tags = all_texts(tree, [
        '//li[@class="tag ellipsis no-shrink"]/a/span/text()',
        '//ul[@class="tags"]/li/a[@class="tag"]//text()',
    ])
    if tags:
        result["tags"] = normalise_tag_list(tags)
    performers: List[Dict[str, Any]] = []
    for anchor in tree.xpath(
            '(//p[span[contains(., "Featuring:")]])[1]/a'):
        name = clean_text(anchor.text_content())
        if not name:
            continue
        name = re.sub(r"\b\w", lambda m: m.group(0).upper(), name)
        performers.append({"name": name})
    if performers:
        result["performers"] = performers
    studio = first_attr(tree, [
        '//meta[@property="og:site_name"]/@content',
        '//img[contains(@class,"logo")]/@alt',
    ])
    if studio:
        result["studio"] = {"name": studio}
    image = first_attr(tree, [
        "//media-player/@poster",
        "//dl8-video/@poster",
    ])
    if image:
        result["image"] = absolute_url(BASE, image)
    ld_text = first_text(tree, [
        '//script[@type="application/ld+json"][1]/text()',
    ])
    if ld_text:
        try:
            data = json.loads(ld_text)
            upload = str(data.get("uploadDate") or "")
            match = re.match(r"(\d{4}-\d{2}-\d{2})", upload)
            if match:
                result["date"] = match.group(1)
        except ValueError:
            match = re.search(r'"uploadDate"\s*:\s*"([^T"]+)', ld_text)
            if match:
                result["date"] = match.group(1)
    return result


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        markup = get_text(url, site="czechav")
    except WebError:
        return {}
    return parse_scene(markup, url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    url = BASE + "/pages/search/?" + urllib.parse.urlencode({"q": text})
    try:
        markup = get_text(url, site="czechav")
    except WebError:
        return []
    tree = parse_html(markup)
    if tree is None:
        return []
    grouped: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for anchor in tree.xpath('//a[contains(@href,"/video/")]'):
        href = absolute_url(BASE, anchor.get("href"))
        if not href or "/video/" not in href:
            continue
        host = (urllib.parse.urlsplit(href).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host != "czechcasting.com":
            continue
        entry = grouped.get(href)
        if entry is None:
            entry = {"labels": [], "images": []}
            grouped[href] = entry
            order.append(href)
        label = clean_text(anchor.text_content())
        if label:
            entry["labels"].append(label)
        for value in anchor.xpath(
                ".//img/@src | .//img/@data-src | .//img/@data-original | "
                ".//video/@poster"):
            image = absolute_url(BASE, value)
            if (image.startswith(("http://", "https://"))
                    and image not in entry["images"]):
                entry["images"].append(image)
    results: List[Dict[str, Any]] = []
    for href in order:
        entry = grouped[href]
        labels = []
        for label in entry["labels"]:
            label = re.sub(r"^(?:HOT\s+)?(?:4K|FHD|HD)\s+", "", label).strip()
            label = re.sub(r"\s+\d{1,2}:\d{2}(?::\d{2})?$", "", label).strip()
            if label and label not in labels:
                labels.append(label)
        title = " - ".join(labels)
        item: Dict[str, Any] = {"title": title, "urls": [href]}
        images = entry["images"]
        if images:
            item["image"] = next(
                (image for image in images if "poster" in image.casefold()),
                images[0])
        results.append(item)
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
