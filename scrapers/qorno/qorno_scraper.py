#!/usr/bin/env python3
"""Scrape Qorno metadata for Stash.

Qorno (https://www.qorno.com/) is an aggregator rather than a video host:

* A "scene" card links to ``/out/?l=<base64>`` which 302-redirects to a partner
  site (Around.xxx, XHamster partners, BigBigTits, Eporner, ...).  There is no
  Qorno-owned scene page.
* Performer pages (``/pornstar/<slug>``) and collection/search pages
  (``/category/<slug>``, ``/search/<term>``) are real, server-rendered pages.
* From some countries (Australia, the UK, ...) every content request is
  redirected to ``/age-verification``.  The gate is enforced server-side and
  cannot be unlocked with a cookie or header; it requires third-party age
  verification.  From other regions the same pages are served normally.

This script therefore:

* parses Qorno performer and listing pages into Stash performer/scene
  fragments (search results point at the Qorno ``/out/`` URL);
* implements ``sceneByURL`` by following a Qorno ``/out/`` redirect and reading
  the partner page's standard schema.org/OpenGraph metadata;
* uses curl_cffi Chrome TLS impersonation, because ordinary urllib requests to
  Cloudflare-fronted Qorno are challenged;
* supports an HTTP/SOCKS proxy through ``QORNO_PROXY`` or ``--proxy`` for
  regions where Qorno applies its age gate.  ``socks5://`` is rewritten to
  ``socks5h://`` so DNS is resolved by the proxy (important in containers).

It never downloads media files.

Standalone CLI::

    python3 qorno_scraper.py search "brandi love"
    python3 qorno_scraper.py performer https://www.qorno.com/pornstar/brandi-love
    python3 qorno_scraper.py scene 'https://www.qorno.com/out/?l=...'

Stash script-scraper mode::

    python3 qorno_scraper.py --stash sceneByURL
    python3 qorno_scraper.py --stash performerByName
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.qorno.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 40
IMPERSONATE = os.environ.get("QORNO_IMPERSONATE", "chrome")

PROXY_ENV_VARS = (
    "QORNO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)

HOSTS = ("qorno.com", "www.qorno.com")
OUT_PATH_RE = re.compile(r"^/out/?$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/pornstar/([^/]+)/?$", re.I)
RELATIVE_DATE_RE = re.compile(
    r"\b(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago\b", re.I)
DURATION_RE = re.compile(r"\b(\d{1,3}):([0-5]\d)(?::([0-5]\d))?\b")
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)

AGE_GATE_MESSAGE = (
    "Qorno returned its age-verification page instead of content. Qorno "
    "enforces this server-side for some visitor regions (for example "
    "Australia and the UK); it cannot be bypassed with a cookie or HTTP "
    "header. Run Stash from a region where Qorno serves content, or set "
    "QORNO_PROXY to an HTTP/SOCKS proxy in such a region. Use only where "
    "accessing the site is lawful."
)

CLOUDFLARE_MESSAGE = (
    "Qorno/Cloudflare did not return the page. Install curl_cffi in the "
    "Python that Stash uses (pip install curl_cffi); this scraper uses TLS "
    "impersonation, not a browser or ChromeDriver."
)


class ScraperError(RuntimeError):
    """Raised when Qorno cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class AgeVerificationError(ScraperError):
    """Raised when Qorno serves its server-side age-verification page."""


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    """Use remote DNS for SOCKS proxies inside containers."""
    text = str(value or "").strip()
    if not text:
        return None
    folded = text.casefold()
    if folded.startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if folded.startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value)
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _curl_cffi_available() -> bool:
    try:
        import curl_cffi  # noqa: F401
    except ImportError:
        return False
    return True


def _looks_like_cloudflare(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        re.search(
            r"(?is)<title>\s*(?:just a moment\.\.\.|attention required!?|"
            r"access denied)\s*</title>",
            head,
        )
        or "cf-error-details" in head
        or ("Just a moment..." in head and "challenge-platform" in head)
    )


def _looks_like_age_gate(text: str, final_url: str = "") -> bool:
    path = urllib.parse.urlsplit(final_url).path.casefold()
    if path.startswith("/age-verification"):
        return True
    head = (text or "")[:200000]
    return bool(
        re.search(r'<dialog\b[^>]*\bid\s*=\s*["\']age-verification["\']', head, re.I)
        and 'class="card ' not in head
    )


