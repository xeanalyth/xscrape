#!/usr/bin/env python3
"""Scrape performer metadata from indexxx.com.

Indexxx is an adult-model metadata catalogue. Model profiles live at
``/m/<slug>`` (legacy ``/models/<id>/<slug>/`` URLs redirect there) and carry
schema.org microdata, a flag country, website aliases, model tags that encode
physical attributes, and a user-submitted model info block. Search runs through
``/search/?query=<name>``.

The site is behind a Cloudflare challenge on this egress. The scraper retries a
blocked or challenged request through FlareSolverr/Byparr and persists the
solved clearance for later requests through the shared cookie store.

Two ways to use it:

* Standalone CLI (``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

Proxy support follows the environment Stash runs in: ``INDEXXX_PROXY`` (or
``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    note_response as _note_response,
    persist_solution as _persist_solution,
    request_with_session,
    solver_default_url as _solver_default_url,
)
from xscrape_common.images import get_image_data_url as _get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import (
    normalise_title as _normalise_title,
    pick_best as _pick_best_title,
)

BASE = "https://www.indexxx.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
)
PROXY_ENV_VARS = (
    "INDEXXX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("INDEXXX_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("INDEXXX_FLARESOLVERR_TIMEOUT_MS") or 50000)
FLARESOLVERR_SESSION = (
    os.environ.get("INDEXXX_FLARESOLVERR_SESSION") or "indexxx")

PERFORMER_PATH_RE = re.compile(
    r"/(?:m|models(?:/\d+)?)/(?P<slug>[^/?#]+)/?", re.I)
TAG_LINK_RE = re.compile(
    r'<a\b[^>]*href=["\']/tags/\d+/([^/"\']+)/?["\'][^>]*>(.*?)</a>',
    re.S | re.I,
)
MODEL_LINK_RE = re.compile(
    r'<a\b([^>]*class=["\'][^"\']*\bmodelLink3\b[^"\']*["\'][^>]*)>'
    r"(.*?)</a>",
    re.S | re.I,
)
ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
META_RE = re.compile(r"<meta\b[^>]*>", re.S | re.I)
GENERIC_KEYWORDS = {
    "photos", "photo", "galleries", "gallery", "videos", "video", "pics",
    "pictures", "images", "image", "indexxx", "indexxx.com",
}

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3,
    "mar": 3, "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9,
    "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11,
    "nov": 11, "december": 12, "dec": 12,
}

COUNTRY_MAP = {
    "american": "US", "usa": "US", "us": "US", "united states": "US",
    "united states of america": "US", "u.s.": "US", "u.s.a.": "US",
    "canadian": "CA", "canada": "CA",
    "british": "GB", "english": "GB", "scottish": "GB", "welsh": "GB",
    "united kingdom": "GB", "uk": "GB", "england": "GB",
    "scotland": "GB", "wales": "GB", "great britain": "GB",
    "irish": "IE", "ireland": "IE",
    "australian": "AU", "australia": "AU",
    "new zealander": "NZ", "new zealand": "NZ",
    "french": "FR", "france": "FR",
    "german": "DE", "germany": "DE",
    "italian": "IT", "italy": "IT",
    "spanish": "ES", "spain": "ES",
    "brazilian": "BR", "brazil": "BR",
    "japanese": "JP", "japan": "JP",
    "korean": "KR", "south korean": "KR", "south korea": "KR",
    "chinese": "CN", "china": "CN",
    "russian": "RU", "russia": "RU",
    "ukrainian": "UA", "ukraine": "UA",
    "czech": "CZ", "czechia": "CZ", "czech republic": "CZ",
    "hungarian": "HU", "hungary": "HU",
    "polish": "PL", "poland": "PL",
    "romanian": "RO", "romania": "RO",
    "mexican": "MX", "mexico": "MX",
    "colombian": "CO", "colombia": "CO",
    "argentinian": "AR", "argentine": "AR", "argentina": "AR",
    "venezuelan": "VE", "venezuela": "VE",
    "dutch": "NL", "netherlands": "NL",
    "belgian": "BE", "belgium": "BE",
    "swedish": "SE", "sweden": "SE",
    "norwegian": "NO", "norway": "NO",
    "danish": "DK", "denmark": "DK",
    "finnish": "FI", "finland": "FI",
    "swiss": "CH", "switzerland": "CH",
    "austrian": "AT", "austria": "AT",
    "portuguese": "PT", "portugal": "PT",
    "greek": "GR", "greece": "GR",
    "turkish": "TR", "turkey": "TR",
    "indian": "IN", "india": "IN",
    "filipino": "PH", "philippines": "PH",
    "thai": "TH", "thailand": "TH",
    "vietnamese": "VN", "vietnam": "VN",
    "south african": "ZA", "south africa": "ZA",
    "nigerian": "NG", "nigeria": "NG",
    "kenyan": "KE", "kenya": "KE",
    "lebanese": "LB", "lebanon": "LB",
    "israeli": "IL", "israel": "IL",
    "egyptian": "EG", "egypt": "EG",
    "moroccan": "MA", "morocco": "MA",
    "iranian": "IR", "iran": "IR",
    "iraqi": "IQ", "iraq": "IQ",
    "syrian": "SY", "syria": "SY",
    "jordanian": "JO", "jordan": "JO",
    "saudi": "SA", "saudi arabian": "SA", "saudi arabia": "SA",
    "emirati": "AE", "united arab emirates": "AE",
    "pakistani": "PK", "pakistan": "PK",
    "bangladeshi": "BD", "bangladesh": "BD",
    "sri lankan": "LK", "sri lanka": "LK",
    "nepali": "NP", "nepal": "NP",
    "indonesian": "ID", "indonesia": "ID",
    "malaysian": "MY", "malaysia": "MY",
    "singaporean": "SG", "singapore": "SG",
    "hong kong": "HK",
    "taiwanese": "TW", "taiwan": "TW",
    "croatian": "HR", "croatia": "HR",
    "serbian": "RS", "serbia": "RS",
    "slovak": "SK", "slovakia": "SK",
    "slovenian": "SI", "slovenia": "SI",
    "bulgarian": "BG", "bulgaria": "BG",
    "estonian": "EE", "estonia": "EE",
    "latvian": "LV", "latvia": "LV",
    "lithuanian": "LT", "lithuania": "LT",
    "belarusian": "BY", "belarus": "BY",
    "chilean": "CL", "chile": "CL",
    "peruvian": "PE", "peru": "PE",
    "ecuadorian": "EC", "ecuador": "EC",
    "uruguayan": "UY", "uruguay": "UY",
    "paraguayan": "PY", "paraguay": "PY",
    "cuban": "CU", "cuba": "CU",
    "dominican": "DO", "dominican republic": "DO",
    "puerto rican": "PR", "puerto rico": "PR",
}

GENDER_MAP = {
    "female": "Female",
    "woman": "Female",
    "male": "Male",
    "man": "Male",
    "trans female": "Transgender Female",
    "transgender female": "Transgender Female",
    "trans woman": "Transgender Female",
    "trans male": "Transgender Male",
    "transgender male": "Transgender Male",
    "trans man": "Transgender Male",
    "non-binary": "Non-Binary",
    "nonbinary": "Non-Binary",
}

HAIR_MAP = {
    "brown": "Brunette",
    "brunette": "Brunette",
    "blond": "Blonde",
    "blonde": "Blonde",
    "red": "Red",
    "redhead": "Red",
    "ginger": "Red",
    "black": "Black",
    "grey": "Gray",
    "gray": "Gray",
    "white": "White",
    "pink": "Pink",
    "purple": "Purple",
    "blue": "Blue",
    "green": "Green",
}

HAIR_TAG_MAP = {
    "blonde": "Blonde",
    "blond": "Blonde",
    "blonde.hair": "Blonde",
    "brunette": "Brunette",
    "brunette.hair": "Brunette",
    "brown.hair": "Brunette",
    "redhead": "Red",
    "red.hair": "Red",
    "ginger": "Red",
    "black.hair": "Black",
    "grey.hair": "Gray",
    "gray.hair": "Gray",
    "white.hair": "White",
    "pink.hair": "Pink",
    "purple.hair": "Purple",
    "blue.hair": "Blue",
    "green.hair": "Green",
}

ETHNICITY_TAG_MAP = {
    "caucasian": "Caucasian",
    "white": "Caucasian",
    "asian": "Asian",
    "ebony": "Black",
    "latina": "Latina",
    "latin": "Latina",
    "hispanic": "Hispanic",
    "indian": "Indian",
    "arab": "Arab",
    "middle.eastern": "Middle Eastern",
    "mixed": "Mixed",
}

_slug_cache: Dict[str, str] = {}
_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class BlockedError(ScraperError):
    """The site is behind a challenge that this egress cannot clear."""


# ---------------------------------------------------------------------------
# HTTP helpers (proxy + solver aware)
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override is not None:
        value = str(_proxy_override).strip()
        return _normalize_proxy(value) if value else None
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _env_cookie() -> Optional[str]:
    for name in ("INDEXXX_COOKIE", "INDEXXX_COOKIES"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _headers(url: Optional[str] = None) -> Dict[str, str]:
    target = url or BASE
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": HTML_ACCEPT,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    clearance = _clearance_headers(target, _proxy())
    if clearance.get("User-Agent"):
        headers["User-Agent"] = clearance["User-Agent"]
    cookie = clearance.get("Cookie") or _env_cookie()
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
        or "cf-mitigated" in head
        or "cf_chl_" in head
        or "challenge-platform" in head
        or "shield-challenge.js" in head
    )


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers(url)
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
    ]
    if headers.get("Cookie"):
        cmd += ["-H", f"Cookie: {headers['Cookie']}"]
    cmd += ["-w", "\n__HTTP_STATUS__%{http_code}", url]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset INDEXXX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.decode(
        "utf-8", "replace").rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text.strip() or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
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
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set INDEXXX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 5,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    body = str(solution.get("response") or "")
    if not body or _looks_like_challenge(body):
        return None
    return body


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    body: Optional[str] = None
    try:
        if proxy:
            if shutil.which("curl"):
                body = _curl_text(url, proxy)
            elif proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables")
            else:
                body = _urllib_text(url, proxy)
        else:
            body = _urllib_text(url, None)
    except ScraperError as exc:
        _note_response(url, exc.status, proxy)
        if exc.status not in (None, 403, 429, 503):
            raise
        body = None

    if body is not None and not _looks_like_challenge(body):
        _note_response(url, 200, proxy)
        return body

    solved = _flaresolverr_text(url)
    if solved is not None:
        return solved
    raise BlockedError(
        f"Request failed for {url}; Cloudflare did not clear and the solver "
        "is unavailable")


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> Tuple[bytes, str]:
    request_headers = _headers(url)
    if headers:
        request_headers.update(headers)
    proxy = _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    if proxy and shutil.which("curl"):
        cmd = [
            "curl", "-sS", "-L", "--compressed", "--max-time", str(int(timeout)),
            "--proxy", proxy,
        ]
        for key, value in request_headers.items():
            cmd.extend(["-H", f"{key}: {value}"])
        cmd.append(url)
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode != 0:
            raise ScraperError(f"Image request failed for {url}")
        return proc.stdout, ""
    request = urllib.request.Request(url, headers=request_headers)
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    with open_request(request, timeout=timeout) as response:
        return response.read(), response.headers.get_content_type() or ""


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None
                    ) -> Optional[str]:
    return _get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        referer=page_url, cache=cache)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split())


def _match(markup: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, markup, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for match in META_RE.finditer(markup or ""):
        tag = match.group(0)
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _canonical(markup: str, url: str) -> str:
    href = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    if not href:
        href = _meta(markup, "og:url")
    return _absolute(href, url) or url


def _slugify(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def _performer_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find an Indexxx model slug in {value!r}")
    return slug


def is_performer_url(value: Any) -> bool:
    text = str(value or "")
    if not re.search(r"(?i)(?:^|//)(?:www\.)?indexxx\.com/", text):
        return False
    return bool(PERFORMER_PATH_RE.search(text))


def performer_url_from(value: Any) -> str:
    return f"{BASE}/m/{_performer_slug_from(value)}"


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", text)
    if match:
        try:
            return _dt.date(
                int(match.group(1)), int(match.group(2)),
                int(match.group(3))).isoformat()
        except ValueError:
            return None
    match = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", text)
    if match:
        month = MONTHS.get(match.group(1).casefold())
        if month:
            try:
                return _dt.date(
                    int(match.group(3)), month, int(match.group(2))
                ).isoformat()
            except ValueError:
                return None
    match = re.match(r"(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})", text)
    if match:
        month = MONTHS.get(match.group(2).casefold())
        if month:
            try:
                return _dt.date(
                    int(match.group(3)), month, int(match.group(1))
                ).isoformat()
            except ValueError:
                return None
    return None


def _parse_height(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d+)\s*ft\s*(\d+)\s*in", text, re.I)
    if not match:
        match = re.search(r"(\d+)\s*'\s*[.,]?\s*(\d+)?", text)
    if match:
        feet = int(match.group(1))
        inches = int(match.group(2) or 0)
        return f"{round((feet * 12 + inches) * 2.54)} cm"
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return f"{round(float(match.group(1)))} cm"
    if re.fullmatch(r"\d{2,3}(?:\.\d+)?", text):
        return f"{round(float(text))} cm"
    return None


def _parse_weight(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)\b", text, re.I)
    if match:
        return f"{round(float(match.group(1)) * 0.45359237)} kg"
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return f"{round(float(match.group(1)))} kg"
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return f"{round(float(text))} kg"
    return None


def _country_code(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold().strip(" .")
    if key in COUNTRY_MAP:
        return COUNTRY_MAP[key]
    if re.fullmatch(r"[A-Za-z]{2}", text):
        return text.upper()
    return None


def _clean_value(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in {
            "none", "no", "n/a", "unknown", "not specified", "-", "null"}:
        return None
    return text


def _parse_model_facts(markup: str) -> Dict[str, str]:
    facts: Dict[str, str] = {}
    for match in re.finditer(
            r'<div\b[^>]*class=["\'][^"\']*\bmodelNote\b[^"\']*["\'][^>]*>'
            r"(.*?)</div>", markup, re.S | re.I):
        text = re.sub(
            r"(?i)<\s*br\s*/?\s*>", "\n", match.group(1))
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
        for line in text.splitlines():
            line = " ".join(line.split())
            if ":" not in line:
                continue
            label, value = line.split(":", 1)
            label = label.strip().casefold().rstrip(":")
            value = value.strip()
            if label and value:
                facts.setdefault(label, value)
    return facts


def _tag_entries(markup: str) -> List[Tuple[str, str]]:
    start = markup.find('id="tagBox"')
    if start >= 0:
        end = markup.find("Submitted Model Info", start)
        if end < 0:
            end = markup.find('<div class="model-snippet-box"', start)
        if end < 0:
            end = markup.find('<div class="clearfix"', start)
        if end < 0:
            end = min(len(markup), start + 30000)
        section = markup[start:end]
    else:
        section = markup
    entries: List[Tuple[str, str]] = []
    seen = set()
    for match in TAG_LINK_RE.finditer(section):
        slug = match.group(1).strip().casefold()
        text = _clean_text(match.group(2))
        if not text and not slug:
            continue
        key = (text.casefold(), slug)
        if key in seen:
            continue
        seen.add(key)
        entries.append((text, slug))
    return entries


def _tag_attributes(entries: List[Tuple[str, str]]) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    tags = [text.casefold().strip() for text, _slug in entries]
    slugs = [slug.casefold().strip() for _text, slug in entries]
    birthday = None
    birth_year = None

    for text, slug in entries:
        t = text.casefold().strip()
        s = slug.casefold().strip()

        match = (
            re.search(r"birth\.date=(\d{4})[.\-](\d{2})[.\-](\d{2})", t)
            or re.match(r"birth-date-(\d{4})-(\d{2})-(\d{2})", s)
        )
        if match and "birthdate" not in attrs:
            try:
                attrs["birthdate"] = _dt.date(
                    int(match.group(1)), int(match.group(2)),
                    int(match.group(3))).isoformat()
            except ValueError:
                pass
        match = re.search(r"birthday=(\d{1,2})[.\-](\d{1,2})", t)
        if match and birthday is None:
            birthday = (int(match.group(1)), int(match.group(2)))
        match = (
            re.search(r"birth\.year=(\d{4})", t)
            or re.match(r"birth-year-(\d{4})", s)
        )
        if match and birth_year is None:
            birth_year = int(match.group(1))

        match = (
            re.search(r"height=([0-9]+ft[0-9]+in|[0-9]+\s*cm)", t)
            or re.match(r"height-(.+)$", s)
        )
        if match and "height" not in attrs:
            height = _parse_height(match.group(1))
            if height:
                attrs["height"] = height
        match = (
            re.search(r"weight=([0-9]+(?:\.\d+)?\s*(?:lbs?|kg))", t)
            or re.match(r"weight-(.+)$", s)
        )
        if match and "weight" not in attrs:
            weight = _parse_weight(match.group(1))
            if weight:
                attrs["weight"] = weight
        match = (
            re.search(r"measurements=([^\s]+)", t)
            or re.match(r"measurements-(.+)$", s)
        )
        if match and "measurements" not in attrs:
            attrs["measurements"] = match.group(1).replace("-", "-").upper()
        match = (
            re.search(r"breast\.size=([0-9]+[a-z]+)", t)
            or re.match(r"breast-size-([0-9]+[a-z]+)", s)
        )
        if match and "measurements" not in attrs:
            attrs["measurements"] = match.group(1).upper()
        match = (
            re.search(r"country=([a-z .\-]+)", t)
            or re.match(r"country-(.+)$", s)
        )
        if match and "country" not in attrs:
            country = _country_code(match.group(1).replace("-", " "))
            if country:
                attrs["country"] = country
        match = (
            re.match(r"([a-z]+)\.eyes$", t)
            or re.match(r"([a-z]+)-eyes$", s)
        )
        if match and "eye_color" not in attrs:
            attrs["eye_color"] = match.group(1).capitalize()
        match = re.search(r"eyes=([a-z]+)", t)
        if match and "eye_color" not in attrs:
            attrs["eye_color"] = match.group(1).capitalize()
        if "hair_color" not in attrs and (t in HAIR_TAG_MAP or s in HAIR_TAG_MAP):
            attrs["hair_color"] = HAIR_TAG_MAP.get(t) or HAIR_TAG_MAP[s]
        if "ethnicity" not in attrs and (
                t in ETHNICITY_TAG_MAP or s in ETHNICITY_TAG_MAP):
            attrs["ethnicity"] = (
                ETHNICITY_TAG_MAP.get(t) or ETHNICITY_TAG_MAP[s])
        if t in {"tattoo", "tattoos"} or s in {"tattoo", "tattoos"}:
            attrs["tattoos"] = "Yes"
        if t in {"piercing", "piercings"} or s in {"piercing", "piercings"}:
            attrs["piercings"] = "Yes"

    if "birthdate" not in attrs and birthday and birth_year:
        try:
            attrs["birthdate"] = _dt.date(
                birth_year, birthday[0], birthday[1]).isoformat()
        except ValueError:
            pass
    if "hair_color" not in attrs and "brown" in tags:
        attrs["hair_color"] = "Brunette"
    return attrs


def _flag_country(markup: str) -> Optional[str]:
    name_pos = markup.find('id="model-name"')
    section = markup[max(0, name_pos - 500):name_pos + 3000] if name_pos >= 0 else markup
    for match in re.finditer(r"<span\b[^>]*flag-badge[^>]*>", section, re.I):
        title = _attr(match.group(0), "title")
        if title:
            return _country_code(title)
    return None


def _parse_aliases(markup: str, name: str, slug: str) -> Optional[str]:
    aliases: List[str] = []
    seen = {_normalise_title(name), _normalise_title(slug.replace("-", " "))}

    def add(value: Any) -> None:
        text = _clean_text(value).strip(" ,")
        if not text or text.casefold() in GENERIC_KEYWORDS:
            return
        key = _normalise_title(text)
        if not key or key in seen:
            return
        seen.add(key)
        aliases.append(text)

    keywords = _meta(markup, "keywords") or ""
    for part in keywords.split(","):
        add(part)
    for match in re.finditer(
            r'<span\b[^>]*class=["\'][^"\']*\balias\b[^"\']*["\'][^>]*>'
            r"(.*?)</span>", markup, re.S | re.I):
        add(match.group(1))
    return ", ".join(aliases) or None


def _split_card_name(value: Any) -> Tuple[str, Optional[str]]:
    text = _clean_text(value)
    match = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", text)
    if not match:
        return text, None
    name = match.group(1).strip()
    aliases = ", ".join(
        part.strip() for part in match.group(2).split(",") if part.strip())
    return name or text, aliases or None


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    if not markup or "Page Not Found" in markup[:3000]:
        raise ScraperError(f"Performer not found at {url}", status=404)
    name = _clean_text(_match(
        markup,
        r'<h1\b[^>]*id=["\']model-name["\'][^>]*>(.*?)</h1>',
    ) or _match(
        markup,
        r'<h1\b[^>]*itemprop=["\']name["\'][^>]*>(.*?)</h1>',
    ) or _meta(markup, "og:title"))
    if not name:
        raise ScraperError("Performer page has no name")

    canonical = _canonical(markup, url)
    slug = _performer_slug_from(canonical) if is_performer_url(canonical) else _slugify(name)

    image = _meta(markup, "og:image")
    if not image:
        img_tag = re.search(
            r'<img\b[^>]*itemprop=["\']image["\'][^>]*>',
            markup, re.S | re.I)
        if img_tag:
            image = _attr(img_tag.group(0), "src")
    if not image:
        img_tag = re.search(
            r'<img\b[^>]*class=["\'][^"\']*\bmodel-img\b[^"\']*["\'][^>]*>',
            markup, re.S | re.I)
        if img_tag:
            image = _attr(img_tag.group(0), "src")

    gender_raw = _meta(markup, "profile:gender") or ""
    gender = GENDER_MAP.get(gender_raw.casefold().strip()) or (
        gender_raw.strip().capitalize() or None)

    tags = _tag_entries(markup)
    attrs = _tag_attributes(tags)
    facts = _parse_model_facts(markup)

    country = _flag_country(markup) or attrs.get("country")
    if not country and facts.get("nationality"):
        country = _country_code(facts["nationality"])

    hair = attrs.get("hair_color")
    if not hair and facts.get("hair"):
        hair = HAIR_MAP.get(_clean_text(facts["hair"]).casefold(),
                            _clean_text(facts["hair"]).capitalize() or None)
    eye = attrs.get("eye_color")
    if not eye and facts.get("eyes"):
        eye = _clean_text(facts["eyes"]).capitalize()

    birthdate = attrs.get("birthdate")
    if not birthdate:
        birthdate = _parse_date(
            facts.get("birth date") or facts.get("birthdate")
            or facts.get("birthday"))

    height = attrs.get("height") or _parse_height(facts.get("height"))
    weight = attrs.get("weight") or _parse_weight(facts.get("weight"))
    measurements = attrs.get("measurements")
    if not measurements:
        raw = _clean_value(facts.get("measurements"))
        if raw:
            measurements = raw
    if not measurements and facts.get("breasts"):
        match = re.search(r"(\d+[A-Za-z]+)", facts["breasts"])
        if match:
            measurements = match.group(1).upper()

    ethnicity = attrs.get("ethnicity") or _clean_value(facts.get("ethnicity"))

    tattoos = attrs.get("tattoos")
    if not tattoos:
        raw = _clean_value(facts.get("tattoos"))
        if raw:
            tattoos = raw
    piercings = attrs.get("piercings")
    if not piercings:
        raw = _clean_value(facts.get("piercings"))
        if raw:
            piercings = raw

    aliases = _parse_aliases(markup, name, slug)
    fact_aliases = _clean_value(facts.get("aliases") or facts.get("aka"))
    if fact_aliases:
        merged = [aliases] if aliases else []
        merged.append(fact_aliases)
        aliases = ", ".join(part for part in merged if part)

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical,
        "image": _absolute(image, canonical),
        "aliases": aliases,
        "gender": gender,
        "birthdate": birthdate,
        "country": country,
        "ethnicity": ethnicity,
        "hair_color": hair,
        "eye_color": eye,
        "height": height,
        "weight": weight,
        "measurements": measurements,
        "tattoos": tattoos,
        "piercings": piercings,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_search_performers(markup: str,
                            limit: Optional[int] = None) -> List[Dict[str, Any]]:
    start = markup.find("Models found")
    end = markup.find("Search usage")
    section = markup[start:end] if start >= 0 and end > start else markup
    results: List[Dict[str, Any]] = []
    seen = set()
    for link in MODEL_LINK_RE.finditer(section):
        href = _attr(link.group(1), "href")
        if not href or "/m/" not in href:
            continue
        url = _absolute(href)
        if not url or url in seen:
            continue
        name, aliases = _split_card_name(link.group(2))
        if not name:
            continue
        seen.add(url)
        result: Dict[str, Any] = {"name": name, "url": url}
        if aliases:
            result["aliases"] = aliases
        results.append(result)
        if limit and len(results) >= limit:
            break
    return results


def _fetch_performer_profile(value: Any, embed: bool) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if embed and fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def fetch_performer(value: Any) -> Dict[str, Any]:
    return _fetch_performer_profile(value, embed=True)


def _try_direct_performer(name: str, embed: bool) -> Optional[Dict[str, Any]]:
    slug = _slugify(name)
    if not slug:
        return None
    try:
        profile = _fetch_performer_profile(slug, embed=embed)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return None
        raise
    if _normalise_title(str(profile.get("name") or "")) == \
            _normalise_title(name):
        return profile
    return None


def _search_performer_cards(query: str) -> List[Dict[str, Any]]:
    cleaned = _clean_text(query)
    if not cleaned:
        return []
    url = f"{BASE}/search/?" + urllib.parse.urlencode({"query": cleaned})
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_search_performers(markup)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    direct = _try_direct_performer(cleaned, embed=False)
    if direct is not None:
        direct.pop("image", None)
        return [direct][:limit]

    results = _search_performer_cards(cleaned)
    wanted = _normalise_title(cleaned)
    hydrated = 0
    for index, result in enumerate(results):
        if _normalise_title(str(result.get("name") or "")) != wanted:
            continue
        try:
            profile = _fetch_performer_profile(
                str(result.get("url") or ""), embed=False)
        except ScraperError:
            continue
        profile.pop("image", None)
        results[index] = profile
        hydrated += 1
        if hydrated >= 3:
            break
    return results[:limit]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    direct = _try_direct_performer(cleaned, embed=True)
    if direct is not None:
        return direct
    results = _search_performer_cards(cleaned)
    best = _pick_best_title(results, cleaned, keys=("name",))
    if not best:
        return None
    url = str(best.get("url") or "")
    if not url:
        return None
    try:
        return fetch_performer(url)
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and is_performer_url(url):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or "")) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape indexxx.com performer metadata (Stash fragments).")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["performerByURL", "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper",
    )
    sub = parser.add_subparsers(dest="command")
    performer = sub.add_parser("performer")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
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
            except Exception as exc:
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
