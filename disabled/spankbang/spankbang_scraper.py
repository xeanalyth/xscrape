#!/usr/bin/env python3
"""Scrape scene and performer metadata from spankbang.com.

SpankBang is behind Cloudflare: a normal ``urllib`` request is challenged even
with a browser User-Agent.  This script therefore uses ``curl_cffi`` TLS
impersonation (``pip install curl_cffi``); it does not need a browser, Chrome
driver or CDP.  If ``curl_cffi`` is unavailable, the script tries a plain
stdlib request once and reports the install hint instead of returning a bare
403.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support follows the environment Stash runs in: ``SPANKBANG_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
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

BASE = "https://spankbang.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 30
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "SPANKBANG_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
# curl_cffi impersonation target.  Cloudflare fingerprints the TLS/HTTP2
# stack, not just the User-Agent; "chrome" is the best-tested target.
IMPERSONATE = os.environ.get("SPANKBANG_IMPERSONATE", "chrome")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# Optional last resort: ask a running FlareSolverr instance to solve the
# Cloudflare challenge in a real browser.  It is only used when the normal
# curl_cffi request is challenged, and the request to FlareSolverr itself
# bypasses the outbound proxy (the instance is on the local network).
FLARESOLVERR_URL = (
    os.environ.get("SPANKBANG_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or ""
).strip()
FLARESOLVERR_TIMEOUT = _env_int("SPANKBANG_FLARESOLVERR_TIMEOUT", 45000)

SCENE_ID_RE = re.compile(r"^[0-9a-z]{3,12}$", re.I)
SCENE_PATH_RE = re.compile(
    r"/([0-9a-z]{3,12})/(?:video|play|embed)(?:/|$|\?)", re.I)
PERFORMER_PATH_RE = re.compile(r"/(?:pornstar|channel|creator)/", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
FILENAME_NOISE = {
    "1080p", "720p", "480p", "360p", "2160p", "4k", "8k", "hd", "sd",
    "x264", "x265", "h264", "h265", "hevc", "avc", "aac", "mp4", "webm",
}
MIRROR_HOSTS = (
    "spankbang.com",
    "spankbang.party",
    "spankbang.studio",
    "spankbang.site",
    "spankbang.porn",
)

CLOUDFLARE_ERROR = (
    "SpankBang is protected by Cloudflare and did not return the page. "
    "This scraper uses curl_cffi TLS impersonation and, when configured, a "
    "FlareSolverr fallback (set SPANKBANG_FLARESOLVERR_URL). Install curl_cffi "
    "in the Python that Stash uses (pip install curl_cffi). "
    "Set SPANKBANG_IMPERSONATE if you need a different curl_cffi target."
)

# Site branding and suffix noise that downloaders append to file names.
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:spankbang\b\s*(?:[.\-]?\s*(?:com|party|studio|site|porn))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "u.s.a.": "US",
    "us": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "canada": "CA",
    "australia": "AU",
    "new zealand": "NZ",
    "france": "FR",
    "germany": "DE",
    "italy": "IT",
    "spain": "ES",
    "brazil": "BR",
    "japan": "JP",
    "south korea": "KR",
    "china": "CN",
    "russia": "RU",
    "ukraine": "UA",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "poland": "PL",
    "romania": "RO",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "venezuela": "VE",
    "netherlands": "NL",
    "belgium": "BE",
    "sweden": "SE",
    "norway": "NO",
    "denmark": "DK",
    "finland": "FI",
    "switzerland": "CH",
    "austria": "AT",
    "ireland": "IE",
    "portugal": "PT",
    "greece": "GR",
    "turkey": "TR",
    "india": "IN",
    "philippines": "PH",
    "thailand": "TH",
    "vietnam": "VN",
    "south africa": "ZA",
    "nigeria": "NG",
    "kenya": "KE",
}

ETHNICITY_MAP = {
    "caucasian": "Caucasian",
    "white": "Caucasian",
    "asian": "Asian",
    "ebony": "Black",
    "black": "Black",
    "latina": "Hispanic",
    "latin": "Hispanic",
    "hispanic": "Hispanic",
    "indian": "Indian",
    "arab": "Middle Eastern",
    "middle eastern": "Middle Eastern",
    "mixed": "Mixed",
}

HAIR_MAP = {
    "blond": "Blonde",
    "blonde": "Blonde",
    "brunette": "Brunette",
    "brown": "Brunette",
    "black": "Black",
    "red": "Red",
    "auburn": "Auburn",
    "grey": "Grey",
    "gray": "Grey",
    "white": "White",
    "bald": "Bald",
    "various": "Various",
    "other": "Other",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value):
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

    # Porn sites must egress through the configured proxy (the Amsterdam
    # proxy on this host); connecting directly exposes the household IP and
    # gets challenged.  Inherit the global proxy by default.  Override with
    # SPANKBANG_PROXY (a URL, or "direct"/"off" to force a direct connection),
    # or set SPANKBANG_USE_GLOBAL_PROXY=0.
    specific = os.environ.get("SPANKBANG_PROXY")
    if specific is not None:
        text = specific.strip()
        if not text or text.casefold() in ("direct", "none", "off"):
            return None
        return _normalize_proxy(text)

    if os.environ.get("SPANKBANG_USE_GLOBAL_PROXY", "1").strip().casefold() in (
            "0", "false", "no", "off"):
        return None

    for name in PROXY_ENV_VARS:
        if name == "SPANKBANG_PROXY":
            continue
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())

    return None


def _bypass_proxy(url: str) -> bool:
    """Return True when NO_PROXY/no_proxy matches the URL's host."""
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


