#!/usr/bin/env python3
"""Scrape scene and performer metadata from xvideos.com.

XVideos is server-rendered.  Scene data comes from the page's schema.org
``VideoObject`` JSON-LD block, the ``window.xv.conf`` JavaScript object (which
carries the performer and tag lists) and the visible metadata rows.  Performer
pages expose their profile fields under ``#pinfo-*``.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``XVIDEOS_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html
import http.client
import json
import os
import re
import shutil
import socket
import ssl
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

BASE = "https://www.xvideos.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 30
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "XVIDEOS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)

SCENE_ID_RE = re.compile(r"^[0-9a-z]{6,12}$", re.I)
SCENE_PATH_RE = re.compile(
    r"/(?:video[.\-]?|embedframe/)([0-9a-z]{6,12})(?:[/?#]|$)", re.I)
PERFORMER_PATH_RE = re.compile(r"/(?:models|profiles)/", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
MIRROR_HOSTS = (
    "xvideos.com",
    "xvideos.es",
    "xvideos2.com",
    "xvideos.red",
)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:xvideos\b\s*(?:[.\-]?\s*(?:com|es))?"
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

GENDER_MAP = {
    "woman": "Female",
    "women": "Female",
    "female": "Female",
    "man": "Male",
    "men": "Male",
    "male": "Male",
    "trans woman": "Transgender Female",
    "trans man": "Transgender Male",
    "transgender": "Transgender Female",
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

    for name in PROXY_ENV_VARS:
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


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl",
        "-sSL",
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
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset XVIDEOS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc

    return body.decode(charset, "replace")


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ScraperError("SOCKS proxy closed the connection")
        data += chunk
    return data


def _socks5_request(
        url: str, proxy: str) -> Tuple[str, int, Dict[str, str]]:
    """Perform one HTTP request through a SOCKS5 proxy.

    Stash's Docker image does not ship curl, and urllib has no SOCKS support.
    This small RFC 1928/1929 client keeps the scraper dependency-free in a
    SOCKS-proxied Stash container.
    """
    proxy_url = urllib.parse.urlsplit(proxy)
    if proxy_url.scheme.casefold() not in ("socks5", "socks5h"):
        raise ScraperError(f"Unsupported SOCKS proxy scheme: {proxy_url.scheme}")
    if not proxy_url.hostname:
        raise ScraperError("SOCKS proxy has no host")

    target = urllib.parse.urlsplit(url)
    if target.scheme.casefold() not in ("http", "https") or not target.hostname:
        raise ScraperError(f"Unsupported URL for SOCKS request: {url}")
    target_host = target.hostname
    target_port = target.port or (
        443 if target.scheme.casefold() == "https" else 80)

    sock = socket.create_connection(
        (proxy_url.hostname, proxy_url.port or 1080), timeout=TIMEOUT)
    try:
        username = urllib.parse.unquote(proxy_url.username or "")
        password = urllib.parse.unquote(proxy_url.password or "")
        methods = b"\x05\x02\x00\x02" if username else b"\x05\x01\x00"
        sock.sendall(methods)
        version, method = _recv_exact(sock, 2)
        if version != 5:
            raise ScraperError("SOCKS proxy returned a non-SOCKS5 greeting")
        if method == 2:
            user_bytes = username.encode("utf-8")
            pass_bytes = password.encode("utf-8")
            if len(user_bytes) > 255 or len(pass_bytes) > 255:
                raise ScraperError("SOCKS proxy credentials are too long")
            sock.sendall(
                b"\x01" + bytes([len(user_bytes)]) + user_bytes
                + bytes([len(pass_bytes)]) + pass_bytes)
            auth_version, auth_status = _recv_exact(sock, 2)
            if auth_version != 1 or auth_status != 0:
                raise ScraperError("SOCKS proxy authentication failed")
        elif method != 0:
            raise ScraperError("SOCKS proxy offered no supported auth method")

        host_bytes = target_host.encode("idna")
        if len(host_bytes) > 255:
            raise ScraperError("Hostname is too long for SOCKS5")
        sock.sendall(
            b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes
            + target_port.to_bytes(2, "big"))

        reply_version, reply_code, _, address_type = _recv_exact(sock, 4)
        if reply_version != 5 or reply_code != 0:
            raise ScraperError(
                f"SOCKS proxy could not connect (code {reply_code})")
        if address_type == 1:
            _recv_exact(sock, 4)
        elif address_type == 3:
            _recv_exact(sock, _recv_exact(sock, 1)[0])
        elif address_type == 4:
            _recv_exact(sock, 16)
        else:
            raise ScraperError("SOCKS proxy returned an unknown address type")
        _recv_exact(sock, 2)

        if target.scheme.casefold() == "https":
            context = ssl.create_default_context()
            sock = context.wrap_socket(sock, server_hostname=target_host)

        path = target.path or "/"
        if target.query:
            path += f"?{target.query}"
        host_header = target_host
        if target.port and target.port not in (80, 443):
            host_header = f"{target_host}:{target.port}"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            f"User-Agent: {USER_AGENT}\r\n"
            "Accept: text/html,application/xhtml+xml\r\n"
            "Accept-Language: en-US,en;q=0.9\r\n"
            f"Referer: {BASE}/\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("utf-8")
        sock.sendall(request)

        response = http.client.HTTPResponse(sock, method="GET")
        response.begin()
        body = response.read()
        status = response.status
        headers = {
            key.casefold(): value for key, value in response.getheaders()
        }
        return body.decode("utf-8", "replace"), status, headers
    finally:
        try:
            sock.close()
        except OSError:
            pass


def _socks5_text(url: str, proxy: str) -> str:
    current = url
    for _ in range(6):
        body, status, headers = _socks5_request(current, proxy)
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location")
            if not location:
                break
            current = urllib.parse.urljoin(current, location)
            continue
        if status >= 400:
            raise ScraperError(f"HTTP {status} for {current}", status=status)
        return body
    raise ScraperError(f"Too many redirects for {url}")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith(("socks5://", "socks5h://")):
            return _socks5_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "Only SOCKS5 proxies are supported without curl; install "
                "curl or use a socks5:// proxy URL"
            )
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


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


def _link(html_text: str, rel: str, hreflang: Optional[str] = None
          ) -> Optional[str]:
    wanted = rel.casefold()
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        attrs = _attrs(tag)
        rels = attrs.get("rel", "").casefold().split()
        if wanted not in rels:
            continue
        if hreflang and attrs.get("hreflang", "").casefold() != hreflang:
            continue
        if attrs.get("href"):
            return attrs["href"].strip()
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


def _json_ld_objects(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>',
            html_text,
            re.S | re.I,
    ):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict):
                objects.append(item)
    return objects


def _video_json_ld(html_text: str) -> Dict[str, Any]:
    for item in _json_ld_objects(html_text):
        types = item.get("@type")
        types = types if isinstance(types, list) else [types]
        if any("VideoObject" in str(kind) for kind in types):
            return item
    return {}


def _xv_conf(html_text: str) -> Dict[str, Any]:
    raw = _js_object_after(html_text, r"window\.xv\.conf\s*=\s*")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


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


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _is_xvideos_host(host: str) -> bool:
    host = (host or "").casefold()
    return any(
        host == mirror or host.endswith(f".{mirror}")
        for mirror in MIRROR_HOSTS
    )


def scene_id_from(value: Any) -> Optional[str]:
    """Accept a scene id or an XVideos video/embed URL."""
    text = str(value).strip()
    if SCENE_ID_RE.match(text):
        return text.casefold()

    match = SCENE_PATH_RE.search(text)
    if match:
        return match.group(1).casefold()
    return None


def scene_url_from(value: Any) -> str:
    """Normalise a scene id/URL to a canonical XVideos video page."""
    text = str(value).strip()
    if SCENE_ID_RE.match(text):
        scene_id = text.casefold()
    else:
        parsed = urllib.parse.urlsplit(
            text if "://" in text else f"https://{text.lstrip('/')}")
        if not _is_xvideos_host(parsed.hostname or ""):
            raise ScraperError(f"Not an XVideos scene URL: {value!r}")
        scene_id = scene_id_from(text)
        if not scene_id:
            raise ScraperError(
                f"Could not find an XVideos scene id in {value!r}")

    separator = "" if scene_id.isdigit() else "."
    return f"{BASE}/video{separator}{scene_id}/x"


def _parse_studio(html_text: str, data: Dict[str, Any]) -> Optional[Dict[str, str]]:
    block_match = re.search(
        r'<li\b[^>]*class\s*=\s*["\'][^"\']*\bmain-uploader\b[^"\']*["\']'
        r'[^>]*>(.*?)</li>',
        html_text,
        re.S | re.I,
    )
    if block_match:
        block = block_match.group(1)
        href = None
        for tag in re.findall(r"<a\b[^>]*>", block, re.I):
            attrs = _attrs(tag)
            candidate = attrs.get("href", "")
            if candidate and not candidate.startswith("/profiles/"):
                href = candidate
                break
        if href:
            name_match = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bname\b[^"\']*["\']'
                r'[^>]*>(.*?)'
                r'(?:<span\b[^>]*class\s*=\s*["\'][^"\']*'
                r'\buser-subscribe\b|</li>|$)',
                block,
                re.S | re.I,
            )
            name = _clean_text(name_match.group(1)) if name_match else ""
            if not name:
                name = _clean_text(block)
            if name:
                return {"name": name, "url": _absolute(href) or ""}

    uploader = data.get("uploader")
    uploader_url = data.get("uploader_url")
    if uploader:
        name = str(uploader).replace("-", " ").replace("_", " ").title()
        return {
            "name": name,
            "url": _absolute(uploader_url) if uploader_url else "",
        }
    return None


def _parse_performers(
        html_text: str, data: Dict[str, Any]) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()

    models = data.get("video_models")
    if isinstance(models, dict):
        values = models.values()
    elif isinstance(models, list):
        values = models
    else:
        values = []

    for model in values:
        if not isinstance(model, dict):
            continue
        name = _clean_text(model.get("name"))
        if not name:
            continue
        uri = model.get("uri")
        profile = model.get("profile")
        if isinstance(uri, str) and uri.startswith(("/models/", "/profiles/")):
            url = _absolute(uri)
        elif profile:
            url = f"{BASE}/models/{profile}"
        else:
            url = None
        key = (name.casefold(), (url or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        performers.append({"name": name, "url": url or ""})

    if performers:
        return performers

    # Fallback for pages whose window.xv.conf block is missing.
    for block in re.finditer(
            r'<li\b[^>]*class\s*=\s*["\'][^"\']*\bmodel\b[^"\']*["\']'
            r'[^>]*>(.*?)</li>',
            html_text,
            re.S | re.I,
    ):
        inner = block.group(1)
        href = None
        for tag in re.findall(r"<a\b[^>]*>", inner, re.I):
            attrs = _attrs(tag)
            candidate = attrs.get("href", "")
            if candidate.startswith(("/models/", "/profiles/")):
                href = candidate
                break
        name_match = re.search(
            r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bname\b[^"\']*["\']'
            r'[^>]*>(.*?)</span>',
            inner,
            re.S | re.I,
        )
        name = _clean_text(name_match.group(1)) if name_match else ""
        if not name:
            continue
        key = (name.casefold(), (href or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        performers.append({
            "name": name,
            "url": _absolute(href) if href else "",
        })

    return performers


def _parse_tags(html_text: str, data: Dict[str, Any]) -> List[Dict[str, str]]:
    tags = data.get("video_tags")
    if isinstance(tags, list):
        names = [_clean_text(tag) for tag in tags]
    else:
        names = []
        for match in re.finditer(
                r'<a\b[^>]*class\s*=\s*["\'][^"\']*\bis-keyword\b[^"\']*["\']'
                r'[^>]*href\s*=\s*["\']/tags/[^"\']*["\'][^>]*>(.*?)</a>',
                html_text,
                re.S | re.I,
        ):
            names.append(_clean_text(match.group(1)))
        if not names:
            for match in re.finditer(
                    r'<a\b[^>]*href\s*=\s*["\']/tags/[^"\']*["\']'
                    r'[^>]*class\s*=\s*["\'][^"\']*\bis-keyword\b[^"\']*["\']'
                    r'[^>]*>(.*?)</a>',
                    html_text,
                    re.S | re.I,
            ):
                names.append(_clean_text(match.group(1)))

    return [{"name": name} for name in _dedupe(
        [name for name in names if name])]


def _page_title(html_text: str) -> str:
    match = re.search(
        r'<h2\b[^>]*class\s*=\s*["\'][^"\']*\bpage-title\b[^"\']*["\']'
        r'[^>]*>(.*?)</h2>',
        html_text,
        re.S | re.I,
    )
    if not match:
        return ""
    text = re.sub(
        r'<span\b[^>]*class\s*=\s*["\'][^"\']*\b(?:duration|video-hd-mark)\b'
        r'[^"\']*["\'][^>]*>.*?</span>',
        " ",
        match.group(1),
        flags=re.S | re.I,
    )
    return _clean_text(text)


def _thumb_url(html_text: str) -> Optional[str]:
    match = re.search(
        r"setThumbUrl169\(\s*['\"]([^'\"]+)['\"]", html_text, re.I)
    if match:
        return _absolute(match.group(1))
    return None


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an XVideos video page into a Stash scene fragment."""
    video = _video_json_ld(html_text)
    conf = _xv_conf(html_text)
    data = conf.get("data") if isinstance(conf.get("data"), dict) else {}
    dyn = conf.get("dyn") if isinstance(conf.get("dyn"), dict) else {}

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
    if not title:
        title = _page_title(html_text)
    if title:
        title = re.sub(r"(?i)\s+-\s+XVIDEOS\.COM\s*$", "", title).strip()
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(video.get("description"))
    if not details:
        details = _clean_text(_meta(html_text, "og:description"))
    if not details:
        details = _clean_text(_meta(html_text, "description"))

    image = _thumb_url(html_text)
    if not image:
        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = thumbnail[0] if thumbnail else None
        if isinstance(thumbnail, dict):
            thumbnail = thumbnail.get("url") or thumbnail.get("contentUrl")
        image = _absolute(thumbnail)
    if not image:
        image = _absolute(_meta(html_text, "og:image"))
    if not image:
        image = _absolute(dyn.get("sfwthumb"))

    date = _parse_date(video.get("uploadDate"))
    if not date:
        date = _parse_date(_meta(html_text, "og:video:release_date"))

    duration = _parse_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(html_text, "og:duration"))
    if duration is None:
        duration_match = re.search(
            r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bduration\b[^"\']*["\']'
            r'[^>]*>(.*?)</span>',
            html_text,
            re.S | re.I,
        )
        if duration_match:
            duration = _parse_duration(duration_match.group(1))

    canonical = (
        _link(html_text, "alternate", "x-default")
        or _meta(html_text, "og:url")
        or url
    )
    canonical = _absolute(canonical) or url

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": _parse_studio(html_text, data),
        "performers": _parse_performers(html_text, data),
        "tags": _parse_tags(html_text, data),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def _video_blocks(html_text: str) -> List[str]:
    starts = [
        match.start()
        for match in re.finditer(
            r'<div\b[^>]*\bid\s*=\s*["\']video_[^"\']*["\']',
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

    for block in _video_blocks(html_text):
        href = None
        title = ""
        for tag in re.findall(r"<a\b[^>]*>", block, re.I):
            attrs = _attrs(tag)
            candidate = attrs.get("href", "")
            if not re.search(r"/video[.\-]?[0-9a-z]{6,12}/", candidate, re.I):
                continue
            if attrs.get("title"):
                href = candidate
                title = _clean_text(attrs["title"])
                break
            if href is None:
                href = candidate
        if not href:
            continue

        absolute = _absolute(href)
        if not absolute or absolute in seen:
            continue
        seen.add(absolute)

        if not title:
            title_match = re.search(
                r'<p\b[^>]*class\s*=\s*["\'][^"\']*\btitle\b[^"\']*["\']'
                r'[^>]*>\s*<a\b[^>]*>(.*?)</a>',
                block,
                re.S | re.I,
            )
            if title_match:
                title = _clean_text(re.sub(
                    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bduration\b'
                    r'[^"\']*["\'][^>]*>.*?</span>',
                    " ",
                    title_match.group(1),
                    flags=re.S | re.I,
                ))

        image = None
        image_tag = re.search(r"<img\b[^>]*>", block, re.I)
        if image_tag:
            attrs = _attrs(image_tag.group(0))
            image = attrs.get("data-src") or attrs.get("src")
        image = _absolute(image)

        duration = None
        duration_match = re.search(
            r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bduration\b[^"\']*["\']'
            r'[^>]*>(.*?)</span>',
            block,
            re.S | re.I,
        )
        if duration_match:
            duration = _parse_duration(duration_match.group(1))

        studio = None
        metadata_match = re.search(
            r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bmetadata\b[^"\']*["\']'
            r'[^>]*>(.*?)</p>',
            block,
            re.S | re.I,
        )
        if metadata_match:
            metadata = metadata_match.group(1)
            for tag in re.findall(r"<a\b[^>]*>", metadata, re.I):
                attrs = _attrs(tag)
                anchor_href = attrs.get("href", "")
                if not anchor_href or anchor_href.startswith(
                        ("/profiles/", "/models/")):
                    continue
                name_match = re.search(
                    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bname\b[^"\']*["\']'
                    r'[^>]*>(.*?)</span>',
                    metadata,
                    re.S | re.I,
                )
                name = _clean_text(name_match.group(1)) if name_match else ""
                if name:
                    studio = {
                        "name": name,
                        "url": _absolute(anchor_href) or "",
                    }
                break

        fragment = {
            "title": title,
            "url": absolute,
            "image": image,
            "duration": duration,
            "studio": studio,
        }
        scenes.append(_without_empty(fragment))

    return scenes


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search xvideos.com by title and return scene fragments."""
    query = (title or "").strip()
    if not query:
        return []
    url = f"{BASE}/?k={urllib.parse.quote_plus(query)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        # A no-result search answers 404; return an empty result set.
        if exc.status in (404, 410):
            return []
        raise
    scenes = parse_scene_list(markup)
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding, ids and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)\s*[\[\(\{]\s*[0-9a-z]{5,12}\s*[\]\)\}]\s*", " ", text)
    # JDownloader can prefix the id: "ahltct2658_Title".  Only strip the token
    # when it actually looks like an id; "Ass Traffic" must stay intact.
    prefix = re.match(r"(?i)^\s*([0-9a-z]{5,12})[_\-\s]+", text)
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
        r"\[([0-9a-z]{6,12})\]",
        r"\(([0-9a-z]{6,12})\)",
        r"^\s*([0-9]{6,12})[_\-\s]",
        r"^\s*([0-9a-z]{6,12})[_\-\s]",
        r"video[.\-]([0-9a-z]{6,12})",
    )
    for pattern in patterns:
        match = re.search(pattern, base, re.I)
        if not match:
            continue
        value = match.group(1).casefold()
        if not re.search(r"\d", value):
            continue
        return value
    return None


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def _pinfo(html_text: str, field: str) -> Optional[str]:
    match = re.search(
        rf'<p\b[^>]*\bid\s*=\s*["\']pinfo-{re.escape(field)}["\'][^>]*>'
        r'(.*?)</p>',
        html_text,
        re.S | re.I,
    )
    if not match:
        return None
    block = match.group(1)
    span = re.search(r"<span\b[^>]*>(.*?)</span>", block, re.S | re.I)
    value = _clean_text(span.group(1) if span else block)
    if ":" in value and not span:
        value = value.split(":", 1)[1].strip()
    return value or None


def _aliases(html_text: str) -> Optional[str]:
    value = _pinfo(html_text, "aliases")
    if not value:
        aka = re.search(
            r'<small\b[^>]*class\s*=\s*["\'][^"\']*\baka\b[^"\']*["\'][^>]*>'
            r'(.*?)</small>',
            html_text,
            re.S | re.I,
        )
        if aka:
            value = _clean_text(aka.group(1))
            value = re.sub(r"(?i)^AKA\s*", "", value).strip()
    if not value:
        return None
    names = [
        name.strip()
        for name in re.split(r"\s*,\s*", _clean_text(value))
        if name.strip()
    ]
    return ", ".join(_dedupe(names)) or None


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an XVideos model page into a Stash performer fragment."""
    name = ""
    name_match = re.search(
        r'<h2\b[^>]*class\s*=\s*["\'][^"\']*\bwith-aka\b[^"\']*["\'][^>]*>'
        r'.*?<strong\b[^>]*>(.*?)</strong>',
        html_text,
        re.S | re.I,
    )
    if name_match:
        name = _clean_text(name_match.group(1))
    if not name:
        title_match = re.search(
            r"<title\b[^>]*>(.*?)</title>", html_text, re.S | re.I)
        if title_match:
            name = _clean_text(title_match.group(1))
            name = re.sub(
                r"(?i)\s+-\s+(?:Model|Profile) page\s+-\s+XVIDEOS\.COM\s*$",
                "", name)
    if not name:
        name = _clean_text(_meta(html_text, "og:title"))
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    image_match = re.search(
        r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bprofile-pic\b[^"\']*["\']'
        r'[^>]*>.*?<img\b([^>]*)>',
        html_text,
        re.S | re.I,
    )
    if image_match:
        image = _attrs(image_match.group(1)).get("src")
    if not image:
        image = _meta(html_text, "og:image")
    image = _absolute(image)

    gender_value = _pinfo(html_text, "sex")
    gender = (
        GENDER_MAP.get(gender_value.casefold(), gender_value)
        if gender_value else None
    )
    country_value = _pinfo(html_text, "country")
    age = _pinfo(html_text, "age")
    city = _pinfo(html_text, "city")
    signed_up = _pinfo(html_text, "signedup")

    summary = []
    if gender:
        summary.append(f"Gender: {gender}")
    if age:
        summary.append(f"Age: {_clean_text(age)}")
    if country_value:
        summary.append(f"Country: {_clean_text(country_value)}")
    if city:
        summary.append(f"City: {city}")
    if signed_up:
        summary.append(f"Signed up: {signed_up}")

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "aliases": _aliases(html_text),
        "gender": gender,
        "country": _country_code(country_value),
        "details": "\n".join(summary),
    }
    return _without_empty(fragment)


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    if not text:
        raise ScraperError("Performer URL is empty")

    if "://" not in text and "/" not in text:
        slug = text.strip("/")
        if not slug:
            raise ScraperError(f"Could not find an XVideos performer in {value!r}")
        if re.search(r"\s", slug):
            slug = re.sub(r"[^a-z0-9]+", "-", slug.casefold()).strip("-")
        return f"{BASE}/models/{urllib.parse.quote(slug)}"

    if not text.startswith(("http://", "https://")):
        text = f"{BASE}/{text.lstrip('/')}"

    parsed = urllib.parse.urlsplit(text)
    if not _is_xvideos_host(parsed.hostname or ""):
        raise ScraperError(f"Not an XVideos performer URL: {value!r}")
    match = re.search(r"/(?:models|profiles)/([^/?#]+)", parsed.path)
    if not match:
        raise ScraperError(f"Not an XVideos performer URL: {value!r}")
    return f"{BASE}/models/{match.group(1)}"


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a model/profile URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def _profile_blocks(html_text: str) -> List[str]:
    starts = [
        match.start()
        for match in re.finditer(
            r'<div\b[^>]*\bid\s*=\s*["\']profile_[^"\']*["\']',
            html_text,
            re.I,
        )
    ]
    blocks = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(html_text)
        # Do not swallow the first video card that follows the profile card.
        video_start = html_text.find('<div id="video_', start, end)
        if video_start >= 0:
            end = video_start
        blocks.append(html_text[start:end])
    return blocks


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search XVideos for model/profile cards."""
    cleaned = (name or "").strip()
    if not cleaned:
        return []

    url = f"{BASE}/?k={urllib.parse.quote_plus(cleaned)}"
    html_text = http_text(url)
    entries: List[Dict[str, Any]] = []
    seen = set()

    for block in _profile_blocks(html_text):
        href = None
        for tag in re.findall(r"<a\b[^>]*>", block, re.I):
            attrs = _attrs(tag)
            candidate = attrs.get("href", "")
            if candidate.startswith(("/models/", "/profiles/")):
                href = candidate
                break
        if not href:
            continue
        absolute = _absolute(href)
        if not absolute or absolute in seen:
            continue

        display = ""
        name_match = re.search(
            r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bprofile-name\b[^"\']*["\']'
            r'[^>]*>(.*?)</p>',
            block,
            re.S | re.I,
        )
        if name_match:
            display = _clean_text(name_match.group(1))
        if not display:
            image_tag = re.search(r"<img\b[^>]*>", block, re.I)
            if image_tag:
                display = _clean_text(_attrs(image_tag.group(0)).get("alt"))
        if not display:
            continue

        image = None
        image_tag = re.search(r"<img\b[^>]*>", block, re.I)
        if image_tag:
            attrs = _attrs(image_tag.group(0))
            image = (
                attrs.get("data-src")
                or attrs.get("data-sfwthumb")
                or attrs.get("src")
            )

        seen.add(absolute)
        entries.append({
            "name": display,
            "url": absolute,
            "image": _absolute(image),
        })

    wanted = normalize_title(cleaned)

    def rank(entry: Dict[str, Any]) -> Tuple[int, str]:
        exact = 0 if normalize_title(entry.get("name", "")) == wanted else 1
        return (exact, str(entry.get("name", "")).casefold())

    entries.sort(key=rank)
    return entries[:limit]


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

    # Last resort: the name's slug.  Useful when the search page does not
    # surface a model card for a valid /models/<slug> page.
    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.casefold()).strip("-")
    if slug:
        try:
            performer = fetch_performer(slug)
        except ScraperError as exc:
            if exc.status == 404:
                return None
            raise
        if normalize_name(performer.get("name", "")) == normalize_name(
                cleaned):
            return performer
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
        description="Scrape xvideos.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: XVIDEOS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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
        "performer", help="Print a performer fragment for a URL or slug")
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
    except BrokenPipeError:  # e.g. piped into head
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
