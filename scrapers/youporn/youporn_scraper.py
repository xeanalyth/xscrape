#!/usr/bin/env python3
"""Scrape scene and performer metadata from YouPorn.

YouPorn pages are server-rendered. Scene pages carry a schema.org ``VideoObject``
block (title, description, upload date and duration) plus a categories wrapper
with the studio, performers and tags. Performer pages expose a ``li.info-stat``
list with the biography fields.

Two ways to use it:

* Standalone CLI (``scene``, ``performer``, ``search``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or ``{}`` on a miss) to
  stdout.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate.

Proxy support follows the environment Stash runs in: ``YOUPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

SITE = "YouPorn"
BASE = "https://www.youporn.com"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
PROXY_ENV_VARS = (
    "YOUPORN_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40
SCENE_PATH_RE = re.compile(r"/watch/(?P<id>\d+)")
PERFORMER_PATH_RE = re.compile(r"/(?:gay/)?pornstar/(?P<slug>[^/?#]+)")
SCENE_ID_RE = re.compile(r"(?<!\d)(\d{6,18})(?!\d)")
ISO_DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")

_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value:
            return value
    return None


def fetch_page(url: str) -> str:
    """Download a page, honouring the configured proxy."""
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    proxy = _proxy()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    ) if proxy else urllib.request.build_opener()
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            final_url = response.geturl()
            body = response.read().decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ScraperError(f"Not found: {url}", status=404) from exc
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set YOUPORN_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    # YouPorn sends deep links to the homepage from regions where it is not
    # accepting traffic. Treat that as an error instead of parsing the home
    # page as an empty scene.
    requested_path = urllib.parse.urlsplit(url).path or "/"
    if (requested_path != "/"
            and urllib.parse.urlsplit(final_url).path in ("", "/")):
        raise ScraperError(
            f"Redirected to {final_url}: the site is region-blocked or the "
            f"page was removed ({url})")
    return body


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _document(markup: str):
    return lxml_html.fromstring(markup)


def _json_ld_nodes(doc) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text or "")
        except (TypeError, ValueError):
            continue
        items = data.get("@graph") if isinstance(data, dict) else data
        if isinstance(items, dict):
            items = [items]
        for node in items or []:
            if isinstance(node, dict):
                nodes.append(node)
    return nodes


def _ld_value(nodes: List[Dict[str, Any]], kind: str, key: str) -> Optional[str]:
    for node in nodes:
        if node.get("@type") == kind and node.get(key):
            return str(node[key])
    return None


def _duration_seconds(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    match = ISO_DURATION_RE.fullmatch(value.strip())
    if not match:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _canonical(doc, fallback: str) -> str:
    value = doc.xpath('//meta[@property="og:url"]/@content')
    if value and value[0].startswith("http"):
        return value[0].split("?", 1)[0]
    value = doc.xpath('//link[@rel="canonical"]/@href')
    if value and value[0].startswith("http"):
        return value[0]
    return fallback


def _scene_links(root) -> List[Tuple[str, str]]:
    """Return unique ``(url, title)`` pairs for video results under root."""
    results: List[Tuple[str, str]] = []
    seen = set()
    for anchor in root.xpath('.//a[contains(@href,"/watch/")]'):
        href = anchor.get("href") or ""
        match = SCENE_PATH_RE.search(href)
        if not match:
            continue
        scene_id = match.group("id")
        if scene_id in seen:
            continue
        seen.add(scene_id)
        title = ""
        node = anchor
        for _ in range(5):
            node = node.getparent()
            if node is None:
                break
            images = node.xpath('.//img[@alt]')
            if images:
                title = _clean(images[0].get("alt"))
            if title:
                break
        results.append((urllib.parse.urljoin(BASE, href), title))
    return results


def _performers_and_tags(doc) -> Tuple[List[Dict[str, Any]],
                                        List[Dict[str, str]]]:
    wrappers = doc.xpath(
        '//*[contains(concat(" ", normalize-space(@class), " "), '
        '" js_categoriesWrapper ")]')
    root = wrappers[0] if wrappers else doc
    performers: List[Dict[str, Any]] = []
    seen = set()
    for anchor in root.xpath('.//a[contains(@href,"/pornstar/")]'):
        name = _clean(anchor.text_content())
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        entry: Dict[str, Any] = {"name": name}
        href = anchor.get("href") or ""
        if href:
            entry["url"] = urllib.parse.urljoin(BASE, href)
        performers.append(entry)
    tags = _normalise_tag_list([
        _clean(anchor.text_content())
        for anchor in root.xpath(
            './/a[contains(@href,"category/") or contains(@href,"porntags/")]')
        if _clean(anchor.text_content())
    ])
    if not performers:
        # Some scenes (notably the gay catalogue) show the cast without a
        # performer link. The channel-performer label carries the name.
        for element in doc.xpath(
                '//*[contains(@class,"channel-performer")]'):
            name = _clean(element.text_content())
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                performers.append({"name": name})
    return performers, tags


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    if doc.xpath('//title[contains(., "404 Page Not Found")]'):
        return {}
    nodes = _json_ld_nodes(doc)
    title = _ld_value(nodes, "VideoObject", "name") or _ld_value(
        nodes, "ImageObject", "name")
    performers, tags = _performers_and_tags(doc)
    if not title:
        header = doc.xpath('//meta[@property="og:title"]/@content')
        title = _clean(header[0]) if header else ""
    if not title:
        return {}
    studio = doc.xpath('.//*[contains(@class,"submitByLink")]//a')
    upload = _ld_value(nodes, "VideoObject", "uploadDate") or _ld_value(
        nodes, "ImageObject", "datePublished")
    image = _ld_value(nodes, "ImageObject", "contentUrl")
    if not image:
        og_image = doc.xpath('//meta[@property="og:image"]/@content')
        image = og_image[0] if og_image else None
    fragment: Dict[str, Any] = {
        "title": title,
        "details": _ld_value(nodes, "VideoObject", "description"),
        "date": upload[:10] if upload else None,
        "duration": _duration_seconds(
            _ld_value(nodes, "VideoObject", "duration")),
        "studio": {"name": _clean(studio[0].text_content())} if studio else None,
        "performers": performers,
        "tags": tags,
        "image": image,
        "urls": [_canonical(doc, url)],
    }
    return _pruned(fragment)


_INFO_LABELS = {
    "Performer AKA": "aliases",
    "Date of Birth": "birthdate",
    "Birth Place": "birthplace",
    "Ethnicity": "ethnicity",
    "Hair": "hair_color",
    "Measurements": "measurements",
    "Height": "height",
    "Weight": "weight",
    "Tattoos": "tattoos",
    "Piercings": "piercings",
    "Years Active": "career_length",
    "Breast Type": "fake_tits",
}


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    if doc.xpath('//title[contains(., "404 Page Not Found")]'):
        return {}
    headers = doc.xpath("//h1")
    name = _clean(headers[0].text_content()) if headers else ""
    if not name:
        return {}
    info: Dict[str, str] = {}
    for item in doc.xpath('//li[contains(@class,"info-stat")]'):
        label = item.xpath('.//*[contains(@class,"info-stat-label")]/text()')
        data = item.xpath('.//*[contains(@class,"info-stat-data")]/text()')
        if label and data:
            info[_clean(label[0]).rstrip(":")] = _clean(data[0])
    fragment: Dict[str, Any] = {"name": name}
    aliases = info.get("Performer AKA")
    if aliases:
        fragment["aliases"] = aliases
    birthdate = info.get("Date of Birth")
    if birthdate:
        fragment["birthdate"] = birthdate
    birth_place = info.get("Birth Place")
    if birth_place:
        fragment["country"] = birth_place.rsplit(",", 1)[-1].strip()
    for label, key in _INFO_LABELS.items():
        if label in ("Performer AKA", "Date of Birth", "Birth Place"):
            continue
        value = info.get(label)
        if not value:
            continue
        if key == "height":
            match = re.search(r"\((\d+)\s*cm\)", value)
            if match:
                fragment["height"] = match.group(1)
                continue
        fragment[key] = value
    avatar = doc.xpath(
        '//*[contains(@class,"avatar-wrapper")]//img/@data-src')
    if not avatar:
        avatar = doc.xpath('//*[contains(@class,"avatar-wrapper")]//img/@src')
    if avatar and avatar[0].startswith("http"):
        fragment["image"] = avatar[0]
    fragment["urls"] = [_canonical(doc, url)]
    return _pruned(fragment)


def _pruned(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url(value: Any) -> Optional[str]:
    text = _clean(value)
    match = SCENE_PATH_RE.search(text)
    if not match:
        return None
    return f"{BASE}/watch/{match.group('id')}/"


def _performer_url(value: Any) -> Optional[str]:
    text = _clean(value)
    if PERFORMER_PATH_RE.search(text):
        return urllib.parse.urljoin(BASE, text if text.startswith("http")
                                    else urllib.parse.urlparse(text).path)
    return None


def _performer_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    return f"{BASE}/pornstar/{slug}/"


def search_scenes(title: str, limit: int = 8) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode({"query": title})
    try:
        markup = fetch_page(f"{BASE}/search/?{query}")
    except ScraperError as exc:
        # A query with no matches answers 404; that is a miss, not a failure.
        if exc.status == 404:
            return []
        raise
    doc = _document(markup)
    results: List[Dict[str, Any]] = []
    for url, result_title in _scene_links(doc)[:limit]:
        score = SequenceMatcher(
            None, title.casefold(), result_title.casefold()).ratio()
        results.append({"url": url, "title": result_title, "score": score})
    return results


def search_scene_fragments(title: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Return search cards in the list shape Stash expects for sceneByName."""
    results = search_scenes(title, limit=limit)
    return [
        {key: value for key, value in {
            "title": result["title"], "url": result["url"],
        }.items() if value}
        for result in results
    ]