def _flaresolverr_enabled() -> bool:
    return bool(FLARESOLVERR_URL)


def _is_challenge_error(exc: "ScraperError") -> bool:
    if str(exc) == CLOUDFLARE_ERROR:
        return True
    return getattr(exc, "status", None) in (403, 429, 503)


def _flaresolverr_proxy(proxy: Optional[str]) -> Optional[Dict[str, str]]:
    """Convert a proxy URL into FlareSolverr's proxy object."""
    if not proxy:
        return None
    parts = urllib.parse.urlsplit(proxy)
    scheme = parts.scheme.casefold()
    # FlareSolverr/libcurl has no "h" (remote-DNS) suffix.
    scheme = {"socks5h": "socks5", "socks4a": "socks4"}.get(scheme, scheme)
    host = parts.hostname
    if not host:
        return {"url": proxy}
    netloc = f"{host}:{parts.port}" if parts.port else host
    result: Dict[str, str] = {"url": f"{scheme}://{netloc}"}
    if parts.username is not None:
        result["username"] = urllib.parse.unquote(parts.username)
    if parts.password is not None:
        result["password"] = urllib.parse.unquote(parts.password)
    return result


def _flaresolverr_post(payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    """POST to FlareSolverr, bypassing the outbound proxy for the local call."""
    request = urllib.request.Request(
        FLARESOLVERR_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # The Stash environment points HTTP(S)_PROXY at the Amsterdam proxy; the
    # FlareSolverr instance is local, so do not send this request through it.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(body).get("message") or body
        except ValueError:
            detail = body
        raise ScraperError(
            f"FlareSolverr failed: {str(detail)[:300]}", status=exc.code
        ) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ScraperError(
            f"FlareSolverr unavailable at {FLARESOLVERR_URL}: {exc}"
        ) from exc


def _flaresolverr_text(url: str) -> str:
    """Fetch *url* through FlareSolverr, carrying the configured proxy."""
    max_timeout = max(FLARESOLVERR_TIMEOUT, 5000)
    payload: Dict[str, Any] = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": max_timeout,
    }
    proxy = _flaresolverr_proxy(_proxy())
    if proxy:
        payload["proxy"] = proxy

    data = _flaresolverr_post(payload, timeout=max_timeout / 1000 + 15)
    if data.get("status") != "ok":
        raise ScraperError(
            "FlareSolverr could not solve the challenge: "
            f"{data.get('message') or data.get('status')}"
        )

    solution = data.get("solution") or {}
    status = solution.get("status")
    text = solution.get("response") or ""
    if not text:
        raise ScraperError(f"FlareSolverr returned no page for {url}")

    if isinstance(status, int) and status >= 400:
        if status in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_ERROR, status=status)
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    if _looks_like_cloudflare(text):
        raise ScraperError(
            CLOUDFLARE_ERROR, status=status if isinstance(status, int) else None)
    return text


