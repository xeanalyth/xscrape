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
_BADGE_RE = re.compile(
    r"(?i)^(?:"
    r"\d{1,2}:\d{2}(?::\d{2})?"
    r"|\d{3,4}p"
    r"|\d{2,4}x\d{2,4}"
    r"|[48]k|fhd|uhd|hd|full\s*hd|premium|cc"
    r")$"
)
_LEADING_BADGE_RE = re.compile(
    r"(?i)^\s*(?:"
    r"\d{1,2}:\d{2}(?::\d{2})?"
    r"|\d{3,4}p"
    r"|\d{2,4}x\d{2,4}"
    r"|[48]k|fhd|uhd|hd|full\s*hd"
    r")\s*[-–—:|]?\s*"
)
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
    "action", "trace",
}
_GENERIC_TITLES = {
    "click here", "image", "photo", "play", "thumb", "thumbnail", "video",
    "watch", "watch now",
}
_CODE_TITLE_MARKERS = (
    "(function", "=>", "document.", "window.", "var ", "const ", "let ",
    "function(", "try{", "catch{",
)
_GENERIC_TITLE_MARKERS = (
    "advertisement", "this is an ad", "sponsored", "placeholder",
)
# Path segments used by listing/navigation pages.  These are filtered for
# scene index pages so a broad package URL pattern such as "xhamster" does not
# turn the site menu into fake scenes.  Performer/group lookups keep them.
_LISTING_SEGMENTS = {
    "best", "categories", "category", "c", "channels", "channel", "community",
    "galleries", "gallery", "latest", "liked", "live", "models", "model", "my", "new",
    "p", "photos", "pics", "popular", "pornstars", "pornstar", "random",
    "red", "shorts", "sponsor", "tags", "tag", "top", "trending", "videos",
    "videos-i-like", "watch-history", "watch-later", "weekly",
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


def _boundary_ok(tail: str, pattern: str) -> bool:
    """Require a token boundary after a pattern that ends in a word character.

    This keeps ``xvideos.com/video`` from matching ``/videos-i-like`` while
    still accepting ``/video.abc`` and ``/video/123``.
    """
    if not tail:
        return False
    last = str(pattern or "").rstrip()[-1:]
    if last.isalnum() or last == "_":
        return not (tail[:1].isalnum() or tail[:1] == "_")
    return True


def _looks_like_content_url(url: str, pattern: str) -> bool:
    """Reject a match that stops at the site root or a bare listing prefix."""
    lowered_url = url.lower()
    lowered_pattern = str(pattern or "").lower()
    if not lowered_pattern:
        return False

    tail: Optional[str] = None
    if lowered_pattern in lowered_url:
        tail = lowered_url.split(lowered_pattern, 1)[1]
        if not _boundary_ok(tail, lowered_pattern):
            return False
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
        if not _boundary_ok(tail, prefix):
            return False

    if tail is None:
        return False
    if tail.startswith("?"):
        return bool(tail[1:].strip("/"))
    return bool(tail.split("?", 1)[0].strip("/"))


def matching_pattern(url: str, patterns: Iterable[str]) -> Optional[str]:
    """Return the first package URL pattern that *url* satisfies."""
    for pattern in patterns:
        if _looks_like_content_url(url, pattern):
            return str(pattern)
    return None


def matches_url_pattern(url: str, patterns: Iterable[str]) -> bool:
    """Return True when *url* is a content URL for one of *patterns*."""
    return matching_pattern(url, patterns) is not None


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


def _strip_badges(value: str) -> str:
    """Remove leading/trailing duration and resolution badges from a card."""
    text = _clean_text(value)
    previous = None
    while text and text != previous:
        previous = text
        text = _LEADING_BADGE_RE.sub("", text)
        parts = text.rsplit(None, 1)
        if len(parts) == 2 and _BADGE_RE.match(parts[1]):
            text = parts[0].rstrip(" -–—:|")
    return text.strip()


def _is_badge(value: str) -> bool:
    return bool(_BADGE_RE.match(_clean_text(value)))


class _AnchorParser(HTMLParser):
    """Collect anchors with their visible text and useful title attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: List[Dict[str, Any]] = []
        self._stack: List[Dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attributes = {key.lower(): (value or "") for key, value in attrs}
        tag = tag.lower()
        if tag == "a" and "href" in attributes:
            anchor = {
                "href": attributes.get("href", ""),
                "text": [],
                "titles": [],
                "alts": [],
            }
            self._stack.append(anchor)
            self._add_title_attributes(anchor, attributes)
            return
        if not self._stack:
            return
        anchor = self._stack[-1]
        self._add_title_attributes(anchor, attributes)
        if tag == "img":
            alt = _clean_text(attributes.get("alt"))
            if alt:
                anchor["alts"].append(alt)

    @staticmethod
    def _add_title_attributes(anchor: Dict[str, Any],
                              attributes: Dict[str, str]) -> None:
        for key in ("title", "data-title", "data-original-title", "aria-label"):
            value = _clean_text(attributes.get(key))
            if value:
                anchor["titles"].append(value)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._stack:
            anchor = self._stack.pop()
            self.anchors.append(anchor)

    def handle_data(self, data: str) -> None:
        if self._stack and data.strip():
            self._stack[-1]["text"].append(data)


def _looks_like_code(value: str) -> bool:
    lowered = value.lower()
    if len(value) > 300:
        return True
    if any(marker in lowered for marker in _CODE_TITLE_MARKERS):
        return True
    return bool(re.search(r"[{};`]", value))


def _anchor_title(anchor: Dict[str, Any]) -> str:
    """Pick a real title instead of a duration/resolution card badge."""
    candidates: List[str] = []
    for value in anchor.get("titles") or []:
        candidates.append(_strip_badges(value))
    for value in anchor.get("alts") or []:
        candidates.append(_strip_badges(value))
    text_parts = [_clean_text(part) for part in anchor.get("text") or []]
    candidates.append(_strip_badges(" ".join(text_parts)))
    candidates.extend(_strip_badges(part) for part in text_parts)

    usable = [
        candidate for candidate in candidates
        if candidate and not _is_badge(candidate)
        and not _looks_like_code(candidate)
        and candidate.lower() not in _GENERIC_TITLES
        and not any(marker in candidate.lower()
                    for marker in _GENERIC_TITLE_MARKERS)
        and re.search(r"[A-Za-z]", candidate)
    ]
    if usable:
        return max(usable, key=len)
    return ""


def extract_index_entries(
    markup: str,
    base_url: str,
    patterns: Sequence[str],
    *,
    limit: Optional[int] = None,
    kind: str = "scene",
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
        path_segments = [
            segment.lower() for segment in parts.path.split("/") if segment
        ]
        if not path_segments:
            continue
        query_keys = {
            key.lower()
            for key, _ in urllib.parse.parse_qsl(
                parts.query, keep_blank_values=True)
        }
        if query_keys & _NAVIGATION_QUERY_KEYS:
            continue
        pattern = matching_pattern(absolute, patterns)
        if pattern is None:
            continue
        blocked_segments = _NAVIGATION_SEGMENTS
        if kind not in {"performer", "group", "gallery", "image"}:
            blocked_segments = blocked_segments | _LISTING_SEGMENTS
        pattern_path = _pattern_parts(pattern)[1]
        pattern_segments = [
            segment.lower() for segment in pattern_path.split("/") if segment
        ]
        if pattern_segments and path_segments[:len(pattern_segments)] == pattern_segments:
            path_segments = path_segments[len(pattern_segments):]
        if set(path_segments) & blocked_segments:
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


def _manifest_metadata(package_dir: Path) -> Dict[str, Any]:
    """Read the manifest's ``metadata`` mapping.

    The simple fallback covers ``*_urls`` lists and ``index_url`` when PyYAML
    is not installed in the runtime.
    """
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
            return metadata

    result: Dict[str, Any] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        match = re.match(r"^  ([A-Za-z0-9_]+):\s*(.*)$", line)
        if match:
            key, value = match.group(1), match.group(2).strip()
            current = key
            if value:
                result[key] = value.strip("\"'")
            else:
                result.setdefault(key, [])
            continue
        if current and re.match(r"^  - ", line):
            if not isinstance(result.get(current), list):
                result[current] = []
            result[current].append(line.split("-", 1)[1].strip())
        elif line.strip() and not line.startswith(" "):
            current = None
    return result


def _manifest_patterns(package_dir: Path) -> Dict[str, List[str]]:
    """Read ``metadata.*_urls`` values from a package manifest."""
    metadata = _manifest_metadata(package_dir)
    return {
        kind: _dedupe(metadata.get(key) or [])
        for kind, (_, key) in _KIND_KEYS.items()
        if isinstance(metadata.get(key), list)
    }


def manifest_index_url(package_dir: Path) -> Optional[str]:
    """Return an optional manifest ``metadata.index_url`` override."""
    value = _manifest_metadata(package_dir).get("index_url")
    if isinstance(value, str) and value.strip():
        return value.strip().strip("\"'")
    return None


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
    # manifest's other-site patterns back in, or a multi-site package would
    # default to the first site in the manifest instead of the requested one.
    if not (site_hint and collected):
        manifest = _manifest_patterns(package_dir)
        for name, values in manifest.items():
            collected.setdefault(name, []).extend(values)
    collected = {name: _dedupe(values) for name, values in collected.items()}

    # ``metadata.index_urls`` lets a package use narrower patterns for its
    # index page than Stash needs for URL routing.  It applies to scene/auto
    # lookups only; performer/group/gallery keep their action patterns.
    index_urls = _manifest_metadata(package_dir).get("index_urls")
    if (kind in {"scene", "auto"} and isinstance(index_urls, list)
            and index_urls):
        return {"scene": _dedupe(str(item) for item in index_urls)}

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
        # one.  Multi-site packages can pass --site or --index.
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


def kvs_index_entries(
    fetch_json: Any,
    url_builder: Any,
    base_url: str,
    limit: Optional[int],
    kind: str = "scene",
) -> List[Dict[str, str]]:
    """Return the latest scenes from a KVS ``videos2`` JSON listing.

    ``fetch_json`` is the site scraper's own JSON helper (so it keeps that
    site's proxy/cookie handling) and ``url_builder`` turns a video object into
    the site's canonical scene URL.
    """
    if kind not in {"scene", "auto", "all"}:
        return []
    count = max(1, min(int(limit or 20), 100))
    url = (
        f"{base_url}/api/json/videos2/86400/str/latest-updates/{count}/"
        "..1.all....json"
    )
    data = fetch_json(url)
    videos = data.get("videos") if isinstance(data, dict) else None
    if not isinstance(videos, list):
        return []
    entries = []
    seen = set()
    for video in videos:
        if not isinstance(video, dict):
            continue
        scene_url = str(url_builder(video) or "").strip()
        title = str(video.get("title") or "").strip()
        if not scene_url or not title or scene_url in seen:
            continue
        seen.add(scene_url)
        entries.append({"url": scene_url, "title": title})
    return entries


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
    entries_provider: Optional[Any] = None,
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
    index_url = (requested_url or manifest_index_url(directory)
                 or default_index_url(patterns, script_path))
    if not index_url:
        print(
            "error: could not infer an index URL; pass one, for example "
            "'--index https://example.com/'",
            file=sys.stderr)
        return 2
    patterns = _usable_patterns(patterns, index_url)

    limit = None if known.index_limit <= 0 else known.index_limit
    if entries_provider is not None:
        try:
            entries = entries_provider(
                index_url, known.index_timeout, limit, kind)
        except Exception as exc:  # noqa: BLE001 - report site errors plainly
            print(f"error: {exc}", file=sys.stderr)
            return 1
        entries = [entry for entry in entries or [] if entry.get("url")]
        if limit:
            entries = entries[:limit]
    else:
        try:
            markup = fetch_index_html(index_url, known.index_timeout)
        except IndexFetchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        entries = extract_index_entries(
            markup, index_url, patterns, limit=limit, kind=kind)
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