def _fetch_scene(url: str) -> Dict[str, Any]:
    try:
        markup = fetch_page(url)
    except ScraperError as exc:
        # A watch id that has been removed answers 404; Stash wants a miss.
        if exc.status == 404:
            return {}
        raise
    return parse_scene(markup, url)


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [payload.get("url"), *(payload.get("urls") or [])]
    for candidate in candidates:
        url = _scene_url(candidate)
        if url:
            return _fetch_scene(url)
    title = _clean(payload.get("title")) or _clean(payload.get("filename"))
    if title:
        identifier = SCENE_ID_RE.search(title)
        if identifier:
            return _fetch_scene(f"{BASE}/watch/{identifier.group(1)}/")
        results = search_scenes(title)
        if results and results[0]["score"] >= 0.5:
            return _fetch_scene(results[0]["url"])
    return {}


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [payload.get("url"), *(payload.get("urls") or [])]
    for candidate in candidates:
        url = _performer_url(candidate)
        if url:
            try:
                return parse_performer(fetch_page(url), url)
            except ScraperError as exc:
                if exc.status == 404:
                    return {}
                raise
    name = _clean(payload.get("name"))
    if name:
        slug = _performer_slug(name)
        try:
            result = parse_performer(fetch_page(slug), slug)
        except ScraperError as exc:
            if exc.status != 404:
                raise
            result = {}
        if not result:
            return {}
        if result["name"].casefold() == name.casefold():
            return result
        # The slug can resolve to a different performer; try the site search.
        for match in _performer_search(name):
            if match["name"].casefold() == name.casefold():
                return parse_performer(fetch_page(match["url"]), match["url"])
    return {}


