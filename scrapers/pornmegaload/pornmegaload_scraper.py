#!/usr/bin/env python3
"""Scrape scene and performer metadata from the Porn Mega Load network.

Porn Mega Load is the flagship tour site of the Score Group network.  The
network sites share one server-rendered layout:

* a scene page carries the title, date, duration, description, tags and the
  performers in ``Featuring:``;
* a model page carries the name, photo, measurements and vital statistics;
* listing/search pages use ``i-title`` cards.

The sites sit behind a small JavaScript cookie challenge (``tsg_verified``).
The scripts send the cookie directly, which is all the challenge sets.

Use it as a Stash script scraper (``--stash <action>``) or from the command
line (``scene``, ``search``, ``performer``, ``performers``, ``batch``).

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``PML_PROXY`` (or ``--proxy``) overrides, then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.  SOCKS
proxies are normalised to ``socks5h://`` and use ``curl`` for remote DNS.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PML_PROXY",
    "PORNMEGALOAD_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
VERIFICATION_COOKIE = "tsg_verified=true"

# The main sites in the Porn Mega Load network.  Scene and model paths differ
# slightly per site, so the parser keys off the shared page furniture instead
# of a per-domain path table.
DOMAINS = {
    "pornmegaload.com": "Porn Mega Load",
    "scoreland.com": "Scoreland",
    "scoreland2.com": "Scoreland 2",
    "scoreclassics.com": "Score Classics",
    "scorevideos.com": "Score Videos",
    "18eighteen.com": "18 Eighteen",
    "40somethingmag.com": "40 Something Mag",
    "50plusmilfs.com": "50 Plus MILFs",
    "60plusmilfs.com": "60 Plus MILFs",
    "analqts.com": "Anal QTs",
    "bootyliciousmag.com": "Bootylicious Mag",
    "legsex.com": "Leg Sex",
    "naughtymag.com": "Naughty Mag",
    "xlgirls.com": "XL Girls",
}

DEFAULT_DOMAIN = "pornmegaload.com"
DEFAULT_BASE = f"https://www.{DEFAULT_DOMAIN}"

STUDIO_NAMES = {
    "pornmegaload": "Porn Mega Load",
    "scoreland": "Scoreland",
    "scoreland2": "Scoreland 2",
    "scoreclassics": "Score Classics",
    "scorevideos": "Score Videos",
    "18eighteen": "18 Eighteen",
    "40somethingmag": "40 Something Mag",
    "50plusmilfs": "50 Plus MILFs",
    "60plusmilfs": "60 Plus MILFs",
    "analqts": "Anal QTs",
    "bootyliciousmag": "Bootylicious Mag",
    "legsex": "Leg Sex",
    "naughtymag": "Naughty Mag",
    "xlgirls": "XL Girls",
}

EXCLUDED_PATH_PARTS = {
    "porn-models",
    "male-performer",
    "teen-babes",
    "big-boob-models",
    "models",
    "browse",
    "videos-tag",
    "updates-tag",
    "site-categories",
    "site-map",
    "search-es",
}

# Scene URLs are <listing>/<performer>/<id>/ on every network site.  The
# listing segment changes per site, so only exclude known non-scene sections.
SCENE_PATH_RE = re.compile(
    r"^/(?P<section>[a-z0-9-]+)/(?P<slug>[^/?#]+)/(?P<id>\d+)/?$",
    re.I,
)
MODEL_PATH_RE = re.compile(
    r"^/(?P<section>[a-z0-9-]*(?:models?|babes|performers?))"
    r"/(?P<slug>[^/?#]+)/(?P<id>\d+)/?$",
    re.I,
)
MALE_PATH_RE = re.compile(r"/male-performer/", re.I)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_SUFFIX_RE = re.compile(
    r"\s*(?:\||-)\s*(?:Porn\s*Mega\s*Load|Scoreland|18\s*Eighteen|"
    r"40\s*Something\s*Mag|50\s*Plus\s*MILFs|60\s*Plus\s*MILFs|"
    r"Bootylicious\s*Mag|XL\s*Girls|Naughty\s*Mag|Anal\s*QTs|Leg\s*Sex)"
    r"\s*$",
    re.I,
)
COUNTRY_MAP = {
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "canada": "CA",
    "united kingdom": "GB",
    "england": "GB",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "italy": "IT",
    "spain": "ES",
    "brazil": "BR",
    "mexico": "MX",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "poland": "PL",
    "romania": "RO",
    "ukraine": "UA",
    "russia": "RU",
}

ETHNICITY_MAP = {
    "white": "White",
    "caucasian": "White",
    "black": "Black",
    "african american": "Black",
    "asian": "Asian",
    "latina": "Hispanic",
    "latino": "Hispanic",
    "hispanic": "Hispanic",
    "indian": "Indian",
    "middle eastern": "Middle Eastern",
    "mixed": "Mixed",
    "other": "Other",
}

HAIR_MAP = {
    "blonde": "Blonde",
    "blond": "Blonde",
    "brunette": "Brunette",
    "brown": "Brunette",
    "black": "Black",
    "red": "Red",
    "auburn": "Auburn",
    "gray": "Gray",
    "grey": "Gray",
    "bald": "Bald",
    "other": "Other",
}

SOCKS_HINT = (
    "curl is required for SOCKS proxies; install curl or unset the proxy "
    "environment variables."
)


class ScraperError(RuntimeError):
    """Raised when a site cannot be read or returns unexpected data."""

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


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Cookie": VERIFICATION_COOKIE,
    }


def _curl_text(url: str, proxy: str) -> str:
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
        f"Cookie: {VERIFICATION_COOKIE}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset PML_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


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
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PML_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _curl_cffi_text(url: str, proxy: Optional[str]) -> Optional[str]:
    """Fetch a JS bot-check page with browser impersonation when available."""
    try:
        from curl_cffi import requests
    except ImportError:
        return None
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        response = requests.get(
            url, impersonate="chrome", proxies=proxies, timeout=TIMEOUT)
    except Exception:
        return None
    if response.status_code >= 400:
        return None
    return response.text


def _is_bot_check(text: str) -> bool:
    return ("Verifying Browser" in (text or "")
            or "navigator.webdriver" in (text or ""))


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded HTML, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            text = _curl_text(url, proxy)
        elif proxy.lower().startswith("socks"):
            raise ScraperError(SOCKS_HINT)
        else:
            text = _urllib_text(url, proxy)
    else:
        text = _urllib_text(url, None)
    if _is_bot_check(text):
        impersonated = _curl_cffi_text(url, proxy)
        if impersonated is not None:
            return impersonated
    return text


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _clean_url(value: Any) -> str:
    """Remove tracking queries/fragments from a network URL."""
    text = html.unescape(str(value or "").strip())
    if text.startswith("//"):
        text = "https:" + text
    parsed = urllib.parse.urlsplit(text)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    kept = [(k, v) for k, v in query if k.lower() != "nats"]
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path,
         urllib.parse.urlencode(kept), "")
    )


def domain_from_url(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    parsed = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
    host = (parsed.hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    if host in DOMAINS:
        return host
    for suffix in DOMAINS:
        if host.endswith("." + suffix):
            return suffix
    raise ScraperError(f"Unsupported Porn Mega Load network URL: {value!r}")


def base_from_url(value: Any) -> str:
    parsed = urllib.parse.urlsplit(str(value or "").strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return DEFAULT_BASE


def site_name(value: Any) -> str:
    try:
        domain = domain_from_url(value)
    except ScraperError:
        return "Porn Mega Load"
    return DOMAINS.get(domain, "Porn Mega Load")


def is_scene_url(value: Any) -> bool:
    try:
        domain_from_url(value)
    except ScraperError:
        return False
    parsed = urllib.parse.urlsplit(_clean_url(value))
    match = SCENE_PATH_RE.match(parsed.path)
    if not match:
        return False
    return match.group("section").casefold() not in EXCLUDED_PATH_PARTS


def is_model_url(value: Any) -> bool:
    try:
        domain_from_url(value)
    except ScraperError:
        return False
    parsed = urllib.parse.urlsplit(_clean_url(value))
    if MALE_PATH_RE.search(parsed.path):
        return bool(MODEL_PATH_RE.match(parsed.path))
    match = MODEL_PATH_RE.match(parsed.path)
    return bool(match)


def _absolute_url(base: str, value: Any) -> Optional[str]:
    if value is None:
        return None
    text = html.unescape(str(value)).strip()
    if not text:
        return None
    if text.startswith("//"):
        scheme = urllib.parse.urlsplit(base).scheme or "https"
        text = f"{scheme}:{text}"
    return urllib.parse.urljoin(base, text)


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s*(?:Read More|Show more|Read more)\s*\u00bb?", " ", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _img_src(block: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", block, re.I | re.S):
        for name in ("data-src", "data-original", "src"):
            value = _attr(tag, name)
            if value and not value.startswith("data:"):
                return value
    return None


def _anchors(block: str, base: str) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", block, re.S | re.I):
        href = _attr(match.group(0), "href")
        if not href:
            continue
        name = _clean_text(match.group(2))
        if not name or name.casefold() in {"and", "suggest", "+ | suggest"}:
            continue
        url = _absolute_url(base, href)
        if not url:
            continue
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": _clean_url(url)})
    return results


def _og(html_text: str, prop: str) -> Optional[str]:
    wanted = prop.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        name = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _meta(html_text: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        tag_name = (_attr(tag, "name") or _attr(tag, "property") or "").casefold()
        if tag_name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return _clean_url(_absolute_url(fallback, href) or fallback)
    og_url = _og(html_text, "og:url")
    if og_url:
        return _clean_url(_absolute_url(fallback, og_url) or fallback)
    return _clean_url(fallback)


def _document_title(html_text: str) -> Optional[str]:
    return _clean_text(_match(html_text, r"(?is)<title\b[^>]*>(.*?)</title>"))


def _strip_site_suffix(title: Optional[str]) -> Optional[str]:
    if not title:
        return None
    return _clean_text(SITE_SUFFIX_RE.sub("", str(title)))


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


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Duration / date helpers
# ---------------------------------------------------------------------------


def _parse_duration(value: Any) -> Optional[int]:
    """Parse seconds, ``MM:SS``/``HH:MM:SS`` or ``23 mins`` text."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None

    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text,
        re.I,
    )
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None

    if ":" in text:
        numbers = []
        for part in text.split(":"):
            digits = re.search(r"\d+", part)
            if not digits:
                return None
            numbers.append(int(digits.group(0)))
        total = 0
        for number in numbers:
            total = total * 60 + number
        return total or None
    return None