def _curl_cffi_available() -> bool:
    try:
        import curl_cffi  # noqa: F401
    except ImportError:
        return False
    return True


def _curl_cffi_text(url: str) -> str:
    from curl_cffi import requests as curl_requests

    proxy = _proxy()
    proxies = None
    if proxy:
        # curl/libcurl treats socks5:// as local DNS and can fail in containers;
        # socks5h:// asks the proxy to resolve the hostname.
        if proxy.casefold().startswith("socks5://"):
            proxy = "socks5h://" + proxy[len("socks5://"):]
        proxies = {"http": proxy, "https": proxy}

    # A Session is needed for trust_env=False: the shared SOCKS proxy must not
    # be inherited when SpankBang is configured for a direct connection.
    session = curl_requests.Session(
        impersonate=IMPERSONATE, timeout=TIMEOUT, trust_env=False)
    try:
        response = session.get(
            url,
            headers={"Referer": f"{BASE}/"},
            allow_redirects=True,
            proxies=proxies,
        )
    except Exception as exc:  # curl_cffi raises its own exception hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    finally:
        session.close()


    if response.status_code >= 400:
        if response.status_code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_ERROR, status=response.status_code)
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code,
        )

    text = response.text
    if _looks_like_cloudflare(text):
        raise ScraperError(CLOUDFLARE_ERROR, status=response.status_code)
    return text