def _curl_cffi_get(url: str, proxy: Optional[str]) -> Tuple[str, str]:
    from curl_cffi import requests as curl_requests

    proxies = None
    if proxy:
        proxies = {"http": proxy, "https": proxy}

    session = curl_requests.Session(
        impersonate=IMPERSONATE, timeout=TIMEOUT, trust_env=False)
    try:
        response = session.get(
            url,
            headers={
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": f"{BASE}/",
            },
            allow_redirects=True,
            proxies=proxies,
        )
    except Exception as exc:  # curl_cffi raises its own exception hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    finally:
        session.close()

    final_url = str(getattr(response, "url", url) or url)
    if response.status_code >= 400:
        if response.status_code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_MESSAGE, status=response.status_code)
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code,
        )

    text = response.text
    if _looks_like_age_gate(text, final_url):
        raise AgeVerificationError(AGE_GATE_MESSAGE, status=response.status_code)
    if _looks_like_cloudflare(text):
        raise ScraperError(CLOUDFLARE_MESSAGE, status=response.status_code)
    return text, final_url


def _urllib_get(url: str, proxy: Optional[str]) -> Tuple[str, str]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{BASE}/",
        },
    )

    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen

    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            final_url = response.geturl() or url
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_MESSAGE, status=exc.code) from exc
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc

    text = body.decode(charset, "replace")
    if _looks_like_age_gate(text, final_url):
        raise AgeVerificationError(AGE_GATE_MESSAGE)
    if _looks_like_cloudflare(text):
        raise ScraperError(CLOUDFLARE_MESSAGE)
    return text, final_url