_DATE_FORMATS = (
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d/%m/%Y",
)


def _relative_date(value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    text = text.casefold()
    now = now or _now()
    if text in {"today", "just now"}:
        return now.date().isoformat()
    if text == "yesterday":
        return (now.date() - _dt.timedelta(days=1)).isoformat()
    match = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        text,
    )
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (now - moments[unit]).date().isoformat()


def _date(value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() in {"N/A", "UNKNOWN"}:
        return None
    text = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    text = text.replace("..,", ",")

    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    match = re.search(r"\b(\d{4})(\d{2})(\d{2})\b", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    for fmt in _DATE_FORMATS:
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return _relative_date(text, now)


def _as_int(value: Any) -> Optional[int]:
    match = re.search(r"\d+", str(value or ""))
    if not match:
        return None
    number = int(match.group(0))
    return number if number > 0 else None


def _imperial_height_cm(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d+)\s*'\s*(\d+)", text)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        return str(round(feet * 30.48 + inches * 2.54))
    match = re.search(r"(\d+)\s*(?:ft|feet)\s*(\d+)?", text, re.I)
    if match:
        feet = int(match.group(1))
        inches = int(match.group(2) or 0)
        return str(round(feet * 30.48 + inches * 2.54))
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    return None


def _weight_kg(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)) * 0.45359237)))
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    return None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_title(html_text: str) -> Optional[str]:
    title = _match(
        html_text,
        r'<h1[^>]*itemprop=["\']headline["\'][^>]*>(.*?)</h1>',
    )
    if not title:
        for match in re.finditer(
                r"<h1\b[^>]*>(.*?)</h1>", html_text, re.S | re.I):
            candidate = _clean_text(match.group(1))
            if candidate and "watch our videos" not in candidate.casefold():
                title = candidate
                break
    if title:
        return _clean_text(title)

    for value in (_og(html_text, "og:title"), _document_title(html_text)):
        cleaned = _strip_site_suffix(value)
        if cleaned:
            return cleaned
    return None