def _urllib_text(url: str, proxy: Optional[str] = None) -> str:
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
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 503):
            raise ScraperError(CLOUDFLARE_ERROR, status=exc.code) from exc
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc

    text = body.decode(charset, "replace")
    if _looks_like_cloudflare(text):
        raise ScraperError(CLOUDFLARE_ERROR)
    return text


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using TLS impersonation.

    If Cloudflare still challenges the request and FlareSolverr is configured
    (``SPANKBANG_FLARESOLVERR_URL``/``FLARESOLVERR_URL``), retry through the
    browser so challenges can be solved.  The configured outbound proxy is
    passed to FlareSolverr too, so the site is never fetched from the
    household IP.
    """
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    try:
        if _curl_cffi_available():
            return _curl_cffi_text(url)

        if proxy and proxy.casefold().startswith("socks"):
            if _flaresolverr_enabled():
                return _flaresolverr_text(url)
            raise ScraperError(
                "SpankBang is behind Cloudflare and the Stash environment "
                "uses a SOCKS proxy without curl. Install curl_cffi in the "
                "Python that Stash uses (pip install curl_cffi); curl_cffi "
                "supports SOCKS and TLS impersonation, so no browser/CDP is "
                "needed."
            )

        # No impersonation library.  Try a plain request once so the error is
        # useful: either the site really is reachable, or we explain curl_cffi.
        return _urllib_text(url, proxy)
    except ScraperError as exc:
        if _flaresolverr_enabled() and _is_challenge_error(exc):
            return _flaresolverr_text(url)
        raise


# ---------------------------------------------------------------------------
# Parsing helpers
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
                return _normalize_proxy(value.strip())
    return None


def _link(html_text: str, rel: str) -> Optional[str]:
    wanted = rel.casefold()
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        attrs = _attrs(tag)
        rels = attrs.get("rel", "").casefold().split()
        if wanted in rels and attrs.get("href"):
            return attrs["href"].strip()
    return None


def _first_tag_with_attr(
        html_text: str, tag_name: str, attr: str, value: str) -> Optional[str]:
    pattern = rf"<{tag_name}\b[^>]*>"
    for tag in re.findall(pattern, html_text, re.I):
        attrs = _attrs(tag)
        if attrs.get(attr.casefold()) == value:
            return tag
    return None


def _absolute(value: Any, base: str = BASE) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = f"https:{text}"
    return urllib.parse.urljoin(f"{base}/", text)


def _js_object_after(html_text: str, pattern: str) -> str:
    """Return the JavaScript object literal that follows *pattern*."""
    match = re.search(pattern, html_text)
    if not match:
        return ""

    text = html_text[match.end():]
    start = text.find("{")
    if start < 0:
        return ""

    depth = 0
    in_string: Optional[str] = None
    escaped = False
    end: Optional[int] = None
    for index, char in enumerate(text[start:], start):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == in_string:
                in_string = None
        else:
            if char in "\"'":
                in_string = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break

    return text[start:end] if end is not None else ""


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() == "N/A":
        return None

    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)

    for fmt in (
            "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
            "%Y/%m/%d", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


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
    if found:
        return int(total)
    return None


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


def _country_code(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = _clean_text(value)
    mapped = COUNTRY_MAP.get(text.casefold())
    if mapped:
        return mapped
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return text


def _dimension(value: Optional[str], unit: str) -> Optional[int]:
    if not value:
        return None
    match = re.search(rf"(\d{{2,3}})\s*{unit}\b", value, re.I)
    return int(match.group(1)) if match else None


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _is_spankbang_host(host: str) -> bool:
    host = (host or "").casefold()
    return any(
        host == mirror or host.endswith(f".{mirror}")
        for mirror in MIRROR_HOSTS
    )


def scene_id_from(value: Any) -> Optional[str]:
    """Accept a scene id (``7xazo``) or a SpankBang scene URL."""
    text = str(value).strip()
    if SCENE_ID_RE.match(text):
        return text.casefold()

    match = SCENE_PATH_RE.search(text)
    if match:
        return match.group(1).casefold()
    return None


def scene_url_from(value: Any) -> str:
    """Normalise a scene id/URL to a canonical short video page."""
    text = str(value).strip()
    if SCENE_ID_RE.match(text):
        return f"{BASE}/{text.casefold()}/video/x"

    parsed = urllib.parse.urlsplit(
        text if "://" in text else f"https://{text.lstrip('/')}")
    if not _is_spankbang_host(parsed.hostname or ""):
        raise ScraperError(f"Not a SpankBang scene URL: {value!r}")

    scene_id = scene_id_from(text)
    if not scene_id:
        raise ScraperError(f"Could not find a SpankBang scene id in {value!r}")
    return f"{BASE}/{scene_id}/video/x"


def _parse_studio(html_text: str) -> Optional[Dict[str, str]]:
    start = html_text.find('data-testid="profile"')
    if start < 0:
        start = html_text.find("data-testid='profile'")
    if start < 0:
        start = html_text.find('data-testid="owner-details"')
    if start < 0:
        return None

    block = html_text[start:start + 12000]
    for anchor in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block, re.S):
        attrs = _attrs(anchor.group(1))
        href = attrs.get("href", "")
        if "/channel/" not in href and "/creator/" not in href:
            continue
        name = _clean_text(anchor.group(2))
        if name and name.casefold() not in {
                "videos", "views", "subscribers"}:
            return {"name": name, "url": _absolute(href) or ""}
    return None


def _parse_tags_and_performers(
        html_text: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    start = html_text.find('data-testid="video-tags"')
    if start < 0:
        start = html_text.find("data-testid='video-tags'")
    if start < 0:
        return [], []

    end = html_text.find('data-testid="profile"', start)
    if end < 0:
        end = html_text.find('data-testid="video-description"', start)
    if end < 0 or end <= start:
        end = start + 80000
    block = html_text[start:end]

    performers: List[Dict[str, str]] = []
    tags: List[Dict[str, str]] = []
    seen_performers = set()
    seen_tags = set()

    for anchor in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block, re.S):
        attrs = _attrs(anchor.group(1))
        href = attrs.get("href", "")
        name = _clean_text(anchor.group(2))
        if not name:
            continue
        if href.startswith("/s/"):
            key = name.casefold()
            if key not in seen_tags:
                seen_tags.add(key)
                tags.append({"name": name})
        elif "/pornstar/" in href:
            key = name.casefold()
            if key not in seen_performers:
                seen_performers.add(key)
                performers.append({
                    "name": name,
                    "url": _absolute(href) or "",
                })

    return performers, tags


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a SpankBang video page into a Stash scene fragment."""
    if _looks_like_cloudflare(html_text):
        raise ScraperError(CLOUDFLARE_ERROR)

    if re.search(
            r'<[^>]+\b(?:id|class)=["\']video_removed', html_text, re.I):
        raise ScraperError("Video has been removed", status=404)

    title_match = re.search(
        r'<h1\b[^>]*\bdata-testid\s*=\s*["\']?video-title["\']?[^>]*>'
        r'(.*?)</h1>',
        html_text,
        re.S | re.I,
    )
    title = _clean_text(title_match.group(1)) if title_match else ""
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
        title = re.sub(r"(?i)\s+-\s+SpankBang\s*$", "", title).strip()
    if not title:
        raise ScraperError("Video has no title")

    details = ""
    description_match = re.search(
        r'<div\b[^>]*\bdata-testid\s*=\s*["\']?video-description["\']?[^>]*>'
        r'(.*?)</div>',
        html_text,
        re.S | re.I,
    )
    if description_match:
        details = _clean_text(description_match.group(1))
    if not details:
        details = _clean_text(_meta(html_text, "og:description"))

    image = _meta(html_text, "og:image")
    if not image:
        tag = _first_tag_with_attr(
            html_text, "img", "id", "player_cover_img")
        if tag:
            image = _attrs(tag).get("src")
    image = _absolute(image)
    if image:
        # Ask the thumbnail host for the largest rendition it has.
        image = re.sub(r"w:\d+", "w:9999", image)

    canonical = _link(html_text, "canonical") or _meta(html_text, "og:url")
    canonical = _absolute(canonical) or url

    date = None
    time_match = re.search(
        r"<time\b[^>]*\bdatetime\s*=\s*[\"']([^\"']+)", html_text, re.I)
    if time_match:
        date = _parse_date(time_match.group(1))

    duration = _parse_duration(_meta(html_text, "og:video:duration"))
    if duration is None:
        stream_data = _js_object_after(
            html_text, r"(?:var|window\.)\s*stream_data\s*=\s*")
        length_match = re.search(
            r"['\"]?length['\"]?\s*:\s*(\d+)", stream_data)
        if length_match:
            duration = int(length_match.group(1))

    performers, tags = _parse_tags_and_performers(html_text)
    studio = _parse_studio(html_text)

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def _video_item_blocks(html_text: str) -> List[str]:
    starts = [
        match.start()
        for match in re.finditer(
            r'<div\b[^>]*\bdata-testid\s*=\s*["\']?video-item["\']?'
            r'(?![\w-])',
            html_text,
            re.I,
        )
    ]
    blocks = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(html_text)
        blocks.append(html_text[start:end])
    return blocks


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video result items from a search/listing page."""
    scenes = []
    seen = set()

    for block in _video_item_blocks(html_text):
        href = None
        title = None
        # The thumbnail anchor is not always closed in the current markup, so
        # scan opening tags instead of relying on paired <a>...</a> matches.
        for tag_match in re.finditer(r"<a\b([^>]*)>", block, re.I):
            attrs = _attrs(tag_match.group(1))
            candidate_href = attrs.get("href", "")
            if not re.search(r"/[0-9a-z]+/video/", candidate_href, re.I):
                continue
            if attrs.get("title"):
                title = _clean_text(attrs["title"])
                href = candidate_href
                break
            if href is None:
                href = candidate_href
        if not href:
            continue
        absolute = _absolute(href)
        if not absolute or absolute in seen:
            continue
        seen.add(absolute)

        image = None
        image_tag = re.search(r"<img\b[^>]*>", block, re.I)
        if image_tag:
            attrs = _attrs(image_tag.group(0))
            image = attrs.get("src") or attrs.get("data-src")
        image = _absolute(image)

        duration = None
        duration_match = re.search(
            r'data-testid\s*=\s*["\']?video-item-length["\']?[^>]*>'
            r'\s*([^<]+)',
            block,
            re.S | re.I,
        )
        if duration_match:
            duration = _parse_duration(duration_match.group(1))

        studio = None
        for tag_match in re.finditer(r"<a\b([^>]*)>", block, re.I):
            attrs = _attrs(tag_match.group(1))
            anchor_href = attrs.get("href", "")
            if attrs.get("data-testid") != "title":
                continue
            if "/channel/" in anchor_href or "/creator/" in anchor_href:
                tail = block[tag_match.end():tag_match.end() + 1500]
                inner = re.split(r"</a>", tail, maxsplit=1)[0]
                name = _clean_text(inner)
                if not name:
                    name = urllib.parse.unquote(
                        anchor_href.rstrip("/").rsplit("/", 1)[-1]
                    ).replace("+", " ").title()
                if name:
                    studio = {
                        "name": name,
                        "url": _absolute(anchor_href) or "",
                    }
                break

        fragment = {
            "title": title or "",
            "url": absolute,
            "image": image,
            "duration": duration,
            "studio": studio,
        }
        scenes.append(_without_empty(fragment))

    return scenes


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search spankbang.com by title and return scene fragments."""
    query = (title or "").strip()
    if not query:
        return []
    url = f"{BASE}/s/{urllib.parse.quote_plus(query)}/"
    scenes = parse_scene_list(http_text(url))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding, ids and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    # yt-dlp names files "Title [7xazo].mp4"; JDownloader uses "7xazo_Title".
    text = re.sub(
        r"(?i)\s*[\[\(\{]\s*[0-9a-z]{3,12}\s*[\]\)\}]\s*", " ", text)
    prefix = re.match(r"(?i)^\s*([0-9a-z]{3,12})[_\-\s]+", text)
    if prefix and re.search(r"\d", prefix.group(1)):
        text = text[prefix.end():]
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first."""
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


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching full scene fragment."""
    cleaned = clean_title(title)
    if not cleaned:
        return None

    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None

    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


