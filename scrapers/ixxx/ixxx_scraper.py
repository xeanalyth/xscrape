#!/usr/bin/env python3
"""Scrape scene and performer metadata from ixxx.com.

iXXX is an aggregator: category, search and performer pages show video cards
whose play link is an ``/out/?l=...`` redirect to the original source site.
The redirect payload contains the target URL.  Scene URLs that point directly
at iXXX itself (legacy ``/video/``, ``/v/``, ``/watch/`` and ``/embed/``
paths) are parsed as normal pages with JSON-LD, OpenGraph, ``<source>`` tags
and JavaScript player data.

The site is behind a server-side age gate.  From an unverified network every
content path (including the homepage, categories and performer pages) returns
``302 /age-verification`` and deletes the ``ageVerification`` cookie.  The page
offers AgeGO, AgeVerif and Yoti.  There is no static cookie or header bypass:
the server checks a provider-issued verification, not a client-side flag.  A
verified browser cookie can be supplied in ``IXXX_COOKIE``; the exact gate
behaviour is documented in ``README.md``.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or an array of fragments)
  to stdout.

Chrome TLS impersonation is provided by ``curl_cffi`` when it is installed
(``pip install curl_cffi``).  A ``curl`` subprocess is used as a SOCKS fallback
so the scraper still works in the Stash container when ``curl_cffi`` is not on
that interpreter's path.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import difflib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Sequence

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.cookies import CookieStore
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field

BASE = "https://www.ixxx.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 40
IMPERSONATE = os.environ.get("IXXX_IMPERSONATE", "chrome")
PROXY_ENV_VARS = (
    "IXXX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
COOKIE_ENV_VARS = ("IXXX_COOKIE", "IXXX_COOKIES")

AGE_GATE_ERROR = (
    "iXXX requires age verification from this network. The request was "
    "redirected to https://www.ixxx.com/age-verification and the server sent "
    "ageVerification=deleted. This is a server-side gate backed by AgeGO, "
    "AgeVerif or Yoti; static cookies such as ageVerification=1, agego_aver, "
    "discl, noagvf, over18, bot user agents and X-Forwarded-For do not bypass "
    "it. Complete verification in a browser, then pass the resulting cookie "
    "as IXXX_COOKIE (for example IXXX_COOKIE='ageVerification=...') and set "
    "IXXX_PROXY if the gate is location-based."
)

CLOUDFLARE_ERROR = (
    "iXXX returned a Cloudflare challenge or a 403/429/503 response. Install "
    "curl_cffi in the Python that Stash uses (pip install curl_cffi) and "
    "retry; this scraper uses TLS impersonation, not a browser. If a SOCKS "
    "proxy is configured, install curl as the fallback."
)

LOCALE_PREFIX = r"(?:[a-z]{2}(?:-[a-z]{2})?/)?"
SCENE_PATH_RE = re.compile(
    rf"^/{LOCALE_PREFIX}(?:video|videos|v|watch|embed)/([^/?#]+)", re.I)
PERFORMER_PATH_RE = re.compile(
    rf"^/{LOCALE_PREFIX}pornstar(?:-gay|-shemale)?/([^/?#]+)/?", re.I)
OUT_PATH_RE = re.compile(rf"^/{LOCALE_PREFIX}out/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:i\s*xxx\b\s*(?:[.\-]?\s*(?:com|net|org))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
SITE_SUFFIX_RE = re.compile(
    r"\s*[-\u2013|]\s*(?:i\s*xxx(?:\.(?:com|net|org))?"
    r"|xxx\s+videos?|porn\s+videos?)\s*$",
    re.IGNORECASE,
)

_URL_RE = re.compile(
    r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
_B64_PREFIX_RE = re.compile(
    r"(?:aHR0cHM6|aHR0cDov|aHR0cDovLw)[A-Za-z0-9+/=_-]+")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)

    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _cookie_store() -> CookieStore:
    return CookieStore()


def _cookie_header(url: Optional[str] = None) -> Optional[str]:
    target = url or BASE
    store = _cookie_store()
    value = store.seed_from_env(COOKIE_ENV_VARS, target)
    if value:
        return value
    return store.header(target)


def _headers(url: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    cookie = _cookie_header(url)
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _looks_like_cloudflare(text: str) -> bool:
    head = (text or "")[:20000]
    return bool(
        re.search(
            r"(?is)<title>\s*(?:just a moment\.\.\.|attention required!?|"
            r"access denied)\s*</title>",
            head,
        )
        or "cf-error-details" in head
        or ("Just a moment..." in head and "challenge-platform" in head)
    )


def _is_age_gate(text: str, final_url: Optional[str] = None) -> bool:
    path = urllib.parse.urlsplit(final_url or "").path.casefold()
    if path.endswith("/age-verification"):
        return True
    head = (text or "")[:40000]
    return bool(
        re.search(r'id=["\']age-verification["\']', head, re.I)
        or "age-verification-title" in head
        or re.search(r'<html\b[^>]*\bbody-locked\b', head, re.I)
        or (
            "agego-config" in head
            and "age-verification" in head
            and "Please verify your age" in head
        )
        or re.search(
            r'http-equiv=["\']refresh["\'][^>]+age-verification', head, re.I)
    )


def _raise_for_response(text: str, final_url: Optional[str], status: int) -> str:
    if _looks_like_cloudflare(text):
        raise ScraperError(CLOUDFLARE_ERROR, status=status)
    if _is_age_gate(text, final_url):
        raise ScraperError(AGE_GATE_ERROR, status=status)
    return text


def _curl_cffi_available() -> bool:
    try:
        import curl_cffi  # noqa: F401
    except ImportError:
        return False
    return True


def _curl_cffi_text(url: str, proxy: Optional[str]) -> str:
    from curl_cffi import requests as curl_requests

    kwargs: Dict[str, Any] = {
        "impersonate": IMPERSONATE,
        "timeout": TIMEOUT,
        "headers": _headers(url),
        "allow_redirects": True,
    }
    if proxy:
        # curl/libcurl treats socks5:// as local DNS and can fail in
        # containers; socks5h:// asks the proxy to resolve the hostname.
        if proxy.casefold().startswith("socks5://"):
            proxy = "socks5h://" + proxy[len("socks5://"):]
        kwargs["proxies"] = {"http": proxy, "https": proxy}

    try:
        response = curl_requests.get(url, **kwargs)
    except Exception as exc:  # curl_cffi raises its own exception hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc

    _cookie_store().update_from_url(
        url, cookies=getattr(response, "cookies", None))
    text = response.text
    if response.status_code >= 400:
        if response.status_code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_ERROR, status=response.status_code)
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code,
        )
    return _raise_for_response(text, response.url, response.status_code)


def _curl_text(url: str, proxy: Optional[str]) -> str:
    """Fetch with the curl binary; used for SOCKS when curl_cffi is absent."""
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
    ]
    cookie = _cookie_header(url)
    if cookie:
        cmd.extend(["-H", f"Cookie: {cookie}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required for a SOCKS proxy fallback; install curl or "
            "unset IXXX_PROXY/HTTPS_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        if proc.returncode in (22, 28) and "403" in detail:
            raise ScraperError(CLOUDFLARE_ERROR)
        raise ScraperError(f"Request failed for {url}: {detail}")
    text = proc.stdout.decode("utf-8", "replace")
    return _raise_for_response(text, url, 200)


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url))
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
            final_url = response.geturl()
            status = getattr(response, "status", 200)
            set_cookies = response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_ERROR, status=exc.code) from exc
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}") from exc

    _cookie_store().update_from_url(final_url or url, set_cookies)
    text = body.decode(charset, "replace")
    return _raise_for_response(text, final_url, status)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return decoded text, using Chrome impersonation."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = _normalize_proxy(proxy or _proxy())
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    if _curl_cffi_available():
        try:
            return _curl_cffi_text(url, proxy)
        except ScraperError:
            # A configured SOCKS proxy is the one case where the curl binary
            # is a useful second opinion, for example when curl_cffi's bundled
            # libcurl cannot reach the proxy.
            if not (proxy and proxy.casefold().startswith("socks")
                    and shutil.which("curl")):
                raise
            return _curl_text(url, proxy)

    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies when curl_cffi is not "
                "installed; install curl_cffi (pip install curl_cffi) or "
                "curl, or unset the proxy environment variables."
            )
        return _urllib_text(url, proxy)

    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small parsing helpers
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
            if value is not None:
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
    if not text or text.startswith(("data:", "javascript:", "mailto:")):
        return None
    if text.startswith("//"):
        text = f"https:{text}"
    return urllib.parse.urljoin(f"{base}/", text)


def _first_match(pattern: str, text: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, text, flags)
    if not match:
        return None
    if "value" in match.groupdict() and match.group("value") is not None:
        return match.group("value")
    return match.group(1)


def _keyword_values(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        value = value.get("name")
    if isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _keyword_values(item)
        return
    if value:
        yield str(value)


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)

    iso = re.match(
        r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", text, re.I)
    if iso:
        hours = int(iso.group(1) or 0)
        minutes = int(iso.group(2) or 0)
        seconds = float(iso.group(3) or 0)
        return int(hours * 3600 + minutes * 60 + seconds)

    parts = text.split(":")
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        numbers = []
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    if len(numbers) == 3:
        return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]

    total = 0.0
    found = False
    for number, unit in re.findall(
            r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|"
            r"minutes|s|sec|secs|second|seconds)\b",
            text, re.I):
        found = True
        unit = unit.casefold()
        if unit.startswith("h"):
            total += float(number) * 3600
        elif unit.startswith("m"):
            total += float(number) * 60
        else:
            total += float(number)
    return int(total) if found else None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() == "N/A":
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in (
            "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
            "%Y/%m/%d", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _relative_date(value: Any) -> Optional[str]:
    text = _clean_text(value).casefold()
    if not text:
        return None
    if text.startswith(("today", "just now", "now")):
        return _dt.date.today().isoformat()
    if text.startswith("yesterday"):
        return (_dt.date.today() - _dt.timedelta(days=1)).isoformat()

    match = re.search(
        r"(\d+)\s*(minute|hour|day|week|month|year)s?\s+ago", text)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    days = {
        "minute": 0,
        "hour": 0,
        "day": 1,
        "week": 7,
        "month": 30,
        "year": 365,
    }[unit]
    return (_dt.date.today() - _dt.timedelta(days=amount * days)).isoformat()


def _parse_int(value: Any) -> Optional[int]:
    text = str(value or "").replace(",", "").strip()
    match = re.search(r"\d+", text)
    return int(match.group(0)) if match else None


def _absolute_urls(value: Any, base: str) -> List[str]:
    values: List[Any]
    if isinstance(value, list):
        values = value
    else:
        values = [value]
    result: List[str] = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("url") or item.get("contentUrl")
        url = _absolute(item, base)
        if url and url not in result:
            result.append(url)
    return result


# ---------------------------------------------------------------------------
# JSON-LD
# ---------------------------------------------------------------------------


def _json_ld_objects(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []

    def add(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                add(item)
        elif isinstance(value, dict):
            objects.append(value)
            graph = value.get("@graph")
            if graph is not None:
                add(graph)

    for match in re.finditer(
            r"<script\b[^>]+type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>",
            html_text, re.I | re.S):
        raw = match.group(1).strip()
        raw = re.sub(r"^\s*(?:<!--|//\s*<!\[CDATA\[)", "", raw)
        raw = re.sub(r"(?:-->|//\s*\]\]>)\s*$", "", raw).strip()
        try:
            add(json.loads(raw))
        except (TypeError, ValueError):
            try:
                add(json.loads(re.sub(r",\s*([}\]])", r"\1", raw)))
            except (TypeError, ValueError):
                continue
    return objects


def _video_json_ld(html_text: str) -> Dict[str, Any]:
    wanted = {"videoobject", "movie", "clip", "tvepisode", "episode"}
    for item in _json_ld_objects(html_text):
        types = item.get("@type")
        if isinstance(types, str):
            types = [types]
        if any(str(value).casefold() in wanted for value in types or []):
            return item
    return {}


def _json_ld_names(value: Any) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        return result
    for item in value:
        if isinstance(item, dict):
            name = _clean_text(item.get("name"))
            url = item.get("url")
        else:
            name = _clean_text(item)
            url = None
        if name and name.casefold() not in {
                entry["name"].casefold() for entry in result}:
            entry = {"name": name}
            if url:
                entry["url"] = str(url)
            result.append(entry)
    return result


def _json_ld_studio(value: Any, base: str) -> Optional[Dict[str, str]]:
    if isinstance(value, str):
        value = {"name": value}
    if not isinstance(value, dict):
        return None
    name = _clean_text(value.get("name"))
    if not name or name.casefold() in {
            "ixxx", "i xxx", "ixxx.com", "www.ixxx.com"}:
        return None
    result = {"name": name}
    url = _absolute(value.get("url"), base)
    if url:
        result["url"] = url
    return result


# ---------------------------------------------------------------------------
# URL and outbound payload helpers
# ---------------------------------------------------------------------------


def _host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").casefold()


def _is_ixxx(url: str) -> bool:
    host = _host(url)
    return host == "ixxx.com" or host.endswith(".ixxx.com")


def _outbound_target(url: str) -> Optional[str]:
    """Decode the source URL embedded in an iXXX ``/out/?l=...`` link."""
    parts = urllib.parse.urlsplit(html.unescape(url))
    if not parts.query:
        return None

    values: Dict[str, str] = {}
    for match in re.finditer(r"(?:^|[?&])([^=&#]+)=([^&#]*)", parts.query):
        key = urllib.parse.unquote_plus(match.group(1))
        values.setdefault(key, urllib.parse.unquote(match.group(2)))

    candidates: List[str] = []
    for key in ("url", "u", "target", "to", "l"):
        value = values.get(key)
        if not value:
            continue
        if key != "l":
            direct = _URL_RE.search(html.unescape(value))
            if direct:
                candidates.append(direct.group(0))
            continue
        candidates.extend(_urls_from_payload(value))

    for candidate in candidates:
        candidate = html.unescape(candidate).strip().rstrip(".,;)")
        if candidate.startswith(("http://", "https://")) and not _is_ixxx(
                candidate):
            return candidate
    return None


def _urls_from_payload(value: str) -> List[str]:
    text = urllib.parse.unquote(html.unescape(value))
    found: List[str] = []

    direct = _URL_RE.search(text)
    if direct:
        found.append(direct.group(0))

    for match in _B64_PREFIX_RE.finditer(text):
        raw = match.group(0)
        for cut in range(0, 9):
            candidate = raw[:len(raw) - cut] if cut else raw
            candidate = candidate.replace("-", "+").replace("_", "/")
            candidate += "=" * ((4 - len(candidate) % 4) % 4)
            try:
                decoded = base64.b64decode(candidate, validate=False)
                decoded_text = decoded.decode("utf-8", "replace")
            except (ValueError, TypeError):
                continue
            for url_match in _URL_RE.finditer(decoded_text):
                url = url_match.group(0)
                if url not in found:
                    found.append(url)
    return found


def scene_url_from(value: str) -> str:
    """Turn an iXXX scene URL or path into an absolute URL."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("A scene URL is required")
    absolute = _absolute(text, BASE)
    if not absolute or not _is_ixxx(absolute):
        raise ScraperError(f"Not an iXXX URL: {value}")
    parts = urllib.parse.urlsplit(absolute)
    if not (OUT_PATH_RE.match(parts.path) or SCENE_PATH_RE.match(parts.path)):
        raise ScraperError(f"Not an iXXX scene URL: {value}")
    return absolute


