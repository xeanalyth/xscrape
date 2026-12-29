#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for the Nubiles network."""

from __future__ import annotations

import datetime as dt
import os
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
from xscrape_common.web import (
    WebError, absolute_url, all_texts, clean_text, first_attr, first_text,
    get_text, parse_html,
)

SITE_HOSTS = set("""anilos.com badteenspunished.com bountyhunterporn.com brattymilf.com brattysis.com caughtmycoach.com cheatingmommy.com cheatingsis.com cumswappingsis.com daddyslilangel.com datingmystepson.com deeplush.com detentiongirls.com driverxxx.com familyswap.xxx girlsonlyporn.com glowingdesire.com hotcrazymess.com imnotyourmommy.com lilsis.com momlover.com momsboytoy.com momsfamilysecrets.com momsteachsex.com momstight.com momswapped.com momwantscreampie.com momwantstobreed.com myfamilypies.com nfbusty.com nubilefilms.com nubiles-casting.com nubiles-porn.com nubiles.net nubileset.com nubilesporn.com nubilesunscripted.com petiteballerinasfucked.com petitehdporn.com princesscum.com realitysis.com shesbreedingmaterial.com shesinmybed.com smashed.xxx stepsiblingscaught.com teacherfucksteens.com thatsitcomshow.com thepovgod.com youngermommy.com""".split())
FILM_HOSTS = {"girlsonlyporn.com", "hotcrazymess.com", "nubilefilms.com", "thatsitcomshow.com"}
STANDALONE_HOSTS = {"anilos.com", "brattysis.com", "deeplush.com", "glowingdesire.com",
                    "nfbusty.com", "nubiles.net", "smashed.xxx", "thepovgod.com"}