def scene_id_from_filename(filename: str) -> Optional[str]:
    """Extract a scene id from a downloader file name."""
    base = os.path.basename(str(filename or ""))
    patterns = (
        r"\[([0-9a-z]{3,12})\]",
        r"\(([0-9a-z]{3,12})\)",
        r"^\s*([0-9a-z]{3,12})[_\-\s]",
    )
    for pattern in patterns:
        match = re.search(pattern, base, re.I)
        if not match:
            continue
        value = match.group(1).casefold()
        if value in FILENAME_NOISE:
            continue
        # Prefix ids in filenames are only convincing when they contain a
        # digit; bracketed ids are already strong signals.
        if pattern.startswith("^") and not re.search(r"\d", value):
            continue
        return value
    return None


# ---------------------------------------------------------------------------
# Performers and channels
# ---------------------------------------------------------------------------


def _performer_stats(html_text: str) -> Dict[str, str]:
    start = html_text.find('data-testid="profile-detail"')
    if start < 0:
        start = html_text.find("data-testid='profile-detail'")
    if start < 0:
        return {}
    block = html_text[start:start + 45000]

    stats: Dict[str, str] = {}
    for match in re.finditer(
            r"<span\b[^>]*>\s*([A-Za-z][A-Za-z ]{1,24}?):\s*"
            r"<em\b[^>]*>(.*?)</em>\s*</span>",
            block,
            re.S,
    ):
        label = _clean_text(match.group(1)).casefold()
        value = _clean_text(match.group(2))
        if label and value:
            stats[label] = value
    return stats