def _scene_stat(html_text: str, label: str) -> Optional[str]:
    return _match(
        html_text,
        rf'<span class="label">\s*{re.escape(label)}:\s*</span>\s*'
        rf'<span class="value">\s*(.*?)\s*</span>',
    )


def _scene_date(html_text: str) -> Optional[str]:
    value = _scene_stat(html_text, "Date")
    if value:
        parsed = _date(value)
        if parsed:
            return parsed

    for prop in ("datePublished", "uploadDate"):
        value = _match(
            html_text,
            rf'itemprop=["\']{prop}["\'][^>]*content=["\']([^"\']+)["\']',
        )
        if value:
            parsed = _date(value)
            if parsed:
                return parsed
    return None


def _scene_duration(html_text: str) -> Optional[int]:
    value = _scene_stat(html_text, "Duration")
    if value:
        return _parse_duration(value)
    value = _match(
        html_text,
        r'itemprop=["\']duration["\'][^>]*content=["\']([^"\']+)["\']',
    )
    return _parse_duration(value) if value else None


def _scene_details(html_text: str) -> Optional[str]:
    candidates: List[str] = []
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        if (_attr(tag, "itemprop") or "").casefold() != "description":
            continue
        value = _attr(tag, "content")
        if value:
            candidates.append(value)
    if candidates:
        return _clean_details(max(candidates, key=len))

    for pattern in (
        r'<div[^>]*itemprop=["\']articleBody["\'][^>]*>(.*?)</div>',
        r'<div class="p-desc[^"]*"[^>]*>(.*?)</div>\s*</div>',
        r'<div class="videodesc[^"]*"[^>]*>(.*?)</div>',
    ):
        value = _match(html_text, pattern)
        if value:
            cleaned = _clean_details(value)
            if cleaned:
                return cleaned

    for value in (_og(html_text, "og:description"), _meta(html_text, "description")):
        cleaned = _clean_details(value)
        if cleaned and "porn mega load" not in cleaned.casefold():
            return cleaned
    return None