SCENE_RE = re.compile(r"^/video/(?:watch|stream)/(?P<id>\d+)/(?P<slug>[^/?#]+)/?$", re.I)
GALLERY_RE = re.compile(r"^/photo/gallery/(?P<id>\d+)/(?P<slug>[^/?#]+)/?$", re.I)
PERFORMER_RE = re.compile(r"^/model/profile/(?P<slug>[^/?#]+)/?$", re.I)
STUDIO_NAMES = {
    "Daddys Lil Angel": "Daddy's Lil Angel",
    "Im Not Your Mommy": "I'm Not Your Mommy",
    "Moms Boy Toy": "Mom's Boy Toy",
    "Moms Family Secrets": "Mom's Family Secrets",
    "Moms Tight": "Mom's Tight",
    "Nubiles": "Nubiles.net",
    "Nubiles ET": "NubilesET",
    "Shes Breeding Material": "She's Breeding Material",
    "Shes In My Bed": "She's in My Bed",
    "Smashed XXX": "Smashed",
    "Girls Only Porn": "Girls Only Porn",
    "Hot Crazy Mess": "Hot Crazy Mess",
    "NF Busty": "NF Busty",
    "Nubile Films": "Nubile Films",
    "That Sitcom Show": "That Sitcom Show",
}
FILM_STUDIO = {
    "girlsonlyporn.com": "Girls Only Porn",
    "hotcrazymess.com": "Hot Crazy Mess",
    "nfbusty.com": "NF Busty",
    "nubilefilms.com": "Nubile Films",
    "thatsitcomshow.com": "That Sitcom Show",
}


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: str) -> str:
    host = (urllib.parse.urlsplit(_normalise(url)).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_site_url(url: str) -> bool:
    return _host(url) in SITE_HOSTS


def is_scene_url(url: str) -> bool:
    return bool(is_site_url(url) and SCENE_RE.match(
        urllib.parse.urlsplit(_normalise(url)).path))


def is_gallery_url(url: str) -> bool:
    return bool(is_site_url(url) and GALLERY_RE.match(
        urllib.parse.urlsplit(_normalise(url)).path))


def is_performer_url(url: str) -> bool:
    return bool(is_site_url(url) and PERFORMER_RE.match(
        urllib.parse.urlsplit(_normalise(url)).path))


def _date(value: str) -> str:
    text = " ".join(str(value or "").split())
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _details(tree: Any) -> str:
    nodes = tree.xpath(
        '//div[contains(@class,"content-pane-column")]//p/text()'
        '|//div[contains(@class,"content-pane-column")]/div/text()'
        '|//div[contains(@class,"content-pane-column")]/div/div/text()')
    parts = [clean_text(node) for node in nodes if clean_text(node)]
    return "\n\n".join(parts)


def _studio(tree: Any, host: str, canonical: str) -> str:
    if host in FILM_HOSTS:
        return FILM_STUDIO.get(host, host)
    if host in STANDALONE_HOSTS:
        title = first_text(tree, ["//title"])
        first = re.split(r"\s+-\s+", title, maxsplit=1)[0].strip()
        return STUDIO_NAMES.get(first, first)
    name = first_text(tree, [
        '//div[contains(@class,"content-pane-title")]//a[@class="site-link"]',
        '//div[contains(@class,"content-pane-title")]//span[@class="site-link"]',
    ])
    if not name:
        title = first_text(tree, ["//title"])
        name = re.split(r"\s+-\s+", title, maxsplit=1)[0].strip()
    name = re.sub(r"^([^-]+?)\s+-\s.*$", r"\1", name).strip()
    name = re.sub(r"(.+?)\.(?:com|xxx)$", r"\1", name, flags=re.I)
    name = re.sub(r"([a-z])-?([A-Z])", r"\1 \2", name)
    name = re.sub(r"([A-Z]+)(Porn)", r"\1 \2", name)
    return STUDIO_NAMES.get(name, name)


def _parse_common(markup: str, url: str, *, gallery: bool = False) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    title = first_text(tree, ["//h2"])
    if not title:
        return {}
    if gallery:
        title = re.sub(r"\s+-\s+S\d+:E\d+$", "", title).strip()
    result: Dict[str, Any] = {"title": title}
    canonical = first_attr(tree, ['//link[@rel="canonical"]/@href']) or url
    if canonical:
        result["urls"] = [canonical]
    canonical_url = canonical or url
    code = first_attr(tree, [
        '//div[contains(@class,"content-pane-title")]//div[contains(@class,"star-rating-wrapper")]/@data-id',
    ])
    if code:
        result["code"] = code
    date_text = first_text(tree, [
        '//div[contains(@class,"content-pane-title")]//span[@class="date"]',
    ])
    if _date(date_text):
        result["date"] = _date(date_text)
    details = _details(tree)
    if details:
        result["details"] = details
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath(
            '//div[@class="content-pane-performers"]/a'):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer: Dict[str, Any] = {"name": name}
        href = str(anchor.get("href") or "").strip()
        if href:
            performer["urls"] = [absolute_url(url or canonical_url, href)]
        performers.append(performer)
    if performers:
        result["performers"] = performers
    tags = all_texts(tree, ['//div[@class="categories"]/a//text()'])
    if tags:
        result["tags"] = normalise_tag_list(tags)
    studio = _studio(tree, _host(canonical_url), canonical_url)
    if studio:
        result["studio"] = {"name": studio}
    if not gallery:
        image = first_attr(tree, [
            "//video/@poster",
            '//img[@class="fake-video-player-cover"]/@src',
        ])
        if image:
            if image.startswith("//"):
                image = "https:" + image
            result["image"] = absolute_url(url or canonical_url, image)
    return result


def parse_scene(markup: str, url: str = "") -> Dict[str, Any]:
    return _parse_common(markup, url, gallery=False)


def parse_gallery(markup: str, url: str = "") -> Dict[str, Any]:
    return _parse_common(markup, url, gallery=True)


def parse_performer(markup: str, url: str = "") -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    name = first_text(tree, [
        '//div[contains(@class,"model-profile-desc")]/h2',
    ])
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, ['//link[@rel="canonical"]/@href']) or url
    if canonical:
        result["urls"] = [canonical]
    image = first_attr(tree, [
        '//img[contains(@class,"model-profile-pic")]/@src',
    ])
    if image:
        result["images"] = [absolute_url(url or canonical, image)]
    fields: Dict[str, str] = {}
    for p in tree.xpath(
            '//div[contains(@class,"model-profile-desc")]//p[@class="model-profile-subheading"]'):
        label = clean_text(p.text_content())
        following = p.xpath("following-sibling::p[1]")
        if label and following:
            fields[label] = clean_text(following[0].text_content())
    if "Figure" in fields:
        result["gender"] = "Female"
        if fields.get("Figure"):
            result["measurements"] = fields["Figure"]
    elif "Location" in fields:
        result["gender"] = "Male"
    if fields.get("Location"):
        result["country"] = re.sub(r"\s*,.*$", "", fields["Location"]).strip()
    if fields.get("Height"):
        match = re.search(r"(\d+)\s*'\s*(\d+)?", fields["Height"])
        if match:
            feet = int(match.group(1))
            inches = int(match.group(2) or 0)
            result["height"] = str(int(round((feet * 12 + inches) * 2.54)))
    details = first_text(tree, ['//p[contains(@class,"model-bio")]'])
    if details:
        result["details"] = details
    return result


def _is_challenge(markup: str) -> bool:
    text = str(markup or "")
    return ("/turnstile/challenge" in text or
            "<title>Security Check</title>" in text)


def _fetch(url: str) -> str:
    cookies = str(os.environ.get("NUBILES_COOKIES") or "").strip()
    headers = {"Cookie": cookies} if cookies else None
    markup = get_text(url, site="nubiles", headers=headers)
    if _is_challenge(markup):
        raise WebError("Nubiles Turnstile challenge", status=403)
    return markup


def fetch_scene(url: str) -> Dict[str, Any]:
    if not is_scene_url(url):
        return {}
    try:
        return parse_scene(_fetch(url), url)
    except WebError:
        return {}


def fetch_gallery(url: str) -> Dict[str, Any]:
    if not is_gallery_url(url):
        return {}
    try:
        return parse_gallery(_fetch(url), url)
    except WebError:
        return {}


def fetch_performer(url: str) -> Dict[str, Any]:
    if not is_performer_url(url):
        return {}
    try:
        return parse_performer(_fetch(url), url)
    except WebError:
        return {}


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


def gallery_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_gallery_url(url):
            gallery = fetch_gallery(url)
            if gallery:
                return gallery
    return {}


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    return {}


def _stash_result(value):
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "sceneByURL": lambda p: fetch_scene(str(p.get("url") or "")),
        "galleryByURL": lambda p: fetch_gallery(str(p.get("url") or "")),
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "sceneByFragment": scene_fragment,
        "sceneByQueryFragment": scene_fragment,
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__, normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())