def _performer_bio(html_text: str) -> str:
    start = html_text.find('data-testid="profile-detail"')
    if start < 0:
        start = html_text.find("data-testid='profile-detail'")
    if start < 0:
        return ""
    block = html_text[start:start + 45000]
    candidates = [
        _clean_text(match.group(1))
        for match in re.finditer(r"<p\b[^>]*>(.*?)</p>", block, re.S)
    ]
    if not candidates:
        return ""
    bio = max(candidates, key=len)
    return bio if len(bio) >= 80 else ""


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a SpankBang pornstar/channel page into a performer fragment."""
    if _looks_like_cloudflare(html_text):
        raise ScraperError(CLOUDFLARE_ERROR)

    name_match = re.search(
        r'<h1\b[^>]*\bdata-testid\s*=\s*["\']?profile-name["\']?[^>]*>'
        r'(.*?)</h1>',
        html_text,
        re.S | re.I,
    )
    name = _clean_text(name_match.group(1)) if name_match else ""
    if not name:
        name = _clean_text(_meta(html_text, "og:title"))
        name = re.sub(r"(?i)\s+Porn Videos:.*$", "", name)
        name = re.sub(r"(?i)\s+-\s+SpankBang\s*$", "", name)
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    tag = _first_tag_with_attr(
        html_text, "img", "data-testid", "profile-detail-image")
    if tag:
        attrs = _attrs(tag)
        image = attrs.get("src") or attrs.get("data-src")
    if not image:
        image = _meta(html_text, "og:image")
    image = _absolute(image)

    stats = _performer_stats(html_text)
    bio = _performer_bio(html_text)

    ethnicity = stats.get("ethnicity")
    if ethnicity:
        ethnicity = ETHNICITY_MAP.get(
            ethnicity.casefold(), ethnicity)
    hair_color = stats.get("hair color")
    if hair_color:
        hair_color = HAIR_MAP.get(hair_color.casefold(), hair_color)

    if bio:
        details = bio
    else:
        summary = []
        for label in (
                "videos", "views", "subscribers", "age", "from",
                "ethnicity", "hair color", "height", "weight"):
            if stats.get(label):
                summary.append(f"{label.title()}: {stats[label]}")
        details = " · ".join(summary)

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "country": _country_code(stats.get("from")),
        "ethnicity": ethnicity,
        "hair_color": hair_color,
        "height": _dimension(stats.get("height"), "cm"),
        "weight": _dimension(stats.get("weight"), "kg"),
        "details": details,
    }
    return _without_empty(fragment)


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    if not text:
        raise ScraperError("Performer URL is empty")

    if not text.startswith(("http://", "https://")):
        if PERFORMER_PATH_RE.search("/" + text.lstrip("/")):
            text = f"{BASE}/{text.lstrip('/')}"
        else:
            text = f"{BASE}/{text.lstrip('/')}"

    parsed = urllib.parse.urlsplit(text)
    if not _is_spankbang_host(parsed.hostname or ""):
        raise ScraperError(f"Not a SpankBang performer URL: {value!r}")
    if not PERFORMER_PATH_RE.search(parsed.path):
        raise ScraperError(f"Not a SpankBang performer URL: {value!r}")

    return urllib.parse.urlunsplit(
        ("https", parsed.hostname or "spankbang.com",
         parsed.path, parsed.query, ""))


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a pornstar/channel/creator URL."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def _suggestion_entries(html_text: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for anchor in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S):
        attrs = _attrs(anchor.group(1))
        category = (attrs.get("data-category") or "").casefold()
        if category not in ("pornstar", "creator"):
            continue
        href = attrs.get("href", "")
        if not href:
            continue
        body = anchor.group(2)
        image = None
        image_tag = re.search(r"<img\b[^>]*>", body, re.I)
        if image_tag:
            image_attrs = _attrs(image_tag.group(0))
            image = image_attrs.get("src") or image_attrs.get("data-src")
            name = _clean_text(image_attrs.get("alt"))
        else:
            name = ""
        name = name or _clean_text(body)
        if not name:
            continue
        entries.append({
            "name": name,
            "url": _absolute(href) or "",
            "image": _absolute(image),
            "category": category,
        })
    return entries


def _alphabet_entries(html_text: str, wanted: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for anchor in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S):
        attrs = _attrs(anchor.group(1))
        href = attrs.get("href", "")
        if "/pornstar/" not in href:
            continue
        body = anchor.group(2)
        image_tag = re.search(r"<img\b[^>]*>", body, re.I)
        image = None
        name = ""
        if image_tag:
            image_attrs = _attrs(image_tag.group(0))
            image = image_attrs.get("src") or image_attrs.get("data-src")
            name = _clean_text(image_attrs.get("alt"))
        name = name or _clean_text(body)
        if not name:
            continue
        normalized = normalize_title(name)
        if wanted and wanted not in normalized and not normalized.startswith(
                wanted):
            continue
        entries.append({
            "name": name,
            "url": _absolute(href) or "",
            "image": _absolute(image),
        })
    return entries


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search the site's autocomplete and return performer fragments."""
    cleaned = (name or "").strip()
    if not cleaned:
        return []

    url = (
        f"{BASE}/api/search/search_bar_suggest?"
        f"term={urllib.parse.quote_plus(cleaned)}"
    )
    entries = _suggestion_entries(http_text(url))

    if not entries:
        wanted = normalize_title(cleaned)
        letter_match = re.search(r"[a-z0-9]", cleaned.casefold())
        if letter_match:
            letter = letter_match.group(0)
            entries = _alphabet_entries(
                http_text(f"{BASE}/pornstars_alphabet/{letter}"), wanted)

    deduped = []
    seen = set()
    for entry in entries:
        key = entry["url"].casefold()
        if key and key not in seen:
            seen.add(key)
            deduped.append(entry)

    wanted = normalize_name(cleaned)

    def rank(entry: Dict[str, Any]) -> Tuple[int, int, str]:
        exact = 0 if normalize_name(entry.get("name", "")) == wanted else 1
        category = 0 if entry.get("category") == "pornstar" else 1
        return (exact, category, str(entry.get("name", "")).casefold())

    deduped.sort(key=rank)
    return [
        {key: value for key, value in entry.items() if key != "category"}
        for entry in deduped[:limit]
    ]