def _scene_image(html_text: str, base: str) -> Optional[str]:
    for prop in ("image", "thumbnailUrl"):
        for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
            if (_attr(tag, "itemprop") or "").casefold() == prop.casefold():
                value = _attr(tag, "content")
                if value:
                    url = _absolute_url(base, value)
                    if url:
                        return url
    for value in (_og(html_text, "og:image"), _meta(html_text, "image")):
        url = _absolute_url(base, value)
        if url:
            return url
    return None


def _scene_studio(html_text: str, base: str) -> Optional[Dict[str, str]]:
    slug = None
    match = re.search(
        r"scoreuniverse\.com/([^/]+)/(?:scenes|gallys)/", html_text, re.I)
    if match:
        slug = match.group(1)
    if not slug:
        match = re.search(r"/from-([a-z0-9-]+)\.(?:gif|png|jpg)", html_text, re.I)
        if match:
            slug = match.group(1)
    if slug:
        name = STUDIO_NAMES.get(slug.casefold(), slug.replace("-", " ").title())
        return {"name": name}
    name = site_name(base)
    return {"name": name}


def _scene_performers(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        r'Featuring:\s*</span>\s*<span class="value">(.*?)</span>',
    )
    performers: List[Dict[str, str]] = []
    for entry in _anchors(block or "", base):
        performer = {"name": entry["name"]}
        if entry.get("url"):
            performer["url"] = entry["url"]
        if MALE_PATH_RE.search(entry.get("url", "")):
            performer["gender"] = "MALE"
        performers.append(performer)
    return performers


def _scene_tags(html_text: str) -> List[Dict[str, str]]:
    tags: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r'<a\b[^>]*href="[^"]*/(?:updates-tag|videos-tag)/[^"]*"[^>]*>'
            r'(.*?)</a>',
            html_text,
            re.S | re.I,
    ):
        name = _clean_text(match.group(1))
        if not name or name.casefold() in {"see all", "4k porn"}:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append({"name": name})
    return tags


def parse_scene(
        html_text: str, url: str, domain: Optional[str] = None) -> Dict[str, Any]:
    """Convert a Porn Mega Load network scene page into a Stash fragment."""
    domain = domain or domain_from_url(url)
    base = base_from_url(url)
    canonical = _canonical_url(html_text, url)

    title = _scene_title(html_text)
    if not title:
        raise ScraperError("Scene has no title")

    fragment = {
        "title": title,
        "url": canonical,
        "date": _scene_date(html_text),
        "image": _scene_image(html_text, canonical),
        "duration": _scene_duration(html_text),
        "details": _scene_details(html_text),
        "studio": _scene_studio(html_text, canonical),
        "performers": _scene_performers(html_text, canonical),
        "tags": _scene_tags(html_text),
    }
    return _without_empty(fragment)