def _performer_search(name: str) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode({"query": name})
    try:
        markup = fetch_page(f"{BASE}/search/?{query}&type=pornstars")
    except ScraperError:
        return []
    doc = _document(markup)
    # Scope to the pornstar results container: the page also links popular
    # performers in its header, sidebar and related rows.
    containers = doc.xpath(
        '//*[contains(@class,"tm_search_result_pornstars")]')
    scope = containers[0] if containers else doc
    results = []
    for anchor in scope.xpath('.//a[contains(@href,"/pornstar/")]'):
        label = _clean(anchor.get("title") or anchor.text_content())
        href = anchor.get("href") or ""
        if label and href:
            results.append({
                "name": label,
                "url": urllib.parse.urljoin(BASE, href),
            })
    return results


def performer_name_results(name: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Return name search hits in the list shape Stash expects."""
    cleaned = _clean(name)
    if not cleaned:
        return []
    out: List[Dict[str, Any]] = []
    seen = set()
    for entry in _performer_search(cleaned):
        key = entry["url"].casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
        if len(out) >= limit:
            break
    return out


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByName":
        title = _clean(payload.get("name")) or _clean(payload.get("title"))
        return search_scene_fragments(title)
    if action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        return scene_fragment(payload)
    if action == "performerByName":
        return performer_name_results(_clean(payload.get("name")))
    if action in ("performerByURL", "performerByFragment"):
        return performer_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def _stash(action: str) -> int:
    search_action = action.endswith("ByName")
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        print(f"error: invalid JSON on stdin: {exc}", file=sys.stderr)
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        result = _stash_result(stash_action(action, payload))
    except Exception as exc:  # always emit JSON so Stash does not see EOF
        print(f"error: {exc}", file=sys.stderr)
        result = [] if search_action else {}
    if result is None:
        result = [] if search_action else {}
    print(json.dumps(result, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape YouPorn scene and performer metadata for Stash.")
    parser.add_argument("--proxy", help=(
        "Proxy URL (default: YOUPORN_PROXY, HTTPS_PROXY, HTTP_PROXY "
        "or ALL_PROXY)"))
    parser.add_argument("--stash", metavar="OPERATION", help=(
        "Run as a Stash script scraper: read JSON on stdin and write JSON on "
        "stdout. Operations: sceneByURL, sceneByName, sceneByFragment, "
        "sceneByQueryFragment, performerByURL, performerByName, "
        "performerByFragment"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment by URL or id")
    scene.add_argument("target")
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    search = sub.add_parser("search", help="Print scene search results")
    search.add_argument("query")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.proxy:
        _proxy_override = args.proxy
    try:
        if args.stash:
            return _stash(args.stash)
        if args.command == "scene":
            url = _scene_url(args.target)
            if not url:
                print("error: not a YouPorn scene URL or id", file=sys.stderr)
                return 2
            print(json.dumps(parse_scene(fetch_page(url), url),
                             indent=2, ensure_ascii=False))
            return 0
        if args.command == "performer":
            url = _performer_url(args.target) or _performer_slug(args.target)
            print(json.dumps(parse_performer(fetch_page(url), url),
                             indent=2, ensure_ascii=False))
            return 0
        if args.command == "search":
            print(json.dumps(search_scenes(args.query), indent=2,
                             ensure_ascii=False))
            return 0
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