def normalize_name(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Search by name and fetch the best matching performer page."""
    cleaned = (name or "").strip()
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
        if normalize_name(performer.get("name", "")) == normalize_name(
                cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise
    return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and scene_id_from(url):
        return fetch_scene(url)

    filename = ""
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        filename = str(files[0].get("path") or "")
    if filename:
        scene_id = scene_id_from_filename(filename)
        if scene_id:
            return fetch_scene(scene_id)

    title = payload.get("title") or ""
    if not title and filename:
        title = os.path.basename(filename)
    fragment = scene_for_title(str(title))
    return fragment or {}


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
        name = str(payload.get("name") or "")
        return search_performers(name, limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        name = str(payload.get("name") or "")
        performer = performer_for_name(name)
        return performer or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best_scene(results, query)
    rows = [
        {
            "title": scene.get("title"),
            "url": scene.get("url"),
            "duration": scene.get("duration"),
            "image": scene.get("image"),
            "studio": (scene.get("studio") or {}).get("name"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(
        fetch_performer(args.target), indent=2, ensure_ascii=False))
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
        description="Scrape spankbang.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: SPANKBANG_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL")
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
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy

    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            print(json.dumps(
                stash_action(args.stash, payload), ensure_ascii=False))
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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    sys.exit(main())
