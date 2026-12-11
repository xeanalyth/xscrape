# SPDX-License-Identifier: AGPL-3.0-or-later
"""Find content links on a site index page.

The index helpers are deliberately site-agnostic.  Given the HTML of a listing
or home page and the URL prefixes a package already declares in its manifest
(``scene_urls``, ``performer_urls`` and so on), :func:`extract_index_entries`
returns the matching links and their titles.  The builder index tool uses this
to discover fresh URLs for live tests, and package scrapers can reuse the same
logic for their own listing pages.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_ASSET_SUFFIXES = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".css", ".js",
    ".m3u8", ".mp4", ".webm", ".avif", ".ico",
)
_IGNORED_PREFIXES = (
    "javascript:", "mailto:", "tel:", "data:", "blob:",
)
_SPACE_RE = re.compile(r"\s+")
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "fbclid", "gclid", "ref", "referrer",
}
_NAVIGATION_SEGMENTS = {
    "about", "account", "contact", "dmca", "faq", "help", "join", "login",
    "logout", "premium", "privacy", "register", "search", "settings",
    "signup", "terms", "upload",
}
_NAVIGATION_QUERY_KEYS = {
    "page", "p", "sort", "order", "filter", "q", "search", "offset",
}
_KIND_KEYS = {
    "scene": ("sceneByURL", "scene_urls"),
    "performer": ("performerByURL", "performer_urls"),
    "group": ("groupByURL", "group_urls"),
    "gallery": ("galleryByURL", "gallery_urls"),
    "image": ("imageByURL", "image_urls"),
}
_KIND_ORDER = ("scene", "performer", "group", "gallery", "image")


def _clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return _SPACE_RE.sub(" ", html.unescape(str(value))).strip()


def _path_is_asset(url: str) -> bool:
    path = urllib.parse.urlsplit(url).path.lower()
    return any(path.endswith(suffix) for suffix in _ASSET_SUFFIXES)


def _strip_tracking(url: str) -> str:
    """Drop fragments and common campaign parameters, keeping content params."""
    parts = urllib.parse.urlsplit(url)
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(
            parts.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS
    ]
    return urllib.parse.urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        urllib.parse.urlencode(query),
        "",
    ))


def _normalise_host(host: str) -> str:
    host = (host or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _pattern_parts(pattern: str) -> Tuple[str, str, str]:
    """Return ``(host, path, query)`` for a manifest URL pattern.

    Manifest patterns are prefixes such as ``pornhub.com/view_video.php?viewkey=``
    and may omit the scheme.  Treat them as a URL with an optional host so a
    pattern and an absolute link can be compared consistently.
    """
    value = str(pattern or "").strip()
    if not value:
        return "", "", ""
    if "://" not in value:
        value = "https://" + value.lstrip("/")
    parts = urllib.parse.urlsplit(value)
    return (
        _normalise_host(parts.netloc),
        parts.path or "",
        parts.query or "",
    )


def _looks_like_content_url(url: str, pattern: str) -> bool:
    """Reject a match that stops at the site root or a bare listing prefix."""
    lowered_url = url.lower()
    lowered_pattern = str(pattern or "").lower()
    if not lowered_pattern:
        return False

    tail: Optional[str] = None
    if lowered_pattern in lowered_url:
        tail = lowered_url.split(lowered_pattern, 1)[1]
    else:
        # Fall back to host/path/query comparison for scheme and ``www.``
        # differences between the pattern and the absolute link.
        pattern_host, pattern_path, pattern_query = _pattern_parts(pattern)
        parts = urllib.parse.urlsplit(url)
        host = _normalise_host(parts.netloc)
        if pattern_host and pattern_host != host:
            return False
        path = parts.path or ""
        query = parts.query or ""
        prefix = pattern_path + ("?" + pattern_query if pattern_query else "")
        prefix = prefix.lower()
        candidate = (path + ("?" + query if query else "")).lower()
        if not prefix or prefix not in candidate:
            return False
        tail = candidate.split(prefix, 1)[1]

    if tail is None:
        return False
    if tail.startswith("?"):
        return bool(tail[1:].strip("/"))
    return bool(tail.split("?", 1)[0].strip("/"))


def matches_url_pattern(url: str, patterns: Iterable[str]) -> bool:
    """Return True when *url* is a content URL for one of *patterns*."""
    return any(_looks_like_content_url(url, pattern) for pattern in patterns)


def title_from_url(url: str) -> str:
    """Build a readable fallback title from the last path segment of a URL."""
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    slug = path.rsplit("/", 1)[-1]
    if not slug:
        return ""
    slug = urllib.parse.unquote(slug)
    slug = re.sub(r"(?i)\.(?:html?|php|aspx?)$", "", slug)
    words = re.sub(r"[-_+]+", " ", slug).strip()
    if not words or words.isdigit():
        return ""
    return words[:1].upper() + words[1:]


class _AnchorParser(HTMLParser):
    """Collect anchors with their visible text and useful title attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: List[Dict[str, str]] = []
        self._stack: List[Dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attributes = {key.lower(): (value or "") for key, value in attrs}
        tag = tag.lower()
        if tag == "a" and "href" in attributes:
            anchor = {
                "href": attributes.get("href", ""),
                "text": [],
                "title": attributes.get("title", ""),
                "aria": attributes.get("aria-label", ""),
                "alt": "",
            }
            self._stack.append(anchor)
        elif tag == "img" and self._stack:
            alt = _clean_text(attributes.get("alt"))
            if alt and not self._stack[-1]["alt"]:
                self._stack[-1]["alt"] = alt

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._stack:
            anchor = self._stack.pop()
            self.anchors.append({
                "href": anchor["href"],
                "text": _clean_text(" ".join(anchor["text"])),
                "title": _clean_text(anchor["title"]),
                "aria": _clean_text(anchor["aria"]),
                "alt": anchor["alt"],
            })

    def handle_data(self, data: str) -> None:
        if self._stack and data.strip():
            self._stack[-1]["text"].append(data)


def _anchor_title(anchor: Dict[str, str]) -> str:
    for key in ("text", "title", "aria", "alt"):
        value = _clean_text(anchor.get(key))
        if value:
            return value
    return ""


def extract_index_entries(
    markup: str,
    base_url: str,
    patterns: Sequence[str],
    *,
    limit: Optional[int] = None,
) -> List[Dict[str, str]]:
    """Return ``{"url", "title"}`` entries found in *markup*.

    ``patterns`` are manifest-style URL prefixes.  An anchor is kept when its
    absolute URL contains a pattern and has content after the prefix, so a home
    page link back to the listing itself is ignored.  Order follows the page.
    """
    parser = _AnchorParser()
    parser.feed(markup or "")
    parser.close()

    seen = set()
    entries: List[Dict[str, str]] = []
    for anchor in parser.anchors:
        href = anchor.get("href", "").strip()
        if not href or href.startswith("#"):
            continue
        if href.lower().startswith(_IGNORED_PREFIXES):
            continue
        absolute = urllib.parse.urljoin(base_url, href)
        absolute = _strip_tracking(absolute)
        parts = urllib.parse.urlsplit(absolute)
        if parts.scheme not in {"http", "https"}:
            continue
        if _path_is_asset(absolute):
            continue
        path_segments = {
            segment.lower() for segment in parts.path.split("/") if segment
        }
        if path_segments & _NAVIGATION_SEGMENTS:
            continue
        query_keys = {
            key.lower()
            for key, _ in urllib.parse.parse_qsl(
                parts.query, keep_blank_values=True)
        }
        if not parts.path.strip("/") and query_keys & _NAVIGATION_QUERY_KEYS:
            continue
        if not matches_url_pattern(absolute, patterns):
            continue
        key = absolute.lower()
        if key in seen:
            continue
        title = _anchor_title(anchor) or title_from_url(absolute)
        if not title:
            continue
        seen.add(key)
        entries.append({"url": absolute, "title": title})
        if limit and len(entries) >= limit:
            break
    return entries


class IndexFetchError(RuntimeError):
    """Raised when the index page cannot be fetched."""


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _dedupe(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    for value in values:
        value = str(value or "").strip()
        if value and value not in result:
            result.append(value)
    return result


def _yaml_module():
    try:
        import yaml  # type: ignore
    except ImportError:  # pragma: no cover - PyYAML is optional at runtime
        return None
    return yaml


def _manifest_patterns(package_dir: Path) -> Dict[str, List[str]]:
    """Read ``metadata.*_urls`` values from a package manifest."""
    text = _read_text(package_dir / "manifest")
    if not text:
        return {}
    yaml = _yaml_module()
    if yaml is not None:
        try:
            data = yaml.safe_load(text) or {}
        except Exception:
            data = {}
        metadata = data.get("metadata") if isinstance(data, dict) else {}
        if isinstance(metadata, dict):
            return {
                kind: _dedupe(metadata.get(key) or [])
                for kind, (_, key) in _KIND_KEYS.items()
                if isinstance(metadata.get(key), list)
            }

    # Fallback for runtimes without PyYAML: read the simple metadata list.
    result: Dict[str, List[str]] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        match = re.match(r"^  ([A-Za-z0-9_]+):\s*$", line)
        if match:
            key = match.group(1)
            current = next(
                (kind for kind, (_, manifest_key) in _KIND_KEYS.items()
                 if manifest_key == key), None)
            if current:
                result.setdefault(current, [])
            continue
        if current and re.match(r"^  - ", line):
            result[current].append(line.split("-", 1)[1].strip())
        elif line.strip() and not line.startswith(" "):
            current = None
    return result


def _yaml_patterns(path: Path) -> Dict[str, List[str]]:
    """Read URL prefixes from the actions in one Stash YAML file."""
    text = _read_text(path)
    if not text:
        return {}
    yaml = _yaml_module()
    if yaml is None:
        return {}
    try:
        data = yaml.safe_load(text) or {}
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    result: Dict[str, List[str]] = {}
    for kind, (action_key, _) in _KIND_KEYS.items():
        blocks = data.get(action_key)
        if not isinstance(blocks, list):
            continue
        patterns: List[str] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            urls = block.get("url")
            if isinstance(urls, str):
                urls = [urls]
            if isinstance(urls, list):
                patterns.extend(str(item) for item in urls)
        if patterns:
            result[kind] = _dedupe(patterns)
    return result


def package_patterns(
    package_dir: Path,
    kind: str = "auto",
    site_hint: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Return URL patterns by kind for a package directory.

    YAML action URL lists are preferred because they are the patterns Stash
    actually routes on.  Manifest ``metadata`` values fill in any kind that the
    YAML does not declare.
    """
    yaml_files = sorted(package_dir.glob("*.yml"))
    if site_hint:
        preferred = package_dir / (site_hint.strip() + ".yml")
        if preferred.is_file():
            yaml_files = [preferred]
    collected: Dict[str, List[str]] = {}
    for path in yaml_files:
        for name, values in _yaml_patterns(path).items():
            collected.setdefault(name, []).extend(values)
    # A --site hint narrows the package to one YAML.  Do not merge the
    # manifest's other-site patterns back in, or kvs would default to the
    # first site in the manifest instead of the requested one.
    if not (site_hint and collected):
        manifest = _manifest_patterns(package_dir)
        for name, values in manifest.items():
            collected.setdefault(name, []).extend(values)
    collected = {name: _dedupe(values) for name, values in collected.items()}

    if kind == "all":
        merged: List[str] = []
        for name in _KIND_ORDER:
            merged.extend(collected.get(name, []))
        return {"all": _dedupe(merged)} if merged else {}
    if kind == "auto":
        for name in _KIND_ORDER:
            if collected.get(name):
                return {name: collected[name]}
        return {}
    values = collected.get(kind) or []
    return {kind: values} if values else {}


def _script_base_url(script_file: Optional[Path]) -> Optional[str]:
    if not script_file or not script_file.is_file():
        return None
    text = _read_text(script_file)
    match = re.search(
        r"^\s*(?:[A-Z][A-Z0-9_]*_)?BASE\s*=\s*[\"'](https?://[^\"']+)[\"']",
        text, re.M)
    if not match:
        return None
    base = match.group(1).strip()
    parts = urllib.parse.urlsplit(base)
    if parts.scheme and parts.netloc:
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/", "", ""))
    return None


def _host_from_pattern(pattern: str) -> Optional[str]:
    host, path, _ = _pattern_parts(pattern)
    if not host or "." not in host or host.startswith("."):
        return None
    return host


def default_index_url(patterns: Iterable[str],
                      script_file: Optional[Path] = None) -> Optional[str]:
    """Infer a home-page URL from a package script or its URL patterns."""
    base = _script_base_url(script_file)
    if base:
        return base
    hosts = []
    for pattern in patterns:
        host = _host_from_pattern(pattern)
        if host and host not in hosts:
            hosts.append(host)
    if hosts:
        # Packages that serve the same catalogue on several domains (for
        # example pornhub.com and pornhub.org) should default to the first
        # one.  Multi-site packages such as kvs can pass --site or --index.
        return f"https://{hosts[0]}/"
    return None


def _usable_patterns(patterns: Iterable[str], base_url: str) -> List[str]:
    """Drop bare site-name patterns when the index host does not match."""
    base_host = _normalise_host(urllib.parse.urlsplit(base_url).netloc)
    result = []
    for pattern in patterns:
        host = _host_from_pattern(pattern)
        if host is None:
            token = str(pattern).strip().lower().strip("/")
            if token and token not in base_host:
                continue
        result.append(pattern)
    return result


def _fetch_url(url: str, timeout: float) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "identity",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            return body.decode(charset, errors="replace")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # Optional browser impersonation helps with sites that reject the
        # urllib TLS fingerprint.  Do not auto-install curl_cffi here.
        try:
            from curl_cffi import requests as curl_requests  # type: ignore
        except ImportError:
            raise IndexFetchError(f"{url}: {exc}") from exc
        try:
            response = curl_requests.get(
                url, impersonate="chrome", timeout=timeout,
                headers={"Accept-Language": "en-US,en;q=0.9"})
            response.raise_for_status()
            return response.text
        except Exception as retry_error:  # noqa: BLE001 - report the real URL
            raise IndexFetchError(
                f"{url}: {exc}; impersonated retry: {retry_error}") from exc


def fetch_index_html(url: str, timeout: float = 20.0) -> str:
    """Fetch an index page, honouring the standard proxy environment."""
    return _fetch_url(url, timeout)


def _site_hint(argv: Sequence[str]) -> Optional[str]:
    for index, argument in enumerate(argv[:-1]):
        if argument == "--site":
            return argv[index + 1]
        if argument.startswith("--site="):
            return argument.split("=", 1)[1]
    return None


def _index_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        add_help=False,
        description=(
            "Return the content links and titles found on a site index page."
        ),
    )
    parser.add_argument(
        "--index", nargs="?", const="", metavar="URL",
        help=(
            "Scrape this index/listing URL and print JSON entries. With no "
            "URL, infer the home page from the package BASE or manifest."
        ),
    )
    parser.add_argument(
        "--index-kind", default="auto",
        choices=["auto", "all", *_KIND_ORDER],
        help="Which manifest URL patterns to accept (default: auto).",
    )
    parser.add_argument(
        "--index-limit", type=int, default=25,
        help="Maximum entries to return; 0 means no limit (default: 25).",
    )
    parser.add_argument(
        "--index-timeout", type=float, default=20.0,
        help="HTTP timeout in seconds (default: 20).",
    )
    parser.add_argument(
        "--index-jsonl", action="store_true",
        help="Print one JSON object per line instead of a JSON array.",
    )
    return parser


def run_index_cli(
    argv: Optional[Sequence[str]] = None,
    script_file: Optional[Path] = None,
    package_dir: Optional[Path] = None,
) -> Optional[int]:
    """Handle ``--index`` when present; return None for normal CLI runs.

    Every site scraper calls this before its regular argument parser, so the
    index option works alongside the existing ``--stash`` and subcommands
    without changing those parsers.
    """
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not any(argument == "--index" or argument.startswith("--index=")
               for argument in arguments):
        return None

    known, _ = _index_parser().parse_known_args(arguments)
    script_path = Path(script_file).resolve() if script_file else None
    directory = Path(package_dir) if package_dir else (
        script_path.parent if script_path else None)
    if directory is None:
        print("error: --index needs a package directory", file=sys.stderr)
        return 2

    hint = _site_hint(arguments)
    wanted = package_patterns(directory, known.index_kind, hint)
    if not wanted:
        print(
            f"error: no URL patterns found for {directory.name}", file=sys.stderr)
        return 1
    kind = next(iter(wanted))
    patterns = wanted[kind]
    requested_url = (known.index or "").strip()
    index_url = requested_url or default_index_url(patterns, script_path)
    if not index_url:
        print(
            "error: could not infer an index URL; pass one, for example "
            "'--index https://example.com/'",
            file=sys.stderr)
        return 2
    patterns = _usable_patterns(patterns, index_url)

    try:
        markup = fetch_index_html(index_url, known.index_timeout)
    except IndexFetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    limit = None if known.index_limit <= 0 else known.index_limit
    entries = extract_index_entries(
        markup, index_url, patterns, limit=limit)
    if known.index_jsonl:
        for entry in entries:
            print(json.dumps(entry, ensure_ascii=False))
    else:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
    if not entries:
        print(
            f"error: no {kind} links matched on {index_url}",
            file=sys.stderr)
        return 1
    return 0
