#!/usr/bin/env python3
"""Scrape scene and performer metadata from pimpbunny.com.

PimpBunny is a KVS site, but its theme renamed the usual ``flashvars`` object
(``var <random> = { video_id: ..., video_url: ... }``), and the edge sits
behind BunnyShield.  A direct request is often answered with the "Establishing
a secure connection ..." proof-of-work challenge.  With a normal residential
or configured proxy, ``curl_cffi`` TLS impersonation gets the real page; the
Stash container already exports a SOCKS proxy, and this script normalizes
``socks5://`` to ``socks5h://`` so DNS is resolved by the proxy.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Only HTML pages are fetched; media is never downloaded.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.images import get_image_data_url
from xscrape_common.flaresolverr import persist_solution as _persist_solution
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.triggers import run_trigger_words_cli

TRIGGER_WORDS = (
    "PimpBunny",
    "Pimp Bunny",
)

BASE = "https://pimpbunny.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
IMPERSONATE = os.environ.get("PIMPBUNNY_IMPERSONATE", "chrome")
PROXY_ENV_VARS = (
    "PIMPBUNNY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
IMAGE_MAX_BYTES = 2 * 1024 * 1024
FLARESOLVERR_URL = (
    os.environ.get("PIMPBUNNY_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("PIMPBUNNY_FLARESOLVERR_TIMEOUT_MS") or 25000)
FLARESOLVERR_SESSION = (
    os.environ.get("PIMPBUNNY_FLARESOLVERR_SESSION") or "pimpbunny")
SOLVER_STATUSES = (403, 404, 429, 503)

SCENE_PATH_RE = re.compile(r"^/videos/(?P<slug>[^/?#]+)/?", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/(?P<section>onlyfans-creators|onlyfans-models|models|male-models)/"
    r"(?P<slug>[^/?#]+)/?",
    re.I,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
BRAND_RE = re.compile(
    r"\s*(?:[|/]\s*PimpBunny(?:\.com)?\s*$|-\s*PimpBunny(?:\.com)?\s*$)",
    re.I,
)
CHALLENGE_ERROR = (
    "PimpBunny is protected by BunnyShield and returned its proof-of-work "
    "challenge instead of the page. Install curl_cffi in the Python Stash "
    "uses and route requests through the proxy Stash is configured with "
    "(PIMPBUNNY_PROXY, HTTPS_PROXY or ALL_PROXY; socks5:// is normalized to "
    "socks5h://). A direct datacenter IP is usually challenged even with a "
    "Chrome TLS fingerprint."
)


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


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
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
        if response.status_code in (403, 429, 503):
            raise ScraperError(CHALLENGE_ERROR, status=response.status_code)
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code,
        )

    text = response.text
    if _looks_like_challenge(text):
        raise ScraperError(CHALLENGE_ERROR, status=response.status_code)
    return text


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

    PimpBunny's screenshot CDN returns 403 to plain HTTP clients but serves the
    image to a TLS-impersonating client.
    """
    if not url:
        return None
    return get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT, max_bytes=IMAGE_MAX_BYTES)


def _curl_text(url: str, proxy: str) -> str:
    command = [
        "curl",
        "-sSL",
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
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset PIMPBUNNY_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc

    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.decode("utf-8", "replace").rpartition(
        "\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        if status in (403, 429, 503):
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
        open_request = urllib.request.urlopen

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
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc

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


def _plain_text(url: str, proxy: Optional[str]) -> str:
    if _curl_cffi_available():
        return _curl_cffi_text(url, proxy)

    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl_cffi or curl is required for a SOCKS proxy; install one "
                "in the Python Stash uses or unset the proxy variables."
            )
        return _urllib_text(url, proxy)

    # No impersonation library and no proxy: try once so the challenge error
    # is explicit instead of a bare HTTP 403.
    return _urllib_text(url, None)


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through the configured solver, or return None."""
    if not FLARESOLVERR_URL:
        return None
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 10,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


def _should_try_solver(exc: ScraperError) -> bool:
    if exc.status in SOLVER_STATUSES:
        return True
    return "BunnyShield" in str(exc) or str(exc) == CHALLENGE_ERROR


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return HTML, using TLS impersonation and the proxy.

    When the direct route is challenged or returns an edge 403/404, retry once
    through the configured FlareSolverr/Byparr solver before failing.
    """
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    try:
        return _plain_text(url, proxy)
    except ScraperError as exc:
        if not _should_try_solver(exc):
            raise
        solved = _flaresolverr_text(url, proxy)
        if solved and not _looks_like_challenge(solved):
            return solved
        raise exc


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split()).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup, re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup, re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return _absolute_url(href, fallback) or fallback
    return _absolute_url(_meta(markup, "og:url") or "", fallback) or fallback


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text or text.startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _strip_brand(value: Optional[str]) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    text = BRAND_RE.sub("", text).strip()
    return text or None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            return None
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None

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