def performer_url_from(value: str) -> str:
    """Turn an iXXX performer URL or path into an absolute URL."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("A performer URL is required")
    absolute = _absolute(text, BASE)
    if not absolute or not _is_ixxx(absolute):
        raise ScraperError(f"Not an iXXX URL: {value}")
    if not PERFORMER_PATH_RE.match(urllib.parse.urlsplit(absolute).path):
        raise ScraperError(f"Not an iXXX performer URL: {value}")
    return absolute


def performer_slug(name: str) -> str:
    text = html.unescape(str(name or "")).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def performer_url_from_name(name: str) -> str:
    slug = performer_slug(name)
    if not slug:
        raise ScraperError(f"Cannot build a performer URL from {name!r}")
    return f"{BASE}/pornstar/{slug}"


def _url_title(url: str) -> str:
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
    slug = path.rstrip("/").split("/")[-1]
    slug = re.sub(r"(?i)\.(?:html?|mp4|mkv|webm)$", "", slug)
    slug = re.sub(r"^\d+[-_]+", "", slug)
    slug = slug.replace("-", " ").replace("_", " ")
    slug = re.sub(r"\s+", " ", slug).strip()
    return slug.title() if slug.islower() else slug


def clean_title(value: Any) -> str:
    """Remove HTML, downloader noise and iXXX site suffixes."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))
    text = EXTENSION_RE.sub("", text.strip())
    text = text.replace(".", " ") if " " not in text else text
    text = SITE_SUFFIX_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"\s*[\[\(]\s*[0-9a-z_-]{4,12}\s*[\]\)]\s*$", "", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _parse_performers(html_text: str, base: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']+)\1[^>]*>"
            r"(?P<body>.*?)</a>",
            html_text, re.I | re.S):
        href = html.unescape(match.group("href"))
        path = urllib.parse.urlsplit(_absolute(href, base) or "").path
        if not re.search(
                r"/(?:pornstar(?:-gay|-shemale)?|models?|pornstars|girls|"
                r"actors?|actress|performers?)/[^/]+/?$",
                path, re.I):
            continue
        name = _clean_text(match.group("body"))
        name = re.sub(r"[♂♀]", "", name).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        entry = {"name": name}
        url = _absolute(href, base)
        if url:
            entry["url"] = url
        performers.append(entry)
    return performers


