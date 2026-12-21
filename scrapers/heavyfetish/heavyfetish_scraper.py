#!/usr/bin/env python3
"""Scrape scene and performer metadata from heavyfetish.com.

HeavyFetish is a KVS fetish tube behind a BunnyShield proof-of-work edge.
Watch pages live at ``/videos/<id>/<slug>/`` (newer scenes also accept
``/videos/<slug>/``) and embeds at ``/embed/<id>/``.  The page exposes the
player configuration through the usual KVS ``flashvars`` object and the
title, release date, duration, poster, categories, tags and models through
Open Graph metadata and the details block.  Model pages live at
``/fetish-models/<slug>/`` and title search at ``/search/?q=``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads
  one JSON fragment from stdin and writes one JSON fragment (or an array of
  fragments) to stdout.

Requests use ``curl_cffi`` Chrome TLS impersonation when available, with the
configured proxy.  A direct request is usually answered with the BunnyShield
proof-of-work challenge; with Chrome impersonation and/or the proxy the live
pages return HTTP 200.  Proxy support follows the environment Stash runs in:
``HEAVYFETISH_PROXY`` (or ``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
``socks5://`` is normalised to ``socks5h://`` for remote DNS; ``NO_PROXY``
is honoured for environment proxies.  Only HTML pages and images are fetched;
media is never downloaded.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html as _html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.images import get_image_data_url

BASE = "https://heavyfetish.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
IMPERSONATE = os.environ.get("HEAVYFETISH_IMPERSONATE", "chrome")
PROXY_ENV_VARS = (
    "HEAVYFETISH_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
COOKIES_ENV = "HEAVYFETISH_COOKIES"
TIMEOUT = 30
IMAGE_MAX_BYTES = 2 * 1024 * 1024

SCENE_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?"
    r"(?:videos/[^/?#]+(?:/[^/?#]+)?|embed/\d+)/?$",
    re.I,
)
PERFORMER_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?fetish-models/(?P<slug>[^/?#]+)/?$",
    re.I,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
BRAND_RE = re.compile(
    r"\s*(?:[|/]\s*Heavy\s*Fetish(?:\.com)?\s*$|"
    r"-\s*Heavy\s*Fetish(?:\.com)?\s*$)",
    re.I,
)
CHALLENGE_ERROR = (
    "HeavyFetish is protected by BunnyShield and returned its proof-of-work "
    "challenge instead of the page. Install curl_cffi in the Python Stash "
    "uses and route requests through the proxy configured for Stash "
    "(HEAVYFETISH_PROXY, HTTPS_PROXY or ALL_PROXY; socks5:// is normalised "
    "to socks5h://)."
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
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


def _headers() -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    cookies = os.environ.get(COOKIES_ENV, "").strip()
    if cookies:
        headers["Cookie"] = cookies
    return headers


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
        or "bunny-shield/assets" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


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
        "headers": _headers(),
        "allow_redirects": True,
    }
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}

    try:
        response = curl_requests.get(url, **kwargs)
    except Exception as exc:  # curl_cffi has its own exception hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc

    if response.status_code >= 400:
        if response.status_code in (403, 429, 503) or _looks_like_challenge(
                response.text):
            raise ScraperError(CHALLENGE_ERROR, status=response.status_code)
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code,
        )

    text = response.text
    if _looks_like_challenge(text):
        raise ScraperError(CHALLENGE_ERROR, status=response.status_code)
    return text


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers()
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    if headers.get("Cookie"):
        command[1:1] = ["-H", f"Cookie: {headers['Cookie']}"]
    try:
        proc = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset HEAVYFETISH_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        if status in (403, 429, 503) or _looks_like_challenge(body):
            raise ScraperError(CHALLENGE_ERROR, status=status)
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    if _looks_like_challenge(body):
        raise ScraperError(CHALLENGE_ERROR, status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        open_request = opener.open
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 503):
            raise ScraperError(CHALLENGE_ERROR, status=exc.code) from exc
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set HEAVYFETISH_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc

    text = body.decode(charset, "replace")
    if _looks_like_challenge(text):
        raise ScraperError(CHALLENGE_ERROR)
    return text


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _should_retry_direct(exc: ScraperError) -> bool:
    return (exc.status in (403, 429, 503)
            or str(exc) == CHALLENGE_ERROR)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return HTML, using TLS impersonation and the proxy.

    The shared proxy egress is occasionally flagged by BunnyShield while the
    host can still clear the challenge with Chrome impersonation, so a
    challenged proxied attempt is retried directly.
    """
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    if _curl_cffi_available():
        last_error: Optional[ScraperError] = None
        attempts = [proxy, None] if proxy else [None]
        for attempt_proxy in attempts:
            try:
                return _curl_cffi_text(url, attempt_proxy)
            except ScraperError as exc:
                last_error = exc
                if (attempt_proxy is not None and _should_retry_direct(exc)):
                    continue
                raise
        if last_error is not None:
            raise last_error

    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl_cffi or curl is required for a SOCKS proxy; install "
                "one in the Python Stash uses or unset the proxy variables.")
        return _urllib_text(url, proxy)

    # No impersonation library and no proxy: try once so a challenge error is
    # explicit instead of a bare HTTP 403.
    return _urllib_text(url, None)


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT):
    """Fetch an image with the same browser impersonation as page requests."""
    if not _curl_cffi_available():
        return b"", ""
    from curl_cffi import requests as curl_requests

    request_headers = _headers()
    request_headers.update(headers or {})
    request_headers["Accept"] = "image/avif,image/webp,image/*,*/*;q=0.8"
    kwargs: Dict[str, Any] = {
        "impersonate": IMPERSONATE,
        "timeout": timeout,
        "headers": request_headers,
        "allow_redirects": True,
    }
    proxy = _proxy()
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    try:
        response = curl_requests.get(url, **kwargs)
    except Exception:  # curl_cffi has its own exception hierarchy
        return b"", ""
    return response.content, response.headers.get("content-type", "")