def _dedupe_dicts(items: Iterable[Dict[str, str]], key: str) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    seen = set()
    for item in items:
        value = _clean_text(item.get(key))
        if not value:
            continue
        marker = value.casefold()
        if marker in seen:
            continue
        seen.add(marker)
        result.append({k: v for k, v in item.items() if v})
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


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
    match = re.search(r"\bvideo_id\s*:\s*['\"]?\d+", markup)
    if not match:
        return {}
    start = markup.rfind("{", 0, match.start())
    if start < 0:
        return {}
    block = _extract_balanced(markup, start)
    return _parse_flashvars(block) if block else {}


def _json_ld(markup: str) -> Dict[str, Any]:
    for match in re.finditer(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>",
            markup,
            re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            kind = str(candidate.get("@type") or "").casefold()
            if not kind or "video" in kind:
                return candidate
    return {}


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _is_host(value: Any) -> bool:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return host == "pimpbunny.com" or host.endswith(".pimpbunny.com")


def scene_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if "/" not in text and not re.match(r"(?i)^https?:", text):
        slug = text.strip("/")
        if slug:
            return slug
        raise ScraperError(f"Could not find a PimpBunny video in {value!r}")

    parsed = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
    if parsed.hostname and not _is_host(text):
        raise ScraperError(f"Not a pimpbunny.com URL: {value!r}")
    match = SCENE_PATH_RE.search(parsed.path)
    if match:
        return match.group("slug")
    raise ScraperError(f"Could not find a PimpBunny video in {value!r}")


def scene_url_from(value: Any) -> str:
    return f"{BASE}/videos/{scene_slug_from(value)}/"


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def performer_slug_from(value: Any) -> Tuple[str, str]:
    """Return ``(section, slug)`` for a performer URL or bare slug/name."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")

    if "://" in text or text.startswith("//") or text.startswith("/"):
        absolute = _absolute_url(text, BASE + "/") or ""
        parsed = urllib.parse.urlsplit(absolute)
        if parsed.hostname and not _is_host(absolute):
            raise ScraperError(f"Not a pimpbunny.com URL: {value!r}")
        match = PERFORMER_PATH_RE.search(parsed.path)
        if match:
            return match.group("section").casefold(), match.group("slug")
        raise ScraperError(f"Not a PimpBunny performer URL: {value!r}")

    slug = text.strip("/")
    if re.fullmatch(r"[A-Za-z0-9._-]+", slug):
        return "onlyfans-creators", slug
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a PimpBunny performer in {value!r}")
    return "onlyfans-creators", slug


def performer_url_from(value: Any) -> str:
    section, slug = performer_slug_from(value)
    return f"{BASE}/{section}/{slug}/"


def clean_title(value: Any) -> str:
    """Strip downloader file noise and PimpBunny branding from a title."""
    text = EXTENSION_RE.sub("", str(value or "").strip())
    text = re.sub(
        r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bpimp\s*bunny\b"
        r"\s*(?:[.\-]?\s*(?:com|dot\s*com))?\s*[\)\]\}]*\s*",
        " ",
        text,
        flags=re.I,
    )
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return text.strip(" -|:")


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_models(markup: str, base: str) -> List[Dict[str, str]]:
    models: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<div\b[^>]*class="[^"]*pages-view-video-model-title[^"]*"'
            r'[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
            markup,
            re.S | re.I):
        name = _clean_text(match.group(2))
        href = _attr(match.group(0), "href")
        if not name:
            continue
        item = {"name": name}
        url = _absolute_url(href, base) if href else None
        if url:
            item["url"] = url
        models.append(item)

    if not models:
        # Fall back to the flashvars list (names only).
        for name in _split_list(_find_flashvars(markup).get("video_models")):
            models.append({"name": name})
    return _dedupe_dicts(models, "name")


def _scene_lists(markup: str) -> Tuple[List[str], List[str]]:
    categories: List[str] = []
    tags: List[str] = []
    for block in re.findall(
            r'<ul\b[^>]*class="[^"]*pages-view-video-categories[^"]*"'
            r"[^>]*>(.*?)</ul>",
            markup,
            re.S | re.I):
        for href, inner in re.findall(
                r'<a\b([^>]*)>(.*?)</a>', block, re.S | re.I):
            name = _clean_text(inner)
            if not name:
                continue
            target = href
            if "/tags/" in target:
                tags.append(name)
            elif "/categories/" in target:
                categories.append(name)

    flashvars = _find_flashvars(markup)
    if not categories:
        categories = _split_list(flashvars.get("video_categories"))
    if not tags:
        tags = _split_list(flashvars.get("video_tags"))
    return categories, tags


def _scene_details(markup: str, flashvars: Dict[str, Any], title: str) -> Optional[str]:
    for key in ("video_description", "description"):
        value = flashvars.get(key)
        if value:
            details = _clean_details(value)
            if details and normalize_title(details) != normalize_title(title):
                return details

    jsonld = _json_ld(markup)
    value = jsonld.get("description")
    if value:
        details = _clean_details(value)
        if details and normalize_title(details) != normalize_title(title):
            return details

    block = re.search(
        r'<div\b[^>]*class="[^"]*pages-view-video-description[^"]*"'
        r"[^>]*>(.*?)</div>",
        markup,
        re.S | re.I,
    )
    if block:
        details = _clean_details(block.group(1))
        if details and normalize_title(details) != normalize_title(title):
            return details

    # PimpBunny currently leaves the per-scene description empty and uses a
    # category-level blurb in <meta name="description">.  Do not turn that
    # generic copy into scene details.
    return None


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a PimpBunny watch page into a Stash scene fragment."""
    canonical = _canonical_url(markup, url)
    flashvars = _find_flashvars(markup)
    jsonld = _json_ld(markup)

    title = _clean_text(flashvars.get("video_title"))
    if not title:
        title = _clean_text(jsonld.get("name"))
    if not title:
        title = _strip_brand(_meta(markup, "og:title"))
    if not title:
        title = _strip_brand(re.search(
            r"(?is)<title\b[^>]*>(.*?)</title>", markup).group(1)
            if re.search(r"(?is)<title\b[^>]*>(.*?)</title>", markup) else None)
    if not title:
        raise ScraperError("Video has no title")

    image = (
        _absolute_url(jsonld.get("thumbnailUrl"), canonical)
        or _absolute_url(_meta(markup, "og:image"), canonical)
        or _absolute_url(flashvars.get("preview_url"), canonical)
    )

    duration = _parse_duration(jsonld.get("duration"))
    if duration is None:
        duration = _parse_duration(
            flashvars.get("duration")
            or flashvars.get("video_duration")
            or flashvars.get("length")
        )
    if duration is None:
        duration = _parse_duration(_meta(markup, "og:video:duration"))

    upload_date = (
        _parse_date(jsonld.get("uploadDate"))
        or _parse_date(flashvars.get("video_date"))
        or _parse_date(flashvars.get("post_date"))
        or _parse_date(flashvars.get("date"))
    )

    models = _scene_models(markup, canonical)
    categories, tags = _scene_lists(markup)

    all_tags = _dedupe_dicts(
        [{"name": name} for name in categories + tags], "name")

    fragment = {
        "title": title,
        "url": canonical,
        "date": upload_date,
        "image": image or None,
        "duration": duration,
        "details": _scene_details(markup, flashvars, title),
        "studio": {"name": "PimpBunny"},
        "performers": models,
        "tags": all_tags,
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
# Search / listing parsing
# ---------------------------------------------------------------------------


def _cards(markup: str, marker: str) -> List[str]:
    starts = [match.start() for match in re.finditer(
        rf'<div class="col"><div class="ui-card-root[^"]*{re.escape(marker)}[^"]*"',
        markup,
    )]
    cards = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(markup)
        cards.append(markup[start:end])
    return cards


def parse_scene_list(markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Parse video cards from a search or category page."""
    scenes: List[Dict[str, Any]] = []
    for card in _cards(markup, "b6m-video"):
        link = re.search(
            r'<a\b[^>]*class="[^"]*ui-card-link[^"]*"[^>]*>', card, re.I)
        href = _attr(link.group(0), "href") if link else None
        if not href:
            href_match = re.search(
                r'href="(https://pimpbunny\.com/videos/[^"]+)"', card)
            href = href_match.group(1) if href_match else None
        if not href:
            continue

        title = None
        title_match = re.search(
            r'<div\b[^>]*class="[^"]*ui-card-title[^"]*"[^>]*>(.*?)</div>',
            card,
            re.S | re.I,
        )
        if title_match:
            title = _clean_text(title_match.group(1))
        if not title:
            image_tag = re.search(r"<img\b[^>]*>", card, re.I)
            if image_tag:
                title = _clean_text(_attr(image_tag.group(0), "alt"))
        if not title:
            continue

        image_tag = re.search(r"<img\b[^>]*>", card, re.I)
        image = _attr(image_tag.group(0), "data-original") if image_tag else None
        if not image and image_tag:
            image = _attr(image_tag.group(0), "src")
        duration_text = None
        duration_match = re.search(
            r'<div\b[^>]*class="[^"]*ui-card-duration[^"]*"[^>]*>(.*?)</div>',
            card,
            re.S | re.I,
        )
        if duration_match:
            duration_text = _clean_text(duration_match.group(1))
            duration_text = re.sub(r"\s*\d+K\s*$", "", duration_text or "")

        performers: List[Dict[str, str]] = []
        model_match = re.search(
            r'<div\b[^>]*class="[^"]*ui-card-related-models[^"]*"[^>]*>'
            r"\s*<a\b([^>]*)>(.*?)</a>",
            card,
            re.S | re.I,
        )
        if model_match:
            name = _clean_text(model_match.group(2))
            model_href = _attr(model_match.group(0), "href")
            if name:
                item = {"name": name}
                model_url = _absolute_url(model_href, BASE + "/") if model_href else None
                if model_url:
                    item["url"] = model_url
                performers.append(item)

        scene = {
            "title": title,
            "url": _absolute_url(href, BASE + "/"),
            "duration": _parse_duration(duration_text),
            "performers": performers,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = clean_title(title) or str(title or "").strip()
    if not cleaned:
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(cleaned)}"
    return parse_scene_list(http_text(url), limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]
    for scene in candidates:
        if normalize_title(str(scene.get("title") or "")) == wanted:
            return scene
    for scene in candidates:
        candidate = normalize_title(str(scene.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return scene
    return candidates[0]


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    if best.get("url"):
        try:
            return fetch_scene(best["url"])
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _performer_name(markup: str) -> Optional[str]:
    match = re.search(
        r'<div\b[^>]*class="[^"]*blocks-model-view-title[^"]*"[^>]*>'
        r"\s*<h1\b[^>]*>(.*?)</h1>",
        markup,
        re.S | re.I,
    )
    if not match:
        match = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup, re.S | re.I)
    name = _clean_text(match.group(1)) if match else None
    if name:
        return name

    name = _strip_brand(_meta(markup, "og:title"))
    if name:
        name = re.sub(
            r"\s*OnlyFans Leaks\s*\|\s*\d+\s*Videos.*$", "", name, flags=re.I)
    return _clean_text(name)


def _performer_image(markup: str, base: str) -> Optional[str]:
    block = re.search(
        r'<div\b[^>]*class="[^"]*blocks-model-view-thumbnail[^"]*"'
        r"[^>]*>(.*?)</div>",
        markup,
        re.S | re.I,
    )
    if block:
        image_tag = re.search(r"<img\b[^>]*>", block.group(1), re.I)
        if image_tag:
            for name in ("data-original", "data-src", "src"):
                value = _attr(image_tag.group(0), name)
                if value and not value.startswith("data:"):
                    return _absolute_url(value, base)
    return _absolute_url(_meta(markup, "og:image"), base)


def _performer_details(markup: str) -> Optional[str]:
    block = re.search(
        r'<div\b[^>]*class="[^"]*blocks-model-view-creator-description'
        r'[^"]*"[^>]*>(.*?)</div>',
        markup,
        re.S | re.I,
    )
    if not block:
        return None
    return _clean_details(block.group(1))


def _performer_tags(markup: str) -> List[Dict[str, str]]:
    names: List[str] = []
    block = re.search(
        r'<div\b[^>]*class="[^"]*blocks-model-view-top-lists[^"]*"'
        r"[^>]*>(.*?)</div>",
        markup,
        re.S | re.I,
    )
    if block:
        for _, inner in re.findall(
                r"<a\b([^>]*)>(.*?)</a>", block.group(1), re.S | re.I):
            name = _clean_text(inner)
            if name:
                names.append(name)
    if not names:
        names = _split_list(_meta(markup, "keywords"))
    return _dedupe_dicts([{"name": name} for name in names], "name")


def _performer_urls(markup: str, canonical: str) -> List[str]:
    urls: List[str] = [canonical]
    block = re.search(
        r'<div\b[^>]*class="[^"]*blocks-model-view-social-bar[^"]*"'
        r"[^>]*>(.*?)</ul>",
        markup,
        re.S | re.I,
    )
    if block:
        for tag in re.findall(r"<a\b[^>]*>", block.group(1), re.I):
            href = _attr(tag, "href")
            if not href:
                continue
            absolute = _absolute_url(href, canonical)
            if not absolute:
                continue
            if "pimpbunny.com" in absolute and absolute != canonical:
                continue
            urls.append(absolute)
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
    """Convert a PimpBunny model page into a Stash performer fragment."""
    canonical = _canonical_url(markup, url)
    name = _performer_name(markup)
    if not name:
        raise ScraperError("Performer has no name")

    urls = _performer_urls(markup, canonical)
    fragment = {
        "name": name,
        "url": canonical,
        "urls": urls,
        "image": _performer_image(markup, canonical) or None,
        "details": _performer_details(markup),
        "tags": _performer_tags(markup),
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


def _astro_performer_list(
        markup: str, limit: Optional[int]) -> List[Dict[str, str]]:
    """Parse the scoped Astro model cards in a search page's Models section."""
    start = markup.find("Models search:")
    if start == -1:
        return []
    end = markup.find("</section>", start)
    section = markup[start:end if end != -1 else len(markup)]
    performers: List[Dict[str, str]] = []
    for link in re.finditer(
            r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', section, re.S | re.I):
        href = html.unescape(link.group(1)).strip()
        if "onlyfans-creators/" not in href and "/models/" not in href:
            continue
        inner = link.group(2)
        title = None
        title_match = re.search(r'\btitle="([^"]+)"', inner, re.I)
        if title_match:
            title = _clean_text(title_match.group(1))
        if not title:
            image_tag = re.search(r"<img\b[^>]*>", inner, re.I)
            if image_tag:
                title = _clean_text(_attr(image_tag.group(0), "alt"))
        if not title:
            continue
        performers.append({
            "name": title,
            "url": _absolute_url(href, BASE + "/") or "",
        })
        if limit and len(performers) >= limit:
            break
    return _dedupe_dicts(performers, "url")


def parse_performer_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, str]]:
    """Parse model cards from a search result page."""
    astro = _astro_performer_list(markup, limit)
    if astro:
        return astro
    performers: List[Dict[str, str]] = []
    for card in _cards(markup, "b6m-model"):
        link = re.search(
            r'<a\b[^>]*class="[^"]*ui-card-link[^"]*"[^>]*>', card, re.I)
        href = _attr(link.group(0), "href") if link else None
        if not href:
            continue
        title = None
        title_match = re.search(
            r'<div\b[^>]*class="[^"]*ui-card-title[^"]*"[^>]*>(.*?)</div>',
            card,
            re.S | re.I,
        )
        if title_match:
            title = _clean_text(title_match.group(1))
        if not title:
            image_tag = re.search(r"<img\b[^>]*>", card, re.I)
            if image_tag:
                title = _clean_text(_attr(image_tag.group(0), "alt"))
        if not title:
            continue
        performers.append({
            "name": title,
            "url": _absolute_url(href, BASE + "/") or "",
        })
        if limit and len(performers) >= limit:
            break
    return _dedupe_dicts(performers, "url")


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = normalize_title(name)
    if not wanted:
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(str(name).strip())}"
    entries = parse_performer_list(http_text(url), limit=limit)
    matches = []
    for entry in entries:
        normalized = normalize_title(entry["name"])
        if wanted == normalized:
            rank = 0
        elif normalized.startswith(wanted):
            rank = 1
        elif wanted in normalized:
            rank = 2
        elif normalized in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in matches[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = str(name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(cleaned)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if normalize_title(performer.get("name", "")) == normalize_title(cleaned):
            return performer
    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    slug = _slugify(cleaned)
    if not slug:
        return None
    try:
        return fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            if _is_host(url) and SCENE_PATH_RE.search(
                    urllib.parse.urlsplit(url).path):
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
            if _is_host(url) and PERFORMER_PATH_RE.search(
                    urllib.parse.urlsplit(url).path):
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
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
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
        description="Scrape pimpbunny.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PIMPBUNNY_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    _index_result = run_index_cli(arguments, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(arguments)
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