# ---------------------------------------------------------------------------
# Listing / search parsing
# ---------------------------------------------------------------------------


def _listing_chunk(html_text: str, position: int) -> str:
    start = html_text.rfind('<div class="li-item', 0, position)
    if start < 0:
        start = max(0, position - 4000)
    end = html_text.find('<div class="li-item', position + 1)
    if end < 0:
        end = min(len(html_text), position + 6000)
    return html_text[start:end]


def parse_scene_list(html_text: str, base: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from a listing or search page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        attrs, inner = match.groups()
        classes = _attr(f'<a {attrs}>', "class") or ""
        if "i-title" not in classes.casefold():
            continue
        href = _attr(f'<a {attrs}>', "href")
        if not href:
            continue
        url = _absolute_url(base, href)
        if not url or not is_scene_url(url) or url in seen:
            continue
        title = _clean_text(inner) or _clean_text(_attr(f'<a {attrs}>', "title"))
        if not title:
            continue
        seen.add(url)
        chunk = _listing_chunk(html_text, match.start())
        image = _absolute_url(base, _img_src(chunk))
        duration = _parse_duration(_match(
            chunk, r'class="time-ol[^"]*"[^>]*>(.*?)</div>'))
        date = _date(_match(chunk, r'class="i-date[^"]*"[^>]*>(.*?)</small>'))
        scene = {
            "title": title,
            "url": _clean_url(url),
            "image": image,
            "duration": duration,
            "date": date,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = SITE_SUFFIX_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if normalize_title(str(item.get("title") or item.get("name") or "")) == wanted:
            return item
    for item in candidates:
        candidate = normalize_title(
            str(item.get("title") or item.get("name") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search the Porn Mega Load tour by title.

    The search form posts to ``/search-es/`` and redirects to a slug URL.  A
    direct GET of that slug is normally enough; as a fallback we scan the first
    few pages of the update listing, which is what the network exposes to
    anonymous visitors.
    """
    cleaned = _clean_title(title)
    if not cleaned:
        return []

    query = urllib.parse.quote(_slugify(cleaned), safe="")
    candidates = [f"{DEFAULT_BASE}/search-es/{query}/"]
    for page in range(1, 4):
        candidates.append(
            f"{DEFAULT_BASE}/hd-porn-scenes/?page={page}")

    results: List[Dict[str, Any]] = []
    seen = set()
    for url in candidates:
        try:
            parsed = parse_scene_list(http_text(url), DEFAULT_BASE, limit=limit)
        except ScraperError as exc:
            if exc.status == 404:
                continue
            if results:
                break
            raise
        for scene in parsed:
            key = scene.get("url")
            if key and key not in seen:
                seen.add(key)
                results.append(scene)
        if results:
            break
    return results[:limit]


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a Porn Mega Load network scene URL: {value!r}")
    return parse_scene(http_text(url), url)


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = _clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = pick_best(results, cleaned)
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


def _performer_name(html_text: str) -> Optional[str]:
    heading = _clean_text(_match(html_text, r"(?is)<h1\b[^>]*>(.*?)</h1>"))
    if heading:
        name = re.sub(
            r"['\u2019]s?\s+Profile\s*$", "", heading, flags=re.I).strip()
        if name:
            return name
    title = _document_title(html_text)
    if title:
        match = re.search(r"Porn Model\s*-\s*(.*?)\s*\(\d+\)", title, re.I)
        if match:
            return _clean_text(match.group(1))
        return _strip_site_suffix(title)
    return None


def _performer_stats(html_text: str) -> Dict[str, str]:
    stats: Dict[str, str] = {}
    for match in re.finditer(
        r'<span class="label">\s*([^<:]+):\s*</span>\s*'
        r'<span class="value">\s*(.*?)\s*</span>',
        html_text,
        re.S | re.I,
    ):
        label = _clean_text(match.group(1))
        value = _clean_text(match.group(2))
        if label and value:
            stats[label.casefold()] = value
    return stats


def _performer_image(html_text: str, base: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", html_text, re.I | re.S):
        src = _attr(tag, "src") or _attr(tag, "data-src")
        if src and "/modeldir/data/photos/" in src:
            return _absolute_url(base, src)
    for value in (_og(html_text, "og:image"), _meta(html_text, "image")):
        url = _absolute_url(base, value)
        if url:
            return url
    return None


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a network model page into a Stash performer fragment."""
    base = base_from_url(url)
    canonical = _canonical_url(html_text, url)
    name = _performer_name(html_text)
    if not name:
        raise ScraperError("Performer has no name")

    stats = _performer_stats(html_text)
    gender = "MALE" if MALE_PATH_RE.search(canonical) else "FEMALE"

    birthdate = _date(stats.get("birthday") or stats.get("birth date"))
    country = None
    location = stats.get("location")
    if location:
        country = COUNTRY_MAP.get(location.split(",")[-1].strip().casefold())

    measurements = stats.get("measurements")
    bra_size = stats.get("bra size")
    if bra_size and measurements and re.match(r"\d+-\d+-\d+$", measurements):
        measurements = f"{bra_size}-{measurements.split('-', 1)[1]}"
    elif bra_size and not measurements:
        measurements = bra_size

    fragment = {
        "name": name,
        "url": canonical,
        "image": _performer_image(html_text, canonical),
        "gender": gender,
        "birthdate": birthdate,
        "country": country,
        "ethnicity": ETHNICITY_MAP.get((stats.get("ethnicity") or "").casefold()),
        "hair_color": HAIR_MAP.get((stats.get("hair color") or "").casefold()),
        "height": _imperial_height_cm(stats.get("height")),
        "weight": _weight_kg(stats.get("weight")),
        "measurements": measurements,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not url.startswith(("http://", "https://", "//")):
        raise ScraperError(f"Not a performer URL: {value!r}")
    absolute = _absolute_url(DEFAULT_BASE + "/", url) or url
    if not is_model_url(absolute):
        raise ScraperError(f"Not a Porn Mega Load network performer URL: {value!r}")
    return parse_performer(http_text(absolute), absolute)


def _parse_model_index(html_text: str, base: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        tag = match.group(0)
        href = _attr(tag, "href")
        if not href:
            continue
        url = _absolute_url(base, href)
        if not url or not is_model_url(url):
            continue
        name = _clean_text(match.group(2)) or _clean_text(_attr(tag, "title"))
        if name:
            name = re.sub(
                r"\s+(?:Porn Mega Load|Scoreland|18 Eighteen|"
                r"40 Something Mag|50 Plus MILFs|60 Plus MILFs|"
                r"Bootylicious Mag|XL Girls|Naughty Mag|Anal QTs|"
                r"Leg Sex)\s+Profile\s*$",
                "",
                name,
                flags=re.I,
            ).strip()
        if not name or "no-model" in url.casefold():
            continue
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        entries.append({"name": name, "url": _clean_url(url)})
    return entries


def search_performers(
        name: str, limit: int = 20, max_pages: int = 10) -> List[Dict[str, str]]:
    wanted = normalize_title(name)
    if not wanted:
        return []
    letter = re.sub(r"[^A-Za-z]", "", name[:1]).upper()
    if not letter:
        return []

    entries: List[Dict[str, str]] = []
    seen = set()
    for page in range(1, max_pages + 1):
        index_url = f"{DEFAULT_BASE}/porn-models/browse/{letter}/"
        if page > 1:
            index_url += f"?page={page}"
        try:
            page_entries = _parse_model_index(
                http_text(index_url), DEFAULT_BASE)
        except ScraperError as exc:
            if exc.status == 404:
                break
            raise
        new_entries = [
            entry for entry in page_entries
            if entry["url"].casefold() not in seen
        ]
        if not new_entries:
            break
        for entry in new_entries:
            seen.add(entry["url"].casefold())
            entries.append(entry)
        if any(
            normalize_title(entry["name"]) == wanted
            for entry in new_entries
        ):
            break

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
        if normalize_title(performer.get("name", "")) == normalize_title(cleaned):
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
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)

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
    if url and is_model_url(url):
        return fetch_performer(url)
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
    results = search_scenes(args.target, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.target, limit=args.limit)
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
        description="Scrape Porn Mega Load network metadata (Stash fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PML_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("target")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser(
        "performers", help="Search performers by name")
    performers.add_argument("target")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the public update listing."""
    if kind not in {"scene", "auto", "all"}:
        return []
    scenes = parse_scene_list(
        http_text(f"{DEFAULT_BASE}/hd-porn-scenes/?page=1"),
        DEFAULT_BASE, limit=limit or 20)
    return [{"url": scene["url"], "title": scene["title"]} for scene in scenes]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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