def embed_image(url: Optional[str]) -> Optional[str]:
    """Return *url* as a data URI, or ``None`` when the image cannot be fetched.

    HeavyFetish's image host answers plain requests with the BunnyShield
    challenge, so the image is fetched with the scraper's TLS impersonation.
    """
    if not url:
        return None
    return get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT, max_bytes=IMAGE_MAX_BYTES)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    return " ".join(text.split()).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'(?<![\w-]){re.escape(name)}\s*=\s*(["\'])(.*?)\1',
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    if value is None:
        return None
    text = _html.unescape(str(value)).strip()
    if not text or text.startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _is_host(value: Any) -> bool:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return host == "heavyfetish.com" or host.endswith(".heavyfetish.com")


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return _absolute_url(href, fallback) or fallback
    og_url = _meta(markup, "og:url")
    if og_url:
        return _absolute_url(og_url, fallback) or fallback
    return fallback


def _strip_image_query(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    parts = urllib.parse.urlsplit(url)
    if not parts.query:
        return url
    params = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    kept = [(key, value) for key, value in params
            if key.casefold() not in {"format", "quality"}]
    query = urllib.parse.urlencode(kept)
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _image_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    absolute = _absolute_url(value, base)
    return _strip_image_query(absolute)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def _split_list(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    result: List[str] = []
    seen = set()
    for item in raw:
        name = _clean_text(item)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _dedupe_dicts(
        items: Iterable[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        value = _clean_text(item.get(key))
        if not value:
            continue
        marker = value.casefold()
        if marker in seen:
            continue
        seen.add(marker)
        cleaned = {k: v for k, v in item.items() if v not in (None, "")}
        cleaned[key] = value
        result.append(cleaned)
    return result


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return _dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None

    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        seconds = int(float(text))
        return seconds or None

    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = iso.groups()
        return (
            int(days or 0) * 86400
            + int(hours or 0) * 3600
            + int(minutes or 0) * 60
            + int(float(seconds or 0))
        )

    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None

    match = re.fullmatch(
        r"(?:(\d+)\s*h(?:ours?|rs?)?\s*)?"
        r"(?:(\d+)\s*m(?:in(?:utes?)?)?\s*)?"
        r"(?:(\d+)\s*s(?:ec(?:onds?)?)?)?",
        text,
        re.I,
    )
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds or None
    return None


def clean_title(value: Any) -> str:
    """Strip downloader file noise and HeavyFetish branding from a title."""
    text = _clean_text(value) or ""
    text = EXTENSION_RE.sub("", text)
    text = BRAND_RE.sub("", text)
    text = re.sub(r"\s*[|]\s*HeavyFetish\s*$", "", text, flags=re.I)
    return text.strip(" -|:")


def normalize_title(value: Any) -> str:
    cleaned = (clean_title(value) or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# Tolerant KVS flashvars parser
# ---------------------------------------------------------------------------


def _js_unescape(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        code = match.group(1)
        mapping = {
            "n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
            "v": "\v", "0": "\0", "\\": "\\", "'": "'", '"': '"', "/": "/",
        }
        if code in mapping:
            return mapping[code]
        if code.startswith("u") and len(code) == 5:
            try:
                return chr(int(code[1:], 16))
            except ValueError:
                return code
        if code.startswith("x") and len(code) == 3:
            try:
                return chr(int(code[1:], 16))
            except ValueError:
                return code
        return code

    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", replace, value)


def _extract_balanced(text: str, start: int) -> Optional[str]:
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in "\"'":
            quote = char
            index += 1
            while index < len(text):
                if text[index] == "\\":
                    index += 2
                    continue
                if text[index] == quote:
                    index += 1
                    break
                index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
        index += 1
    return None


def _parse_flashvars(block: str) -> Dict[str, Any]:
    data: Dict[str, Any] = {}
    pattern = re.compile(
        r"""(?P<key>[A-Za-z_$][\w$]*)\s*:\s*"""
        r"""(?P<value>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|"""
        r"""true|false|null|-?\d+(?:\.\d+)?)""",
        re.S,
    )
    for match in pattern.finditer(block):
        key = match.group("key")
        raw = match.group("value")
        if raw.startswith(("'", '"')):
            data[key] = _js_unescape(raw[1:-1])
        elif raw == "true":
            data[key] = True
        elif raw == "false":
            data[key] = False
        elif raw == "null":
            data[key] = None
        else:
            try:
                data[key] = int(raw)
            except ValueError:
                data[key] = float(raw)
    return data


def _find_flashvars(markup: str) -> Dict[str, Any]:
    match = re.search(r"\bvideo_id\s*:\s*['\"]?\d+", markup or "")
    if not match:
        return {}
    start = markup.rfind("{", 0, match.start())
    if start < 0:
        return {}
    block = _extract_balanced(markup, start)
    return _parse_flashvars(block) if block else {}


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def is_scene_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    absolute = _absolute_url(text, BASE + "/")
    parsed = urllib.parse.urlsplit(absolute or "")
    if not _is_host(absolute) or not parsed.path:
        return False
    return bool(SCENE_PATH_RE.match(parsed.path))


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" in text or text.startswith("//") or text.startswith("/"):
        absolute = _absolute_url(text, BASE + "/") or ""
        if not _is_host(absolute):
            raise ScraperError(f"Not a heavyfetish.com URL: {value!r}")
        parsed = urllib.parse.urlsplit(absolute)
        if SCENE_PATH_RE.match(parsed.path):
            return urllib.parse.urlunsplit(
                (parsed.scheme, parsed.netloc, parsed.path, "", ""))
        raise ScraperError(f"Not a HeavyFetish scene URL: {value!r}")

    if "/" in text:
        slug = text.strip("/")
        if slug:
            return f"{BASE}/videos/{slug}/"
        raise ScraperError(f"Could not find a HeavyFetish scene in {value!r}")
    if re.fullmatch(r"\d+", text):
        return f"{BASE}/videos/{text}/"
    if re.fullmatch(r"[A-Za-z0-9._-]+", text):
        return f"{BASE}/videos/{text}/"
    raise ScraperError(f"Could not find a HeavyFetish scene in {value!r}")


def is_performer_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    absolute = _absolute_url(text, BASE + "/")
    parsed = urllib.parse.urlsplit(absolute or "")
    if not _is_host(absolute) or not parsed.path:
        return False
    return bool(PERFORMER_PATH_RE.match(parsed.path))


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" in text or text.startswith("//") or text.startswith("/"):
        absolute = _absolute_url(text, BASE + "/") or ""
        if not _is_host(absolute):
            raise ScraperError(f"Not a heavyfetish.com URL: {value!r}")
        parsed = urllib.parse.urlsplit(absolute)
        match = PERFORMER_PATH_RE.match(parsed.path)
        if match:
            return f"{BASE}/fetish-models/{match.group('slug')}/"
        raise ScraperError(f"Not a HeavyFetish performer URL: {value!r}")

    slug = text.strip("/")
    if re.fullmatch(r"[A-Za-z0-9._-]+", slug):
        return f"{BASE}/fetish-models/{slug.casefold()}/"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a HeavyFetish performer in {value!r}")
    return f"{BASE}/fetish-models/{slug}/"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_scope(markup: str) -> str:
    start = markup.find('<div id="tab_video_info"')
    if start < 0:
        start = markup.find('<div class="block-details"')
    if start < 0:
        return markup
    end = markup.find('<div id="tab_report_error"', start)
    if end < 0:
        end = markup.find('<div id="tab_screenshots"', start)
    return markup[start:end if end > start else len(markup)]


def _scene_models(markup: str, base: str) -> List[Dict[str, str]]:
    models: List[Dict[str, str]] = []
    scope = _scene_scope(markup)
    for match in re.finditer(
            r'<a\b([^>]*)>(.*?)</a>', scope, re.S | re.I):
        href = _attr(match.group(1), "href")
        if not href:
            continue
        absolute = _absolute_url(href, base)
        if not absolute:
            continue
        path = urllib.parse.urlsplit(absolute).path
        if not re.search(r"/fetish-models/[^/?#]+/?$", path, re.I):
            continue
        name = _clean_text(match.group(2))
        if not name:
            continue
        models.append({"name": name, "url": absolute})

    if not models:
        flashvars = _find_flashvars(markup)
        for name in _split_list(flashvars.get("video_models")):
            models.append({"name": name})
    return _dedupe_dicts(models, "name")


def _scene_lists(markup: str) -> Tuple[List[str], List[str]]:
    categories: List[str] = []
    tags: List[str] = []
    scope = _scene_scope(markup)
    for label, bucket in (("Categories", categories), ("Tags", tags)):
        block = re.search(
            rf'<div\b[^>]*class\s*=\s*(["\'])[^"\']*\bitem\b[^"\']*\1[^>]*>'
            rf"\s*{label}\s*:(.*?)</div>",
            scope,
            re.S | re.I,
        )
        if not block:
            continue
        for link in re.finditer(
                r'<a\b([^>]*)>(.*?)</a>', block.group(2), re.S | re.I):
            name = _clean_text(link.group(2))
            if name:
                bucket.append(name)

    flashvars = _find_flashvars(markup)
    if not categories:
        categories = _split_list(flashvars.get("video_categories"))
    if not tags:
        tags = _split_list(flashvars.get("video_tags"))
    return categories, tags


def _scene_duration(markup: str) -> Optional[int]:
    meta = _parse_duration(_meta(markup, "video:duration"))
    if meta:
        return meta
    match = re.search(
        r"Duration:\s*<em>(.*?)</em>", markup or "", re.S | re.I)
    if match:
        return _parse_duration(match.group(1))
    return None


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a HeavyFetish watch or embed page into a Stash scene fragment."""
    canonical = _canonical_url(markup, url)
    flashvars = _find_flashvars(markup)

    title = clean_title(flashvars.get("video_title"))
    if not title:
        title = clean_title(_meta(markup, "og:title"))
    if not title:
        heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup or "",
                            re.S | re.I)
        if heading:
            title = clean_title(heading.group(1))
    if not title:
        page_title = re.search(
            r"<title\b[^>]*>(.*?)</title>", markup or "", re.S | re.I)
        if page_title:
            title = clean_title(page_title.group(1))
    if not title:
        raise ScraperError("Video has no title")

    image = _image_url(
        _meta(markup, "og:image")
        or flashvars.get("preview_url"),
        canonical,
    )
    upload_date = _parse_date(_meta(markup, "video:release_date"))
    duration = _scene_duration(markup)
    models = _scene_models(markup, canonical)
    categories, tags = _scene_lists(markup)

    fragment = {
        "title": title,
        "url": canonical,
        "date": upload_date,
        "image": image or None,
        "duration": duration,
        "studio": {"name": "HeavyFetish"},
        "performers": models,
        "tags": [{"name": name} for name in categories + tags],
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(http_text(url), url)
    if fragment.get("image"):
        embedded = embed_image(fragment["image"])
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


# ---------------------------------------------------------------------------
# Search parsing
# ---------------------------------------------------------------------------


def _video_cards(markup: str) -> List[str]:
    starts: List[int] = []
    for match in re.finditer(
            r'<div\b[^>]*\bclass\s*=\s*(["\'])(.*?)\1[^>]*>',
            markup or "", re.S | re.I):
        classes = match.group(2).split()
        if "hf-video-item" in classes and "b6m-video" in classes:
            starts.append(match.start())
    cards: List[str] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(markup)
        cards.append(markup[start:end])
    return cards


def parse_scene_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for card in _video_cards(markup):
        link = re.search(
            r'<a\b[^>]*href\s*=\s*(["\'])([^"\']*?/videos/[^"\']+)\1',
            card, re.S | re.I)
        if not link:
            continue
        href = _absolute_url(link.group(2), BASE + "/")
        if not href:
            continue

        title = None
        title_match = re.search(
            r'<strong\b[^>]*class\s*=\s*(["\'])[^"\']*\btitle\b[^"\']*\1'
            r"[^>]*>(.*?)</strong>",
            card,
            re.S | re.I,
        )
        if title_match:
            title = clean_title(title_match.group(2))
        if not title:
            anchor_title = re.search(
                r'<a\b[^>]*\btitle\s*=\s*(["\'])(.*?)\1', card, re.S | re.I)
            if anchor_title:
                title = clean_title(anchor_title.group(2))
        if not title:
            continue

        duration = None
        duration_match = re.search(
            r'<div\b[^>]*class\s*=\s*(["\'])[^"\']*\bduration\b[^"\']*\1'
            r"[^>]*>(.*?)</div>",
            card,
            re.S | re.I,
        )
        if duration_match:
            duration = _parse_duration(duration_match.group(2))

        image = None
        image_tag = re.search(r"<img\b[^>]*>", card, re.I)
        if image_tag:
            for name in ("data-webp", "data-original", "data-src", "src"):
                value = _attr(image_tag.group(0), name)
                if value and not value.startswith("data:"):
                    image = _image_url(value, BASE + "/")
                    if image:
                        break

        scene = {
            "title": title,
            "url": href,
            "duration": duration,
            "image": image,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or str(title or "").strip()
    if not query:
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(query)}"
    return parse_scene_list(http_text(url), limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]

    def norm(scene: Dict[str, Any]) -> str:
        return normalize_title(scene.get("title") or "")

    for scene in candidates:
        if norm(scene) == wanted:
            return scene
    for scene in candidates:
        candidate = norm(scene)
        if candidate and (candidate.startswith(wanted)
                          or wanted.startswith(candidate)
                          or wanted in candidate
                          or candidate in wanted):
            return scene

    scored = []
    for index, scene in enumerate(candidates):
        candidate = norm(scene)
        if not candidate:
            continue
        ratio = SequenceMatcher(None, wanted, candidate).ratio()
        if ratio >= 0.85:
            scored.append((ratio, -index, scene))
    if scored:
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return scored[0][2]
    return None


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None

    wanted = normalize_title(cleaned)
    slug = _slugify(cleaned)
    if slug and len(slug) >= 4:
        direct_url = f"{BASE}/videos/{slug}/"
        try:
            direct = fetch_scene(direct_url)
        except ScraperError:
            direct = None
        if direct:
            candidate = normalize_title(direct.get("title") or "")
            if (candidate == wanted or wanted in candidate
                    or candidate in wanted):
                return direct

    results = search_scenes(cleaned)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _performer_name(markup: str) -> Optional[str]:
    model_at = markup.find("block-model")
    if model_at >= 0:
        head = markup[max(0, model_at - 4000):model_at]
        headings = re.findall(
            r"<h2\b[^>]*>(.*?)</h2>", head, re.S | re.I)
        for heading in reversed(headings):
            name = clean_title(heading)
            if name:
                return name

    image = re.search(r"<img\b[^>]*>", markup or "", re.I)
    if image:
        alt = _attr(image.group(0), "alt")
        if alt and "hf-model-image" in image.group(0):
            return clean_title(alt)

    page_title = re.search(
        r"<title\b[^>]*>(.*?)</title>", markup or "", re.S | re.I)
    if page_title:
        name = clean_title(page_title.group(1))
        name = re.sub(r"(?i)'?s\s+Videos\s*$", "", name).strip()
        if name:
            return name
    return None


def _performer_image(markup: str, base: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", markup or "", re.I):
        classes = _attr(tag, "class") or ""
        if "hf-model-image" not in classes:
            continue
        value = _attr(tag, "src") or _attr(tag, "data-src")
        image = _image_url(value, base)
        if image:
            return image
    block = re.search(
        r'<div\b[^>]*class\s*=\s*(["\'])[^"\']*\bblock-model\b[^"\']*\1'
        r"[^>]*>(.*?)</div>",
        markup or "",
        re.S | re.I,
    )
    if block:
        image_tag = re.search(r"<img\b[^>]*>", block.group(2), re.I)
        if image_tag:
            value = (_attr(image_tag.group(0), "src")
                     or _attr(image_tag.group(0), "data-src"))
            image = _image_url(value, base)
            if image:
                return image
    return None


def _performer_details(markup: str) -> Optional[str]:
    block = re.search(
        r'<div\b[^>]*class\s*=\s*(["\'])[^"\']*\bdesc\b[^"\']*\1'
        r"[^>]*>(.*?)</div>",
        markup or "",
        re.S | re.I,
    )
    if not block:
        return None
    details = _clean_details(block.group(2))
    if not details or details.casefold() in {"no description", "n/a", "none"}:
        return None
    return details


def _performer_urls(markup: str, canonical: str) -> List[str]:
    urls: List[str] = [canonical]
    block = re.search(
        r'<div\b[^>]*class\s*=\s*(["\'])[^"\']*\bwebsite\b[^"\']*\1'
        r"[^>]*>(.*?)</div>",
        markup or "",
        re.S | re.I,
    )
    if block:
        inner = block.group(2)
        candidates: List[str] = []
        for href in re.findall(
                r'href\s*=\s*(["\'])(.*?)\1', inner, re.S | re.I):
            candidates.append(href[1])
        text = _clean_text(inner) or ""
        text = re.sub(r"(?i)^official\s+site\s*:\s*", "", text).strip()
        if text.startswith(("http://", "https://")):
            candidates.append(text)
        for candidate in candidates:
            value = _html.unescape(candidate).strip()
            if not value.startswith(("http://", "https://")):
                continue
            urls.append(value)

    result: List[str] = []
    seen = set()
    for url in urls:
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(url)
    return result


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    """Convert a HeavyFetish model page into a Stash performer fragment."""
    fallback = performer_url_from(url) if is_performer_url(url) else url
    canonical = _canonical_url(markup, fallback)
    name = _performer_name(markup)
    if not name:
        raise ScraperError("Performer has no name")

    image = _performer_image(markup, canonical)
    fragment = {
        "name": name,
        "url": canonical,
        "urls": _performer_urls(markup, canonical),
        "image": image or None,
        "details": _performer_details(markup),
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if fragment.get("image"):
        embedded = embed_image(fragment["image"])
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = str(name or "").strip()
    if not cleaned:
        return None
    wanted = normalize_title(cleaned)

    slug = _slugify(cleaned)
    if slug:
        direct_url = f"{BASE}/fetish-models/{slug}/"
        try:
            performer = fetch_performer(direct_url)
            if normalize_title(performer.get("name", "")) == wanted:
                return performer
        except ScraperError as exc:
            if exc.status not in (404, None):
                raise

    # Fall back to the cast shown on matching scene pages.
    seen = set()
    scenes = search_scenes(cleaned, limit=10)[:5]
    for scene in scenes:
        url = scene.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        try:
            people = _scene_models(http_text(url), url)
        except ScraperError:
            continue
        for person in people:
            if normalize_title(person.get("name", "")) != wanted:
                continue
            person_url = person.get("url")
            if not person_url:
                continue
            try:
                return fetch_performer(person_url)
            except ScraperError as exc:
                if exc.status != 404:
                    raise
    return None


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    performer = performer_for_name(name)
    if not performer:
        return []
    return [performer][:limit]


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            if is_scene_url(url):
                return fetch_scene(url)
        except ScraperError:
            pass

    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            if is_performer_url(url):
                return fetch_performer(url)
        except ScraperError:
            pass

    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)

    if action == "performerByFragment":
        return _performer_from_fragment(payload)

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = fetch_scene(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()

    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape heavyfetish.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: HEAVYFETISH_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or slug")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy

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
            print(json.dumps(_stash_result(result), ensure_ascii=False))
            return 0

        if not getattr(args, "func", None):
            parser.print_help()
            return 2

        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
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
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    sys.exit(main())