def http_get(url: str, proxy: Optional[str] = None) -> Tuple[str, str]:
    """GET *url* and return ``(body, final_url)`` with TLS impersonation."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    if _curl_cffi_available():
        return _curl_cffi_get(url, proxy)

    if proxy and proxy.casefold().startswith("socks"):
        raise ScraperError(
            "Qorno needs curl_cffi when a SOCKS proxy is configured. Install "
            "curl_cffi in the Python that Stash uses (pip install curl_cffi); "
            "it supports SOCKS and Chrome TLS impersonation."
        )
    return _urllib_get(url, proxy)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    return http_get(url, proxy=proxy)[0]


# ---------------------------------------------------------------------------
# General parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _attrs(tag: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for match in re.finditer(
            r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", tag):
        value = next(
            (group for group in match.groups()[1:] if group is not None), "")
        result[match.group(1).casefold()] = html.unescape(value)
    return result


def _meta(html_text: str, key: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I):
        attrs = _attrs(tag)
        name = attrs.get("property") or attrs.get("name") or ""
        if name.casefold() == key.casefold():
            value = attrs.get("content")
            if value is not None and value.strip():
                return value.strip()
    return None


def _link(html_text: str, rel: str) -> Optional[str]:
    wanted = rel.casefold()
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        attrs = _attrs(tag)
        rels = attrs.get("rel", "").casefold().split()
        if wanted in rels and attrs.get("href"):
            return attrs["href"].strip()
    return None


def _absolute(value: Any, base: str = BASE) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = f"https:{text}"
    return urllib.parse.urljoin(f"{base}/", text)


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)

    match = DURATION_RE.search(text)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3) or 0)
        if match.group(3) is None:
            return hours * 60 + minutes
        return hours * 3600 + minutes * 60 + seconds

    iso = ISO_DURATION_RE.match(text)
    if iso:
        days = int(iso.group(1) or 0)
        hours = int(iso.group(2) or 0)
        minutes = int(iso.group(3) or 0)
        seconds = float(iso.group(4) or 0)
        return int(days * 86400 + hours * 3600 + minutes * 60 + seconds)
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                "%Y/%m/%d", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_relative_date(
        value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = RELATIVE_DATE_RE.search(text)
    if not match:
        return _parse_date(text)
    amount = int(match.group(1))
    unit = match.group(2).casefold()
    reference = now or _dt.datetime.now(_dt.timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=_dt.timezone.utc)
    if unit == "second":
        delta = _dt.timedelta(seconds=amount)
    elif unit == "minute":
        delta = _dt.timedelta(minutes=amount)
    elif unit == "hour":
        delta = _dt.timedelta(hours=amount)
    elif unit == "day":
        delta = _dt.timedelta(days=amount)
    elif unit == "week":
        delta = _dt.timedelta(weeks=amount)
    elif unit == "month":
        delta = _dt.timedelta(days=amount * 30)
    else:
        delta = _dt.timedelta(days=amount * 365)
    return (reference - delta).date().isoformat()


def _dedupe(values: Iterable[Any]) -> List[Any]:
    seen = set()
    result = []
    for value in values:
        key = str(value).casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _is_qorno_url(value: Any) -> bool:
    parsed = urllib.parse.urlsplit(str(value or ""))
    host = (parsed.hostname or "").casefold()
    return host in HOSTS or host.endswith(".qorno.com")


def _is_out_url(value: Any) -> bool:
    if not _is_qorno_url(value):
        return False
    return bool(OUT_PATH_RE.match(urllib.parse.urlsplit(str(value)).path))


def decode_out_target(value: Any) -> Optional[str]:
    """Decode the base64 ``l`` parameter from a Qorno ``/out/`` URL.

    The payload is a protobuf-like frame.  The target URL is stored as a
    length-prefixed UTF-8 string, so looking for the first printable http(s)
    run is reliable and avoids depending on the framing format.
    """
    text = html.unescape(str(value or "").strip())
    parsed = urllib.parse.urlsplit(text)
    if not OUT_PATH_RE.match(parsed.path):
        return None
    params = urllib.parse.parse_qs(parsed.query)
    encoded = (params.get("l") or [""])[0]
    if not encoded:
        return None

    encoded = urllib.parse.unquote(encoded)
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        payload = base64.b64decode(padded, validate=False)
    except (ValueError, TypeError):
        return None

    match = re.search(rb"https?://[\x21-\x7e]+", payload)
    if not match:
        return None
    target = match.group(0).decode("utf-8", "replace")
    # The frame may append a printable delimiter in rare payloads.  Trim at a
    # comma that is not part of a query string is unsafe, so only trim obvious
    # trailing punctuation that cannot end a real URL.
    return target.rstrip(".,;")


def _card_blocks(html_text: str) -> List[str]:
    starts = []
    for match in re.finditer(r"<div\b[^>]*>", html_text, re.I):
        attrs = _attrs(match.group(0))
        if "card" in attrs.get("class", "").casefold().split():
            starts.append(match.start())
    blocks = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(html_text)
        blocks.append(html_text[start:end])
    return blocks


def _card_to_scene(block: str, now: Optional[_dt.datetime] = None) -> Optional[Dict[str, Any]]:
    public_id = None
    id_match = re.search(r'data-public-id\s*=\s*["\']([^"\']+)', block, re.I)
    if id_match:
        public_id = id_match.group(1).strip()

    out_href = None
    title = ""
    for match in re.finditer(r"<a\b[^>]*>", block, re.I):
        attrs = _attrs(match.group(0))
        href = attrs.get("href", "")
        if href.startswith("/out/"):
            if out_href is None:
                out_href = href
            if attrs.get("title"):
                title = attrs["title"]
            if "item-title" in attrs.get("class", ""):
                break

    if not title:
        title_match = re.search(
            r'class="[^"]*item-title[^"]*"[^>]*>(.*?)</a>', block, re.S | re.I)
        if title_match:
            title = _clean_text(title_match.group(1))
    title = _clean_text(title)
    if not title or not out_href:
        return None

    url = _absolute(out_href)
    if not url:
        return None
    target = decode_out_target(url)

    image = None
    for tag in re.findall(r"<img\b[^>]*>", block, re.I):
        attrs = _attrs(tag)
        classes = attrs.get("class", "").casefold()
        if "item-image" in classes and attrs.get("src"):
            image = _absolute(attrs["src"])
            break
    if not image:
        image = _absolute(_meta(block, "og:image"))

    duration = None
    meta_start = block.find("item-meta-container")
    if meta_start >= 0:
        meta_chunk = block[meta_start:meta_start + 3000]
        durations = DURATION_RE.findall(meta_chunk)
        if durations:
            hours, minutes, seconds = durations[-1]
            duration = (
                int(hours) * 3600 + int(minutes) * 60 + int(seconds or 0)
                if seconds else int(hours) * 60 + int(minutes)
            )

    studio = None
    date_text = None
    for match in re.finditer(r"<a\b[^>]*>.*?</a>|<span\b[^>]*>.*?</span>",
                             block, re.S | re.I):
        tag_text = match.group(0)
        if tag_text.startswith("<span"):
            attrs = _attrs(re.match(r"<span\b([^>]*)>", tag_text, re.S | re.I).group(1))
            classes = attrs.get("class", "").casefold()
            if "item-source" in classes:
                text = _clean_text(tag_text)
                if text.casefold().endswith("ago") or _parse_date(text):
                    date_text = text
            continue
        attrs = _attrs(re.match(r"<a\b([^>]*)>", tag_text, re.S | re.I).group(1))
        classes = attrs.get("class", "").casefold()
        if "item-source" in classes and attrs.get("href", "").startswith("/source/"):
            name = _clean_text(tag_text)
            if name:
                studio = {
                    "name": name,
                    "url": _absolute(attrs.get("href")) or "",
                }

    performers = []
    for match in re.finditer(r"<a\b[^>]*>.*?</a>", block, re.S | re.I):
        attrs = _attrs(re.match(r"<a\b([^>]*)>", match.group(0), re.S | re.I).group(1))
        classes = attrs.get("class", "").casefold()
        if "pornstar-label" not in classes:
            continue
        name = _clean_text(attrs.get("title") or match.group(1))
        if name:
            performers.append({"name": name})

    tags = []
    for match in re.finditer(r"<a\b[^>]*>.*?</a>", block, re.S | re.I):
        attrs = _attrs(re.match(r"<a\b([^>]*)>", match.group(0), re.S | re.I).group(1))
        href = attrs.get("href", "")
        if href.startswith("/tag/"):
            name = _clean_text(match.group(1))
            if name:
                tags.append({"name": name})

    scene: Dict[str, Any] = {
        "title": title,
        "url": url,
        "image": image,
        "duration": duration,
        "date": _parse_relative_date(date_text, now=now),
        "studio": studio,
        "performers": _dedupe(performers),
        "tags": _dedupe(tags),
    }
    if target:
        # Useful for diagnostics/CLI; Stash ignores unknown keys but we do not
        # put this in the fragment to keep the payload clean.
        scene["_target_url"] = target
    if public_id:
        scene["_qorno_id"] = public_id
    return _without_empty(scene)


def parse_scene_list(
        html_text: str,
        now: Optional[_dt.datetime] = None,
        limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Parse Qorno cards from a search/category/performer listing page."""
    if _looks_like_age_gate(html_text):
        raise AgeVerificationError(AGE_GATE_MESSAGE)
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for block in _card_blocks(html_text):
        scene = _card_to_scene(block, now=now)
        if not scene:
            continue
        key = scene.get("_qorno_id") or scene.get("url")
        if key in seen:
            continue
        seen.add(key)
        scene.pop("_qorno_id", None)
        scene.pop("_target_url", None)
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break
    return scenes


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a Qorno ``/pornstar/<slug>`` page."""
    if _looks_like_age_gate(html_text):
        raise AgeVerificationError(AGE_GATE_MESSAGE)
    if _is_qorno_url(url) and not PERFORMER_PATH_RE.match(
            urllib.parse.urlsplit(url).path):
        raise ScraperError(f"Not a Qorno performer page: {url}")

    h1_match = re.search(r"<h1\b[^>]*>(.*?)</h1>", html_text, re.S | re.I)
    if not h1_match:
        raise ScraperError("Not a Qorno performer page (no h1)")

    h1_html = h1_match.group(1)
    spans = re.findall(r"<span\b[^>]*>(.*?)</span>", h1_html, re.S | re.I)
    name = _clean_text(spans[0]) if spans else _clean_text(h1_html)
    if not name:
        raise ScraperError("Qorno performer page has no name")

    canonical = _link(html_text, "canonical") or url
    performer = {
        "name": name,
        "url": _absolute(canonical) or url,
    }

    # Qorno does not publish bios or performer photos.  If it starts doing so,
    # only copy fields that are actually present rather than inventing them.
    image = _meta(html_text, "og:image")
    if image:
        performer["image"] = _absolute(image)

    details = _meta(html_text, "og:description")
    if details and not re.search(r"QORNO\.COM Is The Nr\.? 1", details, re.I):
        performer["details"] = details

    return _without_empty(performer)


# ---------------------------------------------------------------------------
# Target-page metadata (Qorno /out/ redirects)
# ---------------------------------------------------------------------------


def _iter_json_objects(value: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _iter_json_objects(item)
        for key in ("mainEntity", "itemListElement"):
            child = value.get(key)
            if isinstance(child, list):
                for item in child:
                    yield from _iter_json_objects(item)
            elif isinstance(child, dict):
                yield from _iter_json_objects(child)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_json_objects(item)


def _video_object(html_text: str) -> Optional[Dict[str, Any]]:
    for match in re.finditer(
            r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', html_text, re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        for obj in _iter_json_objects(data):
            types = obj.get("@type")
            if isinstance(types, str):
                types = [types]
            if not isinstance(types, list):
                continue
            folded = {str(item).casefold() for item in types}
            if folded & {"videoobject", "movie", "clip"}:
                return obj
    return None


def _jsonld_names(value: Any) -> List[str]:
    names: List[str] = []
    values = value if isinstance(value, list) else [value]
    for item in values:
        if isinstance(item, str):
            name = _clean_text(item)
        elif isinstance(item, dict):
            name = _clean_text(item.get("name"))
        else:
            name = ""
        if name:
            names.append(name)
    return names


def _parse_target_scene(
        html_text: str,
        final_url: str,
        requested_url: Optional[str] = None,
) -> Dict[str, Any]:
    if _looks_like_age_gate(html_text, final_url):
        raise AgeVerificationError(AGE_GATE_MESSAGE)

    video = _video_object(html_text) or {}

    title = _clean_text(video.get("name")) or _clean_text(_meta(html_text, "og:title"))
    if not title:
        title_match = re.search(r"<title\b[^>]*>(.*?)</title>", html_text, re.S | re.I)
        title = _clean_text(title_match.group(1)) if title_match else ""
    site_name_hint = _clean_text(_meta(html_text, "og:site_name"))
    if site_name_hint:
        title = re.sub(
            r"\s*[|\-–—]\s*" + re.escape(site_name_hint) + r"\s*$",
            "", title, flags=re.I).strip()
    title = re.sub(
        r"\s*[|\-–—]\s*(?:BigBigTits|FapNFuck|Around\.xxx|Eporner|XHamster)"
        r"(?:\.com)?\s*$", "", title, flags=re.I).strip()
    if not title:
        raise ScraperError("Target page has no title")

    description = _clean_text(video.get("description"))
    if not description:
        description = _clean_text(_meta(html_text, "og:description"))
    if not description:
        description = _clean_text(_meta(html_text, "description"))
    raw_description = description
    if description and (
            description.casefold() == title.casefold()
            or re.search(r"See how this video ranks", description, re.I)):
        description = ""

    image = None
    thumbnails = video.get("thumbnailUrl") or video.get("thumbnail")
    if isinstance(thumbnails, str):
        image = thumbnails
    elif isinstance(thumbnails, list) and thumbnails:
        image = thumbnails[0]
    if not image:
        image = _meta(html_text, "og:image") or _meta(html_text, "twitter:image")
    image = _absolute(image, final_url)

    date = _parse_date(video.get("uploadDate")) or _parse_date(
        _meta(html_text, "video:release_date")) or _parse_date(
        _meta(html_text, "article:published_time"))
    duration = _parse_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(html_text, "video:duration"))

    tags: List[Dict[str, str]] = []
    genres = video.get("genre")
    if isinstance(genres, str):
        genres = [genres]
    for genre in genres or []:
        name = _clean_text(genre)
        if name:
            tags.append({"name": name})
    keywords = video.get("keywords")
    if isinstance(keywords, str):
        keywords = re.split(r"[,;]", keywords)
    for keyword in keywords or []:
        name = _clean_text(keyword)
        if name:
            tags.append({"name": name})
    meta_keywords = _meta(html_text, "keywords")
    if meta_keywords:
        for keyword in re.split(r"[,;]", meta_keywords):
            name = _clean_text(keyword)
            if name:
                tags.append({"name": name})
    tags = _dedupe(tags)

    performers: List[Dict[str, str]] = []
    for key in ("actor", "actors"):
        for name in _jsonld_names(video.get(key)):
            performers.append({"name": name})
    if not performers and raw_description:
        for match in re.finditer(
                r"\bStarring\s+([A-Z][\w'’\-]+(?:\s+[A-Z][\w'’\-]+){0,4})\b",
                raw_description):
            performers.append({"name": _clean_text(match.group(1))})
    if not performers:
        for match in re.finditer(r"<a\b[^>]*>.*?</a>", html_text, re.S | re.I):
            anchor = re.match(r"<a\b([^>]*)>", match.group(0), re.S | re.I)
            attrs = _attrs(anchor.group(1))
            href = attrs.get("href", "")
            classes = attrs.get("class", "").casefold()
            if not re.search(r"/(?:pornstar|pornstars|model|models|actor|actors)/",
                             href, re.I):
                continue
            if "pornstar" not in classes and "model" not in classes and "actor" not in classes:
                continue
            name = _clean_text(attrs.get("title") or match.group(1))
            if name:
                performers.append({"name": name})
    performers = _dedupe(performers)

    studio_name = _clean_text(_meta(html_text, "og:site_name"))
    if not studio_name:
        publisher = video.get("publisher")
        if isinstance(publisher, dict):
            studio_name = _clean_text(publisher.get("name"))
    if not studio_name:
        studio_name = (urllib.parse.urlsplit(final_url).hostname or "").replace("www.", "")
    studio = {"name": studio_name} if studio_name else None

    scene: Dict[str, Any] = {
        "title": title,
        "details": description,
        "url": requested_url or final_url,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(scene)


def fetch_scene_url(url: str) -> Dict[str, Any]:
    """Follow a Qorno ``/out/`` URL and read the partner page metadata."""
    text, final_url = http_get(url)
    return _parse_target_scene(text, final_url, requested_url=url)


# ---------------------------------------------------------------------------
# Site actions
# ---------------------------------------------------------------------------


def performer_slug(name: Any) -> str:
    text = _clean_text(name).casefold()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    parsed = urllib.parse.urlsplit(text if "://" in text else "")
    if parsed.hostname:
        if not _is_qorno_url(text):
            raise ScraperError(f"Not a Qorno performer URL: {value!r}")
        if PERFORMER_PATH_RE.match(parsed.path):
            # Qorno serves /pornstar/<slug> but 404s the trailing-slash form.
            return urllib.parse.urlunsplit(
                ("https", "www.qorno.com", parsed.path.rstrip("/"), "", ""))
        raise ScraperError(f"Not a Qorno performer URL: {value!r}")
    slug = performer_slug(text)
    if not slug:
        raise ScraperError("Performer name is empty")
    return f"{BASE}/pornstar/{slug}"


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    text, final_url = http_get(url)
    if not PERFORMER_PATH_RE.match(urllib.parse.urlsplit(final_url).path):
        raise ScraperError(f"Not a Qorno performer page: {final_url}")
    return parse_performer(text, final_url)


def search_scenes(
        query: Any, limit: int = 20, now: Optional[_dt.datetime] = None) -> List[Dict[str, Any]]:
    text = _clean_text(query)
    if not text:
        return []
    url = f"{BASE}/search/{urllib.parse.quote(text, safe='')}"
    body, _final_url = http_get(url)
    return parse_scene_list(body, now=now, limit=limit)


def search_performers(query: Any, limit: int = 20) -> List[Dict[str, Any]]:
    name = _clean_text(query)
    if not name:
        return []

    # Qorno exposes stable performer pages.  Try the direct slug first, then
    # fall back to the site search, which redirects an exact performer query
    # to /pornstar/<slug>.
    candidates = []
    try:
        candidates.append(fetch_performer(name))
    except ScraperError as exc:
        if exc.status not in (404, None):
            raise

    if not candidates:
        url = f"{BASE}/search/{urllib.parse.quote(name, safe='')}"
        try:
            body, final_url = http_get(url)
        except ScraperError:
            body, final_url = "", ""
        if body and PERFORMER_PATH_RE.match(urllib.parse.urlsplit(final_url).path):
            candidates.append(parse_performer(body, final_url))

    results = []
    seen = set()
    for performer in candidates:
        key = performer.get("url") or performer.get("name")
        if key in seen:
            continue
        seen.add(key)
        results.append(performer)
        if len(results) >= limit:
            break
    return results


def _filename_from_payload(payload: Dict[str, Any]) -> str:
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return str(files[0].get("path") or "")
    return ""


def _query_from_payload(payload: Dict[str, Any]) -> str:
    title = _clean_text(payload.get("title"))
    if title:
        return title
    filename = _filename_from_payload(payload)
    if filename:
        return os.path.splitext(os.path.basename(filename))[0]
    return _clean_text(payload.get("name"))


def pick_best_scene(
        scenes: List[Dict[str, Any]], query: str) -> Optional[Dict[str, Any]]:
    if not scenes:
        return None
    wanted = _clean_text(query).casefold()
    if not wanted:
        return scenes[0]
    for scene in scenes:
        if _clean_text(scene.get("title")).casefold() == wanted:
            return scene
    for scene in scenes:
        title = _clean_text(scene.get("title")).casefold()
        if title.startswith(wanted) or wanted.startswith(title):
            return scene
    wanted_tokens = set(re.findall(r"[a-z0-9]+", wanted))
    best = scenes[0]
    best_score = -1
    for scene in scenes:
        tokens = set(re.findall(r"[a-z0-9]+", _clean_text(scene.get("title")).casefold()))
        score = len(wanted_tokens & tokens)
        if score > best_score:
            best_score = score
            best = scene
    return best


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "")
    should_fetch = bool(url) and (
        _is_out_url(url)
        or (re.match(r"^https?://", url, re.I) and not _is_qorno_url(url))
    )
    if should_fetch:
        try:
            return fetch_scene_url(url)
        except ScraperError:
            # A stored Qorno listing URL is not a scene page; fall through to
            # search by the fragment title instead of returning a broken URL.
            pass

    query = _query_from_payload(payload)
    if not query:
        return {}
    scenes = search_scenes(query, limit=20)
    best = pick_best_scene(scenes, query)
    return best or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene_url(str(payload.get("url") or ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return search_performers(name, limit=20)

    if action == "performerByFragment":
        url = str(payload.get("url") or "")
        if url and PERFORMER_PATH_RE.match(urllib.parse.urlsplit(url).path):
            return fetch_performer(url)
        name = str(payload.get("name") or "")
        performers = search_performers(name, limit=1)
        return performers[0] if performers else {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.query, limit=args.limit)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0 if results else 1


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.query), indent=2, ensure_ascii=False))
    return 0


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene_url(args.url), indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape qorno.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: QORNO_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByQueryFragment", "sceneByFragment",
            "performerByURL", "performerByName", "performerByFragment",
        ],
        help="Read a Stash JSON fragment from stdin and write JSON to stdout",
    )
    subparsers = parser.add_subparsers(dest="command")
    search = subparsers.add_parser("search", help="Search Qorno scene listings")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = subparsers.add_parser("performer", help="Fetch a performer page")
    performer.add_argument("query")
    performer.set_defaults(func=_cmd_performer)

    scene = subparsers.add_parser("scene", help="Follow a /out/ scene URL")
    scene.add_argument("url")
    scene.set_defaults(func=_cmd_scene)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
    args = build_parser().parse_args(argv)
    if args.proxy:
        _proxy_override = args.proxy

    if args.stash:
        try:
            payload = json.load(sys.stdin)
        except ValueError as exc:
            print(f"Invalid Stash JSON: {exc}", file=sys.stderr)
            return 1
        search_action = args.stash.endswith("ByName")
        try:
            result = stash_action(args.stash, payload if isinstance(payload, dict) else {})
        except Exception as exc:  # keep Stash batches alive on scraper failures
            print(str(exc), file=sys.stderr)
            result = [] if search_action else {}
        if result is None:
            result = [] if search_action else {}
        json.dump(_stash_result(result), sys.stdout, ensure_ascii=False)
        sys.stdout.write("\n")
        return 0

    func = getattr(args, "func", None)
    if not func:
        build_parser().print_help()
        return 1
    try:
        return func(args)
    except ScraperError as exc:
        print(str(exc), file=sys.stderr)
        return 1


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


if __name__ == "__main__":
    raise SystemExit(main())
