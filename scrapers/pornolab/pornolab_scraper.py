#!/usr/bin/env python3
"""Scrape scene and group metadata from PornoLab release topics.

PornoLab (``pornolab.net``) is a tracker: each ``viewtopic.php?t=<id>`` page
starts with one release post whose metadata lives in ``span.post-b`` label /
value pairs (Russian labels such as ``Студия``, ``Жанр``, ``В ролях`` and
``Описание``). The same topic is treated as a scene for Stash's scene actions
and as a group for the group actions.

Two ways to use it:

* Standalone CLI (``scene <url>``, ``group <url>``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or ``{}`` on a miss) to
  stdout.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate. PornoLab's tracker search requires a logged-in
session, so fragment actions without a URL return ``{}`` rather than guessing.

Proxy support follows the environment Stash runs in: ``PORNOLAB_PROXY`` (or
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
from typing import Any, Dict, List, Optional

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

SITE = "PornoLab"
HOST = "pornolab.net"
TOPIC_RE = re.compile(
    r"^https?://(?:www\.)?pornolab\.net/forum/viewtopic\.php\?(?:[^#]*&)?t=(?P<id>\d+)",
    re.I)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
PROXY_ENV_VARS = (
    "PORNOLAB_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
DURATION_RE = re.compile(r"\b(\d{1,2}):(\d{2}):(\d{2})\b")
URL_RE = re.compile(r"(?:https?://)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/\S*)?")

_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value:
            return value
    return None


def fetch_page(url: str) -> str:
    """Download a topic page, honouring the configured proxy."""
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    })
    proxy = _proxy()
    if proxy:
        if proxy.startswith("socks"):
            raise ScraperError(
                "PornoLab needs an HTTP proxy; SOCKS proxies are not supported "
                "by this scraper's urllib transport")
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            raw = response.read()
            charset = response.headers.get_content_charset()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set PORNOLAB_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    if not charset:
        match = re.search(br"charset=[\"']?([A-Za-z0-9_-]+)", raw[:4096])
        charset = match.group(1).decode("ascii") if match else "windows-1251"
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("windows-1251", errors="replace")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _document(markup: str):
    return lxml_html.fromstring(markup)


def _by_class(root, tag: str, class_name: str):
    """XPath equivalent of ``tag.class_name`` without the cssselect package."""
    return root.xpath(
        f".//{tag}[contains(concat(' ', normalize-space(@class), ' '), "
        f"' {class_name} ')]")


def _post(markup: str):
    """Return the first release post, or None for a non-release page."""
    doc = _document(markup)
    posts = _by_class(doc, "div", "post-user-message")
    return (doc, posts[0]) if posts else (doc, None)


def post_fields(post) -> Dict[str, str]:
    """Collect ``span.post-b`` label/value pairs in document order."""
    fields: Dict[str, str] = {}
    label: Optional[str] = None
    buffer: List[str] = []
    for element in post.iter():
        tag = element.tag if isinstance(element.tag, str) else ""
        classes = (element.get("class") or "").split() if tag else []
        if tag.lower() == "span" and "post-b" in classes:
            if label is not None:
                fields.setdefault(label, _clean("".join(buffer)))
            label = _clean(element.text_content())
            buffer = [element.tail or ""]
            continue
        if label is None:
            continue
        if element.text:
            buffer.append(element.text)
        if element.tail:
            buffer.append(element.tail)
    if label is not None:
        fields.setdefault(label, _clean("".join(buffer)))
    return {key: value.lstrip(": ").strip() for key, value in fields.items()}


def _field(fields: Dict[str, str], *labels: str) -> str:
    for label in labels:
        value = fields.get(label)
        if value:
            return value
    return ""


def _post_title(post) -> str:
    """Title is the text before the first ``span.post-b`` in ``post-align``."""
    containers = _by_class(post, "div", "post-align")
    if not containers:
        return ""
    parts: List[str] = []
    node = containers[0]
    if node.text:
        parts.append(node.text)
    for child in node:
        classes = (child.get("class") or "").split()
        if child.tag == "span" and "post-b" in classes:
            break
        parts.append(_node_text(child))
        if child.tail:
            parts.append(child.tail)
    return _clean("".join(parts)).rstrip(" -–—:")


def _node_text(node) -> str:
    parts = [node.text or ""]
    for child in node:
        parts.append(_node_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _strip_title_noise(value: str) -> str:
    value = re.sub(r"\[.*?\]", "", value or "")
    value = re.sub(r"\(.*?\)", "", value)
    value = re.split(r"\s+Part\s*\d+\b", value, maxsplit=1)[0]
    value = value.split("/", 1)[0]
    return _clean(value).rstrip(" -–—:")


def _title(doc, post, fields: Dict[str, str]) -> str:
    leading = _strip_title_noise(_post_title(post))
    if leading:
        return leading
    labelled = _field(fields, "Название ролика", "Название")
    if labelled:
        return _strip_title_noise(labelled)
    header = _by_class(doc, "h1", "maintitle")
    if header:
        return _strip_title_noise(_clean(header[0].text_content()))
    return ""


def _year_value(fields: Dict[str, str]) -> Optional[str]:
    value = _field(
        fields, "Год производства", "Год выпуска", "Годы производства",
        "Охваченный временной промежуток")
    match = YEAR_RE.search(value)
    return f"{match.group(1)}-01-01" if match else None


def _duration_value(fields: Dict[str, str]) -> Optional[int]:
    value = _field(fields, "Продолжительность")
    match = DURATION_RE.search(value)
    if match:
        hours, minutes, seconds = (int(part) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    match = re.match(r"^(\d{1,2}):(\d{2})$", value)
    if match:
        minutes, seconds = (int(part) for part in match.groups())
        return minutes * 60 + seconds
    return None


def _urls_value(fields: Dict[str, str]) -> List[str]:
    value = _field(fields, "Подсайт и сайт")
    if not value:
        return []
    urls: List[str] = []
    for candidate in re.split(r"[,;|\s]+", value):
        candidate = candidate.strip()
        if not candidate:
            continue
        if not URL_RE.fullmatch(candidate):
            continue
        expanded = candidate if candidate.lower().startswith("http") else (
            f"https://{candidate}")
        if expanded not in urls:
            urls.append(expanded)
    return urls


def _split_outside_brackets(text: str) -> List[str]:
    """Split on commas/ampersands that are outside ``()`` and ``[]``."""
    parts: List[str] = []
    buffer: List[str] = []
    depth = 0
    for char in text:
        if char in "([":
            depth += 1
        elif char in ")]" and depth:
            depth -= 1
        if char in ",&" and depth == 0:
            parts.append("".join(buffer))
            buffer = []
            continue
        buffer.append(char)
    parts.append("".join(buffer))
    return parts


def _parse_performers(text: str, female: bool = False) -> List[Dict[str, Any]]:
    """Parse a cast field such as ``Name [attrs] Other (as Alias)``.

    PornoLab separates cast names with commas or ampersands, but some posts put
    the per-scene attributes in square brackets and separate the names only by
    those brackets, so a name also ends when a bracketed block closes.
    """
    performers: List[Dict[str, Any]] = []
    for chunk in _split_outside_brackets(text):
        name_parts: List[str] = []
        pending: List[str] = []
        index = 0
        while index < len(chunk):
            char = chunk[index]
            if char in "([":
                closing = ")" if char == "(" else "]"
                end = chunk.find(closing, index + 1)
                block = chunk[index + 1:end if end != -1 else len(chunk)]
                index = (end + 1) if end != -1 else len(chunk)
                if char == "(":
                    for alias in re.split(r"[,/]", block):
                        alias = _clean(re.sub(r"^as\s+", "", alias.strip(),
                                              flags=re.I))
                        if alias:
                            pending.append(alias)
                if name_parts:
                    name = _clean("".join(name_parts))
                    name_parts = []
                    if name and name.lower() not in {"unknown", "неизвестно"}:
                        performers.append(
                            _performer_entry(name, pending, female))
                    pending = []
                continue
            name_parts.append(char)
            index += 1
        name = _clean("".join(name_parts))
        if name and name.lower() not in {"unknown", "неизвестно"}:
            performers.append(_performer_entry(name, pending, female))
    return performers


def _performer_entry(name: str, aliases: List[str],
                     female: bool) -> Dict[str, Any]:
    entry: Dict[str, Any] = {"name": name}
    if female:
        entry["gender"] = "FEMALE"
    unique = [alias for alias in dict.fromkeys(aliases)
              if alias.casefold() != name.casefold()]
    if unique:
        # Stash's ScrapedPerformer.aliases is a comma-separated string.
        entry["aliases"] = ", ".join(unique)
    return entry


def _performers_value(fields: Dict[str, str]) -> List[Dict[str, Any]]:
    value = _field(fields, "В ролях")
    female = False
    if not value:
        value = _field(fields, "Имя актрисы")
        female = bool(value)
    if not value:
        return []
    return _parse_performers(value, female)


def _tags_value(fields: Dict[str, str]) -> List[str]:
    value = _field(fields, "Жанр")
    if not value:
        return []
    tags = [tag.strip() for tag in re.split(r"[,/;]", value) if tag.strip()]
    return _normalise_tag_list(tags)


def _image_value(post) -> Optional[str]:
    images = _by_class(post, "var", "postImg")
    for image in images:
        title = _clean(image.get("title"))
        if title.startswith("http"):
            return title
    return None


def _studio_value(fields: Dict[str, str]) -> Optional[Dict[str, str]]:
    studio = _field(fields, "Студия")
    return {"name": studio} if studio else None


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc, post = _post(markup)
    if post is None:
        return {}
    fields = post_fields(post)
    if not fields and not _post_title(post):
        return {}
    fragment: Dict[str, Any] = {
        "title": _title(doc, post, fields),
        "details": _field(fields, "Описание"),
        "date": _year_value(fields),
        "duration": _duration_value(fields),
        "studio": _studio_value(fields),
        "code": _field(fields, "Студийный код фильма"),
        "director": _field(fields, "Режиссер", "Режиссёр"),
        "urls": _urls_value(fields),
        "tags": _tags_value(fields),
        "performers": _performers_value(fields),
        "image": _image_value(post),
        "urls": [_canonical(url, doc)],
    }
    return _pruned(fragment)


def _movie_duration(fields: Dict[str, str]) -> Optional[str]:
    """ScrapedMovie.duration is a string; ScrapedScene.duration is an int."""
    seconds = _duration_value(fields)
    return str(seconds) if seconds is not None else None


def parse_group(markup: str, url: str) -> Dict[str, Any]:
    doc, post = _post(markup)
    if post is None:
        return {}
    fields = post_fields(post)
    if not fields and not _post_title(post):
        return {}
    fragment: Dict[str, Any] = {
        "name": _title(doc, post, fields),
        "synopsis": _field(fields, "Описание"),
        "date": _year_value(fields),
        "duration": _movie_duration(fields),
        "studio": _studio_value(fields),
        "director": _field(fields, "Режиссер", "Режиссёр"),
        "urls": _urls_value(fields) or [_canonical(url, doc)],
        "front_image": _image_value(post),
    }
    return _pruned(fragment)


def _canonical(url: str, doc) -> str:
    canonical = doc.xpath('//link[@rel="canonical"]/@href')
    if canonical and canonical[0].startswith("http"):
        return canonical[0].replace("//pornolab.net", "https://pornolab.net")
    return url


def _pruned(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _topic_url(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    if TOPIC_RE.match(text):
        return text
    return None


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    urls = payload.get("urls") if isinstance(payload.get("urls"), list) else []
    candidates = [payload.get("url"), *urls]
    for candidate in candidates:
        topic = _topic_url(candidate)
        if topic:
            return parse_scene(fetch_page(topic), topic)
    return {}


def group_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [payload.get("url"), payload.get("name")]
    for candidate in candidates:
        topic = _topic_url(candidate)
        if topic:
            return parse_group(fetch_page(topic), topic)
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        return scene_fragment(payload)
    if action in ("groupByURL", "groupByFragment"):
        return group_fragment(payload)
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
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON on stdin: {exc}") from exc
    if not isinstance(payload, dict):
        payload = {}
    result = _stash_result(stash_action(action, payload))
    print(json.dumps(result, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape PornoLab release topics for Stash.")
    parser.add_argument("--proxy", help=(
        "Proxy URL (default: PORNOLAB_PROXY, HTTPS_PROXY, HTTP_PROXY "
        "or ALL_PROXY)"))
    parser.add_argument("--stash", metavar="OPERATION", help=(
        "Run as a Stash script scraper: read JSON on stdin and write JSON on "
        "stdout. Operations: sceneByURL, sceneByFragment, "
        "sceneByQueryFragment, groupByURL"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment by topic URL")
    scene.add_argument("url")
    group = sub.add_parser("group", help="Print a group fragment by topic URL")
    group.add_argument("url")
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
            print(json.dumps(parse_scene(fetch_page(args.url), args.url),
                             indent=2, ensure_ascii=False))
            return 0
        if args.command == "group":
            print(json.dumps(parse_group(fetch_page(args.url), args.url),
                             indent=2, ensure_ascii=False))
            return 0
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