_TAG_BADGE_RE = re.compile(
    r"<span\b(?P<attrs>[^>]*)>(?P<body>.*?)</span\s*>", re.I | re.S)


def _strip_tag_count_badges(markup: str) -> str:
    """Drop iXXX's category usage-count badge from a tag link body."""
    def replace(match: "re.Match[str]") -> str:
        classes = _attrs(match.group("attrs")).get("class", "").split()
        if "badge-text" in classes:
            return " "
        return match.group(0)

    return _TAG_BADGE_RE.sub(replace, markup)


def _parse_tags(html_text: str, base: str) -> List[Dict[str, str]]:
    tags: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']+)\1[^>]*>"
            r"(?P<body>.*?)</a>",
            html_text, re.I | re.S):
        href = html.unescape(match.group("href"))
        path = urllib.parse.urlsplit(_absolute(href, base) or "").path
        if not re.match(r"^/(?:c|category)/[^/?#]+/?$|^/tag/.+", path, re.I):
            continue
        name = _clean_text(_strip_tag_count_badges(match.group("body")))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        tags.append({"name": name})
    return tags


def _parse_studio(html_text: str, base: str) -> Optional[Dict[str, str]]:
    for match in re.finditer(
            r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']*?/source/"
            r"[^\"']+)\1[^>]*>(?P<body>.*?)</a>",
            html_text, re.I | re.S):
        name = _clean_text(match.group("body"))
        if name:
            entry = {"name": name}
            url = _absolute(match.group("href"), base)
            if url:
                entry["url"] = url
            return entry
    return None


