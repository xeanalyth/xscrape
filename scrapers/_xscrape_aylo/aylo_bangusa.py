# SPDX-License-Identifier: AGPL-3.0-or-later
"""HTML fallback for BangUSA (BangBros promotional) scene and performer pages.

BangUSA hosts older and promotional BangBros scenes that are no longer in the
Aylo catalogue API.  Its pages still expose the scene title, studio, cast,
description and poster image, so those URLs can be scraped without an Aylo
token.  The pages have no release date or tags and the full videos are
membership-only.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import aylo_http as _http
from aylo_util import clean_details

try:
    from lxml import html as _lxml_html
except ImportError:  # pragma: no cover - runtime dependency is installed
    _lxml_html = None  # type: ignore[assignment]

_SCENE_PATH = re.compile(r"/[^/]+/[^/]+_[A-Za-z0-9]+/?$")
_PERFORMER_PATH = re.compile(r"^/girls/\d+/[^/]+/?$")
_CODE_PATTERNS = (
    re.compile(r"/shoots/([^/]+)/"),
    re.compile(r"_([A-Za-z0-9]+)/?$"),
)


def _host(url: str) -> str:
    return (urlparse(str(url or "")).netloc.lower().split(":")[0]
            .removeprefix("www."))


def is_bangusa_url(url: str) -> bool:
    return _host(url) == "bangusa.com"


def is_scene_url(url: str) -> bool:
    if not is_bangusa_url(url):
        return False
    path = urlparse(str(url or "")).path
    if _PERFORMER_PATH.match(path):
        return False
    return bool(_SCENE_PATH.match(path))


def is_performer_url(url: str) -> bool:
    if not is_bangusa_url(url):
        return False
    return bool(_PERFORMER_PATH.match(urlparse(str(url or "")).path))


def _fetch(url: str, site_key: Optional[str]) -> Optional[str]:
    try:
        response = _http.request(
            "GET", url, site_key=site_key, impersonate_on_block=True)
    except Exception as exc:
        _http.error("request to {} failed: {}".format(url, exc))
        return None
    status = getattr(response, "status_code", None)
    if status is not None and status != 200:
        _http.error("BangUSA returned HTTP {} for {}".format(status, url))
        return None
    text = getattr(response, "text", "") or ""
    if not text.strip():
        _http.error("BangUSA returned an empty page for {}".format(url))
        return None
    return text


def _parse(document: Any) -> Any:
    if _lxml_html is None:
        raise RuntimeError("the Aylo family needs the 'lxml' package")
    if isinstance(document, str):
        return _lxml_html.fromstring(document)
    return document


def _text(node: Any) -> str:
    return " ".join((node.text_content() or "").split())


def _meta(tree: Any, property_name: str) -> str:
    for node in tree.xpath("//meta[@property=$name or @name=$name]",
                           name=property_name):
        value = (node.get("content") or "").strip()
        if value:
            return value
    return ""


def _canonical(tree: Any, fallback: str) -> str:
    for node in tree.xpath(
            "//link[translate(@rel, 'CANONICAL', 'canonical')='canonical']"):
        href = (node.get("href") or "").strip()
        if href:
            return href
    return fallback


def _code(text: str, url: str) -> Optional[str]:
    for pattern in _CODE_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def parse_scene(document: Any, url: str) -> Dict[str, Any]:
    """Parse a BangUSA scene page into a Stash scene fragment."""
    tree = _parse(document)
    page_url = _canonical(tree, url)
    title = ""
    for node in tree.xpath(
            "//div[contains(@class, 'h1Title')]//h1"):
        title = _text(node)
        if title:
            break
    if not title:
        title = _meta(tree, "og:title").split(" - ")[0].strip()
    if not title:
        for node in tree.xpath("//title"):
            title = _text(node)

    studio_name = ""
    for node in tree.xpath(
            "//a[contains(@class, 'epSiteLink')]"):
        studio_name = _text(node)
        if studio_name:
            break

    code = _code(page_url, url)
    if not code and isinstance(document, str):
        code = _code(document, "")
    if not code:
        for node in tree.xpath("//img/@src | //meta/@content"):
            code = _code(str(node), "")
            if code:
                break

    performers: List[Dict[str, Any]] = []
    seen = set()
    cast_links = tree.xpath(
        "//div[contains(@class, 'epDataSpacer') "
        "and contains(translate(string(.), 'CAST', 'cast'), 'cast:')]"
        "//a[contains(@href, '/girls/')]")
    for link in cast_links:
        name = _text(link)
        href = urljoin(page_url, link.get("href") or "")
        if not name or (name, href) in seen:
            continue
        seen.add((name, href))
        performer: Dict[str, Any] = {"name": name}
        if href:
            performer["urls"] = [href]
        performers.append(performer)

    details = ""
    detail_nodes = tree.xpath(
        "//div[contains(@class, 'epCommentContainer')]"
        "//div[contains(@class, 'epDataSpacer')]")
    if detail_nodes:
        details = clean_details(_text(detail_nodes[-1]))

    image = _meta(tree, "og:image")
    if image:
        image = urljoin(page_url, image)

    scene: Dict[str, Any] = {
        "title": title,
        "urls": [page_url],
        "studio": (
            {"name": studio_name, "parent": {"name": "BangBros"}}
            if studio_name else {"name": "BangBros"}
        ),
        "performers": performers,
    }
    if code:
        scene["code"] = code
    if details:
        scene["details"] = details
    if image:
        scene["image"] = image
    return scene


def parse_performer(document: Any, url: str) -> Dict[str, Any]:
    """Parse a BangUSA performer page into a Stash performer fragment."""
    tree = _parse(document)
    page_url = _canonical(tree, url)
    name = ""
    for node in tree.xpath("//h1//span"):
        name = _text(node)
        if name:
            break
    if not name:
        name = _text(tree.xpath("//h1")[0]) if tree.xpath("//h1") else ""
        name = re.sub(r"\s+Bangbros videos$", "", name).strip()
    if not name:
        title = _meta(tree, "og:title")
        name = re.sub(r"\s+on BangBros$", "", title).strip()

    tags: List[Dict[str, str]] = []
    seen = set()
    for link in tree.xpath(
            "//div[contains(text(), 'Tags:')]"
            "/parent::div//a[contains(@href, '/girls/')]"):
        label = _text(link)
        if label and label.lower() not in seen:
            seen.add(label.lower())
            tags.append({"name": label})

    image = _meta(tree, "og:image")
    if image:
        image = urljoin(page_url, image)

    performer: Dict[str, Any] = {
        "name": name,
        "gender": "Female",
        "urls": [page_url],
    }
    if image:
        performer["image"] = image
    if tags:
        performer["tags"] = tags
    return performer


def scene_from_url(url: str, *, site_key: Optional[str] = None
                   ) -> Optional[Dict[str, Any]]:
    if not is_scene_url(url):
        return None
    document = _fetch(url, site_key)
    if document is None:
        return None
    return parse_scene(document, url)


def performer_from_url(url: str, *, site_key: Optional[str] = None
                       ) -> Optional[Dict[str, Any]]:
    if not is_performer_url(url):
        return None
    document = _fetch(url, site_key)
    if document is None:
        return None
    return parse_performer(document, url)