def parse_scene(html_text: str, url: str,
                base: Optional[str] = None) -> Dict[str, Any]:
    """Parse a scene page or an outbound source page into a Stash fragment."""
    base = base or url
    data = _video_json_ld(html_text)
    scene: Dict[str, Any] = {"url": scene_url_from(url) if _is_ixxx(url)
                             else url}

    title = _clean_text(data.get("name") or data.get("headline"))
    if not title:
        title = clean_title(
            _first_match(
                r'<h1\b[^>]*class=["\'][^"\']*content-header-title[^"\']*'
                r'["\'][^>]*>(?P<value>.*?)</h1>',
                html_text, re.I | re.S)
            or _meta(html_text, "og:title")
            or _meta(html_text, "twitter:title")
            or _first_match(r"<title[^>]*>(.*?)</title>", html_text, re.I | re.S)
            or _url_title(url)
        )
    if not title:
        title = _url_title(url)
    scene["title"] = title

    description = _clean_text(
        data.get("description")
        or _meta(html_text, "og:description")
        or _meta(html_text, "description"))
    scene["details"] = description or title

    images = _absolute_urls(data.get("thumbnailUrl"), base)
    images += _absolute_urls(data.get("image"), base)
    for key in ("og:image", "og:image:secure_url", "twitter:image"):
        image = _absolute(_meta(html_text, key), base)
        if image:
            images.append(image)
    poster = _first_match(r"<video\b[^>]*\bposter=([\"'])(.*?)\1",
                          html_text, re.I | re.S)
    if poster:
        image = _absolute(poster, base)
        if image:
            images.append(image)
    images = list(dict.fromkeys(images))
    if images:
        scene["image"] = images[0]

    duration = _parse_duration(data.get("duration"))
    if duration is None:
        duration = _parse_duration(
            _meta(html_text, "video:duration")
            or _meta(html_text, "og:video:duration")
            or _first_match(
                r'itemprop=["\']duration["\'][^>]*content=["\']([^"\']+)',
                html_text, re.I))
    if duration is None:
        badge = _first_match(
            r'class=["\'][^"\']*\bbadge\b[^"\']*["\'][^>]*>(?P<value>.*?)'
            r"</span>\s*</span>", html_text, re.I | re.S)
        duration = _parse_duration(badge)
    if duration:
        scene["duration"] = duration

    raw_date = (
        data.get("uploadDate")
        or data.get("datePublished")
        or _meta(html_text, "article:published_time")
        or _meta(html_text, "og:published_time")
        or _first_match(r"<time\b[^>]*\bdatetime=[\"']([^\"']+)", html_text,
                        re.I)
    )
    date = _parse_date(raw_date)
    if date:
        scene["date"] = date

    performers = _json_ld_names(data.get("actor"))
    for performer in _parse_performers(html_text, base):
        if performer["name"].casefold() not in {
                entry["name"].casefold() for entry in performers}:
            performers.append(performer)
    if performers:
        scene["performers"] = performers

    tags: List[Dict[str, str]] = []
    for value in (
            data.get("genre"),
            data.get("keywords"),
            _meta(html_text, "keywords")):
        for raw_name in _keyword_values(value):
            for name in re.split(r"[,;|]", raw_name):
                name = _clean_text(name)
                if name and name.casefold() not in {
                        entry["name"].casefold() for entry in tags}:
                    tags.append({"name": name})
    for tag in _parse_tags(html_text, base):
        if tag["name"].casefold() not in {
                entry["name"].casefold() for entry in tags}:
            tags.append(tag)
    if tags:
        scene["tags"] = tags

    studio = _json_ld_studio(data.get("publisher"), base)
    if not studio:
        studio = _json_ld_studio(data.get("productionCompany"), base)
    if not studio:
        studio = _parse_studio(html_text, base)
    if studio:
        scene["studio"] = studio

    view_count = data.get("interactionStatistic")
    if isinstance(view_count, list):
        for item in view_count:
            if isinstance(item, dict) and str(
                    item.get("interactionType", "")).endswith("WatchAction"):
                count = _parse_int(item.get("userInteractionCount"))
                if count is not None:
                    scene["views"] = count
                    break
    if "views" not in scene:
        count = _parse_int(_first_match(
            r"([\d,.]+)\s+(?:views|plays)\b", html_text, re.I))
        if count is not None:
            scene["views"] = count

    return scene


def scene_from_target_url(target: str, original: Optional[str] = None) -> Dict[str, Any]:
    """Build a minimal scene fragment from an outbound source URL."""
    url = original or target
    title = _url_title(target) or urllib.parse.urlsplit(target).hostname or target
    host = (urllib.parse.urlsplit(target).hostname or "").removeprefix("www.")
    scene: Dict[str, Any] = {
        "url": url,
        "title": title,
        "details": f"Source: {target}",
    }
    if host:
        scene["studio"] = {"name": host, "url": target}
    return scene


_CARD_SPLIT_RE = re.compile(
    r'(?=<div\b[^>]*\bclass=["\'][^"\']*\bcard\b[^"\']*["\'][^>]*'
    r'\bdata-public-id=)', re.I)


def _card_blocks(html_text: str) -> List[str]:
    return [part for part in _CARD_SPLIT_RE.split(html_text)
            if "data-public-id=" in part[:1000]]


def _card_anchor(block: str) -> Optional[str]:
    for match in re.finditer(
            r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']+)\1[^>]*>", block, re.I):
        href = html.unescape(match.group("href"))
        path = urllib.parse.urlsplit(_absolute(href) or "").path
        if OUT_PATH_RE.match(path) or SCENE_PATH_RE.match(path):
            return _absolute(href)
    return None


def _card_title(block: str) -> Optional[str]:
    title = _first_match(
        r'<a\b[^>]*\bclass=["\'][^"\']*\bitem-title\b[^"\']*["\'][^>]*'
        r'\btitle=(["\'])(?P<value>.*?)\1', block, re.I | re.S)
    if not title:
        title = _first_match(
            r'<a\b[^>]*\bclass=["\'][^"\']*\bitem-link\b[^"\']*["\'][^>]*'
            r'\btitle=(["\'])(?P<value>.*?)\1', block, re.I | re.S)
    if not title:
        title = _first_match(
            r'<img\b[^>]*\balt=(["\'])(?P<value>.*?)\1', block, re.I | re.S)
    return clean_title(title) if title else None


def _card_image(block: str) -> Optional[str]:
    for match in re.finditer(r"<img\b[^>]*>", block, re.I):
        attrs = _attrs(match.group(0))
        if "item-image" not in attrs.get("class", ""):
            continue
        src = attrs.get("src") or attrs.get("data-src")
        if src and "no-image" not in src:
            return _absolute(src)
    return None


def _card_duration(block: str) -> Optional[int]:
    text = _clean_text(block[:12000])
    match = re.search(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b", text)
    if match:
        hours = int(match.group(1) or 0)
        return hours * 3600 + int(match.group(2)) * 60 + int(match.group(3))
    return None


def _card_source(block: str) -> Optional[Dict[str, str]]:
    for match in re.finditer(
            r'<a\b[^>]*\bclass=["\'][^"\']*\bitem-source\b[^"\']*["\']'
            r'[^>]*>(?P<body>.*?)</a>', block, re.I | re.S):
        name = _clean_text(match.group("body"))
        if name:
            entry = {"name": name}
            href = _attrs(match.group(0)).get("href")
            url = _absolute(href)
            if url:
                entry["url"] = url
            return entry
    return None


def _card_date(block: str) -> Optional[str]:
    for match in re.finditer(
            r'<span\b[^>]*\bclass=["\'][^"\']*\bitem-source\b[^"\']*["\']'
            r'[^>]*>(?P<body>.*?)</span>', block, re.I | re.S):
        date = _relative_date(_clean_text(match.group("body")))
        if date:
            return date
    return _parse_date(_first_match(
        r"<time\b[^>]*\bdatetime=[\"']([^\"']+)", block, re.I))


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse the video cards on a category/search/performer page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for block in _card_blocks(html_text):
        url = _card_anchor(block)
        if not url or url in seen:
            continue
        title = _card_title(block)
        if not title:
            continue
        seen.add(url)
        scene: Dict[str, Any] = {"url": url, "title": title}
        image = _card_image(block)
        if image:
            scene["image"] = image
        duration = _card_duration(block)
        if duration:
            scene["duration"] = duration
        studio = _card_source(block)
        if studio:
            scene["studio"] = studio
        date = _card_date(block)
        if date:
            scene["date"] = date
        score = _parse_int(_first_match(r"(\d+)\s*%", block))
        if score is not None:
            scene["rating"] = score
        scenes.append(scene)
    return scenes


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Parse an iXXX performer page."""
    url = performer_url_from(url)
    context: Dict[str, Any] = {"name": None, "url": url}

    heading = _first_match(
        r'<h1\b[^>]*class=["\'][^"\']*content-header-title[^"\']*["\']'
        r"[^>]*>(?P<value>.*?)</h1>", html_text, re.I | re.S)
    name = _clean_text(heading or _meta(html_text, "og:title")
                       or _first_match(r"<title[^>]*>(.*?)</title>",
                                       html_text, re.I | re.S))
    name = re.sub(r"(?i)\s+(?:movies?|videos?|porn\s+videos?)\s*$", "", name)
    name = re.sub(r"\s*\(\s*[\d,]+\s*\)\s*$", "", name)
    name = re.sub(r"\s*[♂♀]\s*", " ", name).strip()
    if not name:
        name = _url_title(url)
    context["name"] = name

    if heading and "♂" in heading:
        context["gender"] = "Male"
    elif heading and "♀" in heading:
        context["gender"] = "Female"

    # Performer pages do not carry a profile image; the first card thumbnail is
    # a scene image, not a performer image, so do not misattribute it.

    tags: List[Dict[str, str]] = []
    related = _first_match(
        r"Related categories(?P<value>.*?)(?:</section>|</div>\s*</div>\s*"
        r"</div>)", html_text, re.I | re.S)
    for tag in _parse_tags(related or "", url):
        if tag["name"].casefold() not in {
                entry["name"].casefold() for entry in tags}:
            tags.append(tag)
    if tags:
        context["tags"] = tags

    aliases: List[str] = []
    alias_block = _first_match(
        r"(?:Aliases?|Also known as)(?P<value>.*?)(?:</section>|</div>)",
        html_text, re.I | re.S)
    if alias_block:
        for value in re.split(r"[,;/|]", _clean_text(alias_block)):
            value = value.strip()
            if value and value.casefold() != name.casefold():
                aliases.append(value)
    if aliases:
        context["aliases"] = aliases

    return context


def parse_performer_list(html_text: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b[^>]*\bhref=([\"'])(?P<href>/pornstar/[^\"']+)\1"
            r"[^>]*>(?P<body>.*?)</a>",
            html_text, re.I | re.S):
        href = html.unescape(match.group("href"))
        slug = urllib.parse.urlsplit(href).path.rstrip("/").split("/")[-1]
        if len(slug) < 2:
            continue
        name = re.sub(r"[♂♀]", " ", _clean_text(match.group("body"))).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performers.append({"name": name, "url": _absolute(href)})
    return performers


def parse_performer_suggestions(data: Any) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    try:
        names = data.get("results", {}).get("pornstar", [])
    except AttributeError:
        return result
    for item in names or []:
        if isinstance(item, dict):
            name = _clean_text(item.get("name") or item.get("suggestion"))
        else:
            name = _clean_text(item)
        if not name:
            continue
        slug = performer_slug(name)
        if not slug:
            continue
        if name.casefold() not in {
                entry["name"].casefold() for entry in result}:
            result.append({
                "name": name,
                "url": f"{BASE}/pornstar/{slug}",
            })
    return result


# ---------------------------------------------------------------------------
# Network-backed actions
# ---------------------------------------------------------------------------


def _fetch(url: str) -> str:
    return http_text(url)


def scene_by_url(url: str) -> Dict[str, Any]:
    """Scrape one iXXX scene or an iXXX outbound source link."""
    url = html.unescape(str(url or "")).strip()
    if not url:
        raise ScraperError("sceneByURL requires a URL")

    if _is_ixxx(url):
        absolute = scene_url_from(url)
        path = urllib.parse.urlsplit(absolute).path
        if OUT_PATH_RE.match(path):
            target = _outbound_target(absolute)
            if not target:
                raise ScraperError(
                    "Could not decode the target URL in this iXXX outbound "
                    "link. The /out/?l= payload is missing or malformed.",
                    status=400)
            try:
                page = _fetch(target)
                scene = parse_scene(page, absolute, base=target)
                if not scene.get("studio"):
                    host = (urllib.parse.urlsplit(target).hostname
                            or "").removeprefix("www.")
                    if host:
                        scene["studio"] = {
                            "name": host,
                            "url": f"https://{host}/",
                        }
                return scene
            except ScraperError:
                return scene_from_target_url(target, absolute)
        page = _fetch(absolute)
        return parse_scene(page, absolute, base=absolute)

    # A caller may pass the source URL directly. Parse it generically so the
    # same action is useful when the browser has already followed /out/.
    page = _fetch(url)
    return parse_scene(page, url, base=url)


def search_scenes(query: str, page: int = 1) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        raise ScraperError("A search query is required")
    params = {"queryString": query}
    if page > 1:
        params["page"] = str(page)
    url = f"{BASE}/searching/?" + urllib.parse.urlencode(params)
    try:
        markup = _fetch(url)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_scene_list(markup)


def search_performers(query: str) -> List[Dict[str, str]]:
    query = _clean_text(query)
    if not query:
        raise ScraperError("A performer name is required")
    url = f"{BASE}/search-term/suggest-grouped/" + urllib.parse.quote(query)
    try:
        payload = _fetch(url)
        data = json.loads(payload)
    except (ScraperError, TypeError, ValueError):
        data = {}
    results = parse_performer_suggestions(data)
    if results:
        return results

    # The suggestions API is ungated even when the page routes are not.  If it
    # has no match, offer the direct slug; Stash will validate it with
    # performerByURL.
    try:
        return [{"name": query, "url": performer_url_from_name(query)}]
    except ScraperError:
        return []


def performer_by_url(url: str) -> Dict[str, Any]:
    absolute = performer_url_from(url)
    page = _fetch(absolute)
    return parse_performer(page, absolute)


def performer_by_name(name: str) -> List[Dict[str, Any]]:
    name = _clean_text(name)
    results = search_performers(name)
    performers: List[Dict[str, Any]] = []
    for result in results[:5]:
        try:
            page = _fetch(result["url"])
            performers.append(parse_performer(page, result["url"]))
        except ScraperError:
            # Return the suggestion itself when the detail page is gated or
            # temporarily unavailable; Stash still gets the correct URL.
            performers.append({"name": result["name"], "url": result["url"]})
    return performers


def _fragment_url(fragment: Dict[str, Any]) -> Optional[str]:
    for key in ("url", "scene_url", "performer_url"):
        value = fragment.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    urls = fragment.get("urls")
    if isinstance(urls, list):
        for value in urls:
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _fragment_name(fragment: Dict[str, Any]) -> str:
    for key in ("name", "title", "performer", "query"):
        value = fragment.get(key)
        if isinstance(value, str) and value.strip():
            return _clean_text(value)
    files = fragment.get("files")
    if isinstance(files, list):
        for file in files:
            if isinstance(file, dict):
                path = file.get("path") or file.get("filename")
                if path:
                    return _filename_title(path)
    return ""


def _filename_title(path: str) -> str:
    name = os.path.basename(str(path or ""))
    name = EXTENSION_RE.sub("", name)
    name = re.sub(r"[._]+", " ", name)
    return clean_title(name)


def pick_best_scene(scenes: Sequence[Dict[str, Any]],
                    query: str) -> Optional[Dict[str, Any]]:
    wanted = TITLE_NOISE_RE.sub(" ", _clean_text(query).casefold()).strip()
    if not wanted or not scenes:
        return None

    def normalized(scene: Dict[str, Any]) -> str:
        return TITLE_NOISE_RE.sub(
            " ", _clean_text(scene.get("title")).casefold()).strip()

    for scene in scenes:
        if normalized(scene) == wanted:
            return scene
    for scene in scenes:
        title = normalized(scene)
        if title.startswith(wanted) or wanted.startswith(title):
            return scene

    best = max(
        scenes,
        key=lambda scene: difflib.SequenceMatcher(
            None, wanted, normalized(scene)).ratio())
    ratio = difflib.SequenceMatcher(None, wanted, normalized(best)).ratio()
    return best if ratio >= 0.45 else None


def scene_by_name(name: str) -> List[Dict[str, Any]]:
    return search_scenes(name)


def scene_by_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(fragment)
    if url and _is_ixxx(url):
        return scene_by_url(url)

    name = _fragment_name(fragment)
    if not name:
        raise ScraperError(
            "sceneByFragment needs a title, URL or file path to search for")
    scenes = search_scenes(name)
    match = pick_best_scene(scenes, name)
    if not match:
        # A title that the site does not list is an ordinary miss, not an
        # error; returning {} keeps the orchestrator's error count meaningful.
        return {}
    try:
        return scene_by_url(match["url"])
    except ScraperError:
        # Keep the card metadata when the detail page is gated/unavailable.
        return match


def scene_by_query_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    if _fragment_url(fragment):
        return scene_by_url(_fragment_url(fragment) or "")
    return scene_by_fragment(fragment)


def performer_by_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(fragment)
    if url:
        return performer_by_url(url)

    name = _fragment_name(fragment)
    if not name:
        raise ScraperError(
            "performerByFragment needs a name, URL or file path to search for")
    results = search_performers(name)
    if not results:
        # A name the site does not list is an ordinary miss, not an error.
        return {}
    try:
        return performer_by_url(results[0]["url"])
    except ScraperError:
        return results[0]


def stash_action(action: str, fragment: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_by_url(_fragment_url(fragment) or fragment.get("url", ""))
    if action == "sceneByName":
        return scene_by_name(_fragment_name(fragment))
    if action == "sceneByQueryFragment":
        return scene_by_query_fragment(fragment)
    if action == "sceneByFragment":
        return scene_by_fragment(fragment)
    if action == "performerByURL":
        return performer_by_url(
            _fragment_url(fragment) or fragment.get("url", ""))
    if action == "performerByName":
        return performer_by_name(_fragment_name(fragment))
    if action == "performerByFragment":
        return performer_by_fragment(fragment)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_json(value: Any) -> None:
    json.dump(value, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def main(argv: Optional[Sequence[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override

    parser = argparse.ArgumentParser(
        description="Scrape ixxx.com scene and performer metadata")
    parser.add_argument("--proxy", help="HTTP/SOCKS proxy URL")
    parser.add_argument("--stash", metavar="ACTION",
                        help="Stash script scraper action")
    sub = parser.add_subparsers(dest="command")

    scene_parser = sub.add_parser("scene", help="parse a scene page or link")
    scene_parser.add_argument("url")

    search_parser = sub.add_parser("search", help="search scenes")
    search_parser.add_argument("query")
    search_parser.add_argument("--page", type=int, default=1)

    performer_parser = sub.add_parser(
        "performer", help="parse a performer page or URL")
    performer_parser.add_argument("value")

    performers_parser = sub.add_parser(
        "performers", help="search performer names")
    performers_parser.add_argument("query")

    args = parser.parse_args(argv)
    if args.proxy:
        _proxy_override = _normalize_proxy(args.proxy)

    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:  # keep Stash batches alive on scraper failures
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            if result is None:
                result = [] if search_action else {}
            _print_json(_stash_result(result))
            return 0

        if args.command == "scene":
            _print_json(scene_by_url(args.url))
        elif args.command == "search":
            _print_json(search_scenes(args.query, args.page))
        elif args.command == "performer":
            value = args.value
            if value.startswith(("http://", "https://", "/pornstar")):
                _print_json(performer_by_url(value))
            else:
                _print_json(performer_by_name(value))
        elif args.command == "performers":
            _print_json(search_performers(args.query))
        else:
            parser.print_help()
            return 2
    except (ScraperError, ValueError) as exc:
        print(f"ixxx: {exc}", file=sys.stderr)
        return 1
    return 0


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "rating":
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _coerce_stash_field(key, _stash_result(item))
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    raise SystemExit(main())
