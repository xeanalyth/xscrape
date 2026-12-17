#!/usr/bin/env python3
"""Scrape scene and performer metadata from BoyFriendTV.

BoyFriendTV is a gay tube site served on boyfriend.tv, boyfriendtv.in,
boyfriendtv.com and their mirror domains (boyfriendtv3.com, bftv.tv, bftv.gay,
boyfriendtv.net, boyfriendtv.org, boyfriendtv.fun, boyfriendtv.im,
boyfriendtv.xyz, boyfriendtv.xxx, boyfriendtv.info, boyfriendtv.me,
boyfriendtv.ws, boyfriendfans.com, boyfriendstar.com and boyfriendfan.com).
Video pages publish a schema.org ``VideoObject`` block
with the title, tags, thumbnail, duration and performers; performer pages
publish a ``ProfilePage`` whose ``mainEntity`` is a ``Person``.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The site enforces age verification for Australian and some other egresses and
Cloudflare may challenge datacentre proxies.  Set ``BOYFRIENDTV_COOKIES`` to a
``Cookie:`` header from a verified browser session (or pass ``--cookies``) when
the gate is active.  ``BOYFRIENDTV_PROXY`` overrides the standard proxy
variables.

When a request is age-gated or Cloudflare-challenged the scraper retries the
page through FlareSolverr (``BOYFRIENDTV_FLARESOLVERR_URL`` or
``FLARESOLVERR_URL``, default ``http://flaresolverr:8191/v1``).  The configured
proxy is handed to FlareSolverr as well, because a direct browser on an
age-gated egress only sees the gate.

No third-party Python packages are required.  ``curl_cffi`` is used when it is
installed to improve Cloudflare tolerance, with a urllib/curl fallback.
"""

from __future__ import annotations

import argparse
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.cookies import CookieStore
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.flaresolverr import solver_proxy_config as _solver_proxy_config
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

BASE = "https://www.boyfriend.tv"
IMAGE_HOST = "cc.boyfriendtv.com"
IMAGE_MIRROR_HOST_RE = re.compile(
    r"^cc\.(?:boyfriend\.tv|bftv\.(?:tv|gay)"
    r"|boyfriendtv\.(?:in|com|net|org|fun|im|xyz|xxx|info|me|ws)"
    r"|boyfriendfans\.com|boyfriendstar\.com|boyfriendfan\.com)$",
    re.I)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "BOYFRIENDTV_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
COOKIES_ENV = "BOYFRIENDTV_COOKIES"
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("BOYFRIENDTV_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
# FlareSolverr solve window in milliseconds. A cold Cloudflare solve takes
# roughly 80 seconds on the current proxy, so allow enough time for an
# unattended scrape. Stash's built-in 60-second HTTP fetch timeout applies to
# YAML scrapers, not script scrapers; the Scrape Orchestrator plugin has its own
# preview timeout (45 seconds by default) and must be raised separately.
def _timeout_ms(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


FLARESOLVERR_TIMEOUT = _timeout_ms(
    "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000)
FLARESOLVERR_WARM_TIMEOUT = _timeout_ms(
    "BOYFRIENDTV_FLARESOLVERR_WARM_TIMEOUT_MS", 150000)
FLARESOLVERR_SESSION = (
    os.environ.get("BOYFRIENDTV_FLARESOLVERR_SESSION") or "boyfriendtv")

SCENE_PATH_RE = re.compile(r"/(?:videos|embed)/(?P<id>\d+)(?:/|$)")
PERFORMER_PATH_RE = re.compile(r"/(?:pornstars|creators)/[^/?#]+")
VIDEO_ID_RE = re.compile(r"^\d+$")
DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)
TAG_LINK_RE = re.compile(
    r'<a[^>]+href="[^"]*/tags/[^"]*"[^>]*>(.*?)</a>', re.S | re.I)
TAG_ITEM_RE = re.compile(
    r'<a[^>]+class="[^"]*\btag-item\b[^"]*"[^>]*>(.*?)</a>', re.S | re.I)
TAG_NOISE = {'tags', 'pornstars', 'creators', 'channels'}
MODEL_LINK_RE = re.compile(
    r'<a[^>]+href="(/pornstars/[^"]+|/creators/[^"]+)"[^>]*'
    r'(?:title="([^"]*)")?[^>]*>(.*?)</a>', re.S | re.I)
INFO_ITEM_RE = re.compile(
    r"<li[^>]*>\s*<span>([^<]+):</span>\s*(.*?)\s*</li>", re.S | re.I)

_proxy_override: Optional[str] = None
_cookies_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


class BlockedError(ScraperError):
    """The age gate or Cloudflare rejected this egress and no cookie solved it."""


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _cookie_store() -> CookieStore:
    return CookieStore()


def _cookies(url: Optional[str] = None) -> Optional[str]:
    if _cookies_override:
        return _cookies_override
    target = url or BASE
    store = _cookie_store()
    value = store.seed_from_env((COOKIES_ENV,), target)
    if value:
        return value
    return store.header(target)


def _headers(referer: Optional[str] = None,
             url: Optional[str] = None) -> Dict[str, str]:
    target = url or BASE
    clearance = {} if _cookies_override else _clearance_headers(
        target, _proxy())
    headers = {
        "User-Agent": clearance.get("User-Agent") or USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    cookies = _cookies(target)
    if clearance.get("Cookie"):
        cookies = "; ".join(
            part for part in (cookies, clearance["Cookie"]) if part)
    if cookies:
        headers["Cookie"] = cookies
    if referer:
        headers["Referer"] = referer
    return headers


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


def _cffi_text(url: str, proxy: Optional[str],
               referer: Optional[str]) -> Optional[str]:
    try:
        from curl_cffi import requests as cffi_requests
    except Exception:
        return None
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        response = cffi_requests.get(
            url, headers=_headers(referer, url), proxies=proxies,
            impersonate="chrome", timeout=TIMEOUT, allow_redirects=True)
    except Exception as exc:  # pragma: no cover - network path
        raise ScraperError(
            f"Request failed for {url}: {exc}. Set BOYFRIENDTV_PROXY/HTTPS_PROXY "
            "or BOYFRIENDTV_COOKIES if the site is blocked.") from exc
    _cookie_store().update_from_url(
        url, cookies=getattr(response, "cookies", None))
    if response.status_code >= 400:
        hint = ""
        if response.status_code == 403:
            hint = (" Cloudflare or the age gate rejected the request; set "
                    "BOYFRIENDTV_COOKIES from a verified browser session or use "
                    "a residential proxy.")
            raise BlockedError(
                f"HTTP {response.status_code} for {url}.{hint}")
        raise ScraperError(
            f"HTTP {response.status_code} for {url}.")
    return response.text


def _curl_text(url: str, proxy: str, referer: Optional[str]) -> str:
    clearance = {} if _cookies_override else _clearance_headers(url, proxy)
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", clearance.get("User-Agent") or USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ]
    cookies = _cookies(url)
    if clearance.get("Cookie"):
        cookies = "; ".join(
            part for part in (cookies, clearance["Cookie"]) if part)
    if cookies:
        cmd += ["-H", f"Cookie: {cookies}"]
    if referer:
        cmd += ["-H", f"Referer: {referer}"]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "BOYFRIENDTV_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or str(proc.returncode)
        if "403" in stderr:
            raise BlockedError(
                f"HTTP 403 for {url}. Cloudflare or the age gate rejected the "
                "request; set BOYFRIENDTV_COOKIES from a verified browser "
                "session.")
        raise ScraperError(f"Request failed for {url}: {stderr}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str],
                 referer: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(referer, url))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            set_cookies = response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise BlockedError(
                f"HTTP 403 for {url}. Cloudflare or the age gate rejected the "
                "request; set BOYFRIENDTV_COOKIES from a verified browser "
                "session.") from exc
        raise ScraperError(f"HTTP {exc.code} for {url}.") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set BOYFRIENDTV_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    _cookie_store().update_from_url(url, set_cookies)
    return body.decode("utf-8", "replace")


def _direct_text(url: str, proxy: Optional[str],
                 referer: Optional[str]) -> str:
    if not proxy:
        text = _cffi_text(url, None, referer)
        if text is None:
            text = _urllib_text(url, None, referer)
    elif shutil.which("curl"):
        text = _cffi_text(url, proxy, referer)
        if text is None:
            text = _curl_text(url, proxy, referer)
    else:
        text = _cffi_text(url, proxy, referer)
        if text is None:
            text = _urllib_text(url, proxy, referer)
    return text


def _flaresolverr_payload(url: str, proxy: Optional[str]) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    solver_proxy = _solver_proxy_config(proxy)
    if solver_proxy:
        payload["proxy"] = solver_proxy
    if FLARESOLVERR_SESSION:
        payload["session"] = FLARESOLVERR_SESSION
    return payload


def _flaresolverr_post(payload: Dict[str, Any],
                       timeout: float) -> Optional[Dict[str, Any]]:
    request = urllib.request.Request(
        FLARESOLVERR_URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    # FlareSolverr is a local service; never send it through the external proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.load(exc)
        except (OSError, ValueError):
            return None
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return data if isinstance(data, dict) else None


def _flaresolverr_session(proxy: Optional[str],
                          recreate: bool = False) -> Optional[str]:
    session = FLARESOLVERR_SESSION
    if not session or not FLARESOLVERR_URL:
        return None
    if recreate:
        _flaresolverr_post(
            {"cmd": "sessions.destroy", "session": session}, timeout=15)
    else:
        # Reuse the live session when present and create only when it is
        # missing. Stash and yt-dlp use separate session names so a concurrent
        # scrape cannot drive the same browser tab.
        status = _flaresolverr_post({"cmd": "sessions.list"}, timeout=10)
        if (status and str(status.get("status") or "").casefold() == "ok"
                and session in (status.get("sessions") or [])):
            return session
    create: Dict[str, Any] = {"cmd": "sessions.create", "session": session}
    solver_proxy = _solver_proxy_config(proxy)
    if solver_proxy:
        create["proxy"] = solver_proxy
    data = _flaresolverr_post(create, timeout=15)
    if not data or str(data.get("status") or "").casefold() != "ok":
        # Two processes can create the same named session concurrently; one
        # gets an "already exists" error. Re-check before giving up so both
        # clients reuse the session that was just created.
        status = _flaresolverr_post({"cmd": "sessions.list"}, timeout=10)
        if (status and str(status.get("status") or "").casefold() == "ok"
                and session in (status.get("sessions") or [])):
            return session
        return None
    return session


def _session_failed(data: Optional[Dict[str, Any]]) -> bool:
    """Return True when FlareSolverr reports a broken browser/session."""
    if not isinstance(data, dict):
        return False
    if str(data.get("status") or "").casefold() == "ok":
        return False
    message = str(data.get("message") or "").casefold()
    return any(token in message for token in (
        "invalid session id", "session deleted", "session not found",
        "session invalid", "browser has closed", "tab crashed",
        "cannot connect to chrome", "chrome not reachable",
        "unable to receive message from renderer", "disconnected",
        "connection refused", "no such session",
    ))


def _flaresolverr_fetch(url: str, proxy: Optional[str],
                        session: Optional[str],
                        max_timeout: int) -> Optional[Dict[str, Any]]:
    payload = _flaresolverr_payload(url, proxy)
    payload["maxTimeout"] = max_timeout
    if session:
        payload["session"] = session
    else:
        payload.pop("session", None)
    data = _flaresolverr_post(
        payload, timeout=max_timeout / 1000 + 10)
    if _session_failed(data) and session:
        session = _flaresolverr_session(proxy, recreate=True)
        if session:
            payload["session"] = session
            data = _flaresolverr_post(payload, timeout=max_timeout / 1000 + 10)
    return data


def _flaresolverr_text(url: str, proxy: Optional[str] = None,
                       max_timeout: int = FLARESOLVERR_TIMEOUT) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return None when unavailable."""
    if not FLARESOLVERR_URL:
        return None
    # A named session keeps the solved Cloudflare clearance warm: the first
    # request pays for the challenge, later requests return in seconds.
    session = _flaresolverr_session(proxy)
    data = _flaresolverr_fetch(url, proxy, session, max_timeout)
    if not data or str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    html_text = solution.get("response")
    return str(html_text) if html_text else None


def warm_session(url: str = BASE) -> Dict[str, Any]:
    """Solve the challenge once so later Stash scrapes return quickly."""
    if not FLARESOLVERR_URL:
        raise ScraperError("FlareSolverr is not configured")
    proxy = _proxy()
    session = _flaresolverr_session(proxy, recreate=True)
    if not session:
        raise ScraperError(
            f"Could not create a FlareSolverr session at {FLARESOLVERR_URL}")
    data = _flaresolverr_fetch(url, proxy, session, FLARESOLVERR_WARM_TIMEOUT)
    if not data or str(data.get("status") or "").casefold() != "ok":
        message = str((data or {}).get("message") or "no response")
        raise ScraperError(f"FlareSolverr warm-up failed: {message}")
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    text = str(solution.get("response") or "")
    _check_blocked(text, url)
    return {"session": session, "url": url, "bytes": len(text)}


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    error: Optional[ScraperError] = None
    try:
        text = _direct_text(url, proxy, referer)
        _check_blocked(text, url)
        return text
    except ScraperError as exc:
        error = exc
    solved = _flaresolverr_text(url, proxy)
    if solved is not None:
        try:
            _check_blocked(solved, url)
            return solved
        except ScraperError as exc:
            error = exc
    assert error is not None
    raise error


def _check_blocked(text: str, url: str) -> None:
    if "Age Verification is required" in text:
        raise BlockedError(
            f"Age verification required for {url}. The site asks Australian "
            "and some other egresses to verify through AgeVerif; set "
            f"{COOKIES_ENV} to a Cookie header from a verified session or use "
            "a non-gated egress.")
    if ("Just a moment..." in text or "cf-chl-" in text
            or "Attention Required! | Cloudflare" in text):
        raise BlockedError(
            f"Cloudflare challenge for {url}. Set a cf_clearance cookie in "
            f"{COOKIES_ENV} or use a residential proxy.")


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(value))
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _absolute(base: str, url: str) -> str:
    return urllib.parse.urljoin(base, url)


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    match = DURATION_RE.match(text)
    if match:
        days, hours, minutes, seconds = match.groups()
        total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                 + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) or None
    if ":" in text:
        try:
            total = 0
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})",
                      str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _ld_objects(text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _ld_video(text: str) -> Dict[str, Any]:
    for item in _ld_objects(text):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


def _ld_person(text: str) -> Dict[str, Any]:
    for item in _ld_objects(text):
        if str(item.get("@type", "")).casefold() != "profilepage":
            continue
        entity = item.get("mainEntity")
        if isinstance(entity, dict):
            return entity
    for item in _ld_objects(text):
        if str(item.get("@type", "")).casefold() == "person":
            return item
    return {}


def _meta(text: str, name: str) -> Optional[str]:
    match = re.search(
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(name)}["\'][^>]+'
        rf'content=["\'](.*?)["\']', text or "", re.S | re.I)
    if not match:
        match = re.search(
            rf'<meta[^>]+content=["\'](.*?)["\'][^>]+'
            rf'(?:property|name)=["\']{re.escape(name)}["\']', text or "",
            re.S | re.I)
    return _html.unescape(match.group(1)).strip() if match else None


def _image_from(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, list):
        for item in value:
            image = _image_from(item)
            if image:
                return image
    if isinstance(value, dict):
        for key in ("url", "contentUrl", "thumbnailUrl"):
            image = _image_from(value.get(key))
            if image:
                return image
    return None


def normalise_image_url(url: Optional[str]) -> Optional[str]:
    """Point Cloudflare-challenged ``cc.*`` image hosts at the working CDN.

    Performer pages and search cards sometimes return image URLs on
    ``cc.bftv.tv`` or ``cc.boyfriendtv.in``, which answer Stash's image fetch
    with HTTP 403. The same paths on ``cc.boyfriendtv.com`` are served
    publicly.
    """
    if not url:
        return url
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if IMAGE_MIRROR_HOST_RE.match(host):
        return urllib.parse.urlunsplit((
            parts.scheme or "https", IMAGE_HOST, parts.path, parts.query,
            parts.fragment))
    return url


def _tags(text: str, video: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    keywords = video.get("keywords")
    if isinstance(keywords, list):
        names.extend(str(item) for item in keywords)
    elif isinstance(keywords, str):
        names.extend(keywords.split(","))
    for raw in TAG_LINK_RE.findall(text or ""):
        names.append(_clean(raw))
    for raw in TAG_ITEM_RE.findall(text or ""):
        names.append(_clean(raw))
    names = [name for name in names
             if name and name[0].isalnum()
             and name.casefold() not in TAG_NOISE]
    return _normalise_tag_list(names)


def _performers(text: str, video: Dict[str, Any], base: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    actors = video.get("actor")
    if isinstance(actors, dict):
        actors = [actors]
    if isinstance(actors, list):
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            name = _clean(actor.get("name"))
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            item = {"name": name}
            url = actor.get("url")
            if isinstance(url, str) and url.strip():
                item["url"] = _absolute(base, url.strip())
            performers.append(item)
    if performers:
        return performers
    for href, title, body in MODEL_LINK_RE.findall(text or ""):
        name = _clean(title) or _clean(body)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performers.append({"name": name, "url": _absolute(base, href)})
    return performers


def parse_scene(text: str, url: str) -> Dict[str, Any]:
    _check_blocked(text, url)
    video = _ld_video(text)
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
    title = (_clean(video.get("name"))
             or _clean(_match(r"<h1[^>]*>(.*?)</h1>", text))
             or _clean(_meta(text, "og:title")))
    if not title:
        raise ScraperError("Scene page has no title")

    image = _image_from(video.get("thumbnailUrl")) or _meta(text, "og:image")
    if image:
        image = normalise_image_url(_absolute(base, image))

    canonical = (video.get("mainEntityOfPage")
                 or _meta(text, "og:url") or url)
    if isinstance(canonical, dict):
        canonical = canonical.get("@id") or canonical.get("url") or url
    canonical = _absolute(base, str(canonical))

    description = _meta(text, "og:description") or _clean(video.get("description"))
    tags = _tags(text, video)
    performers = _performers(text, video, base)

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(video.get("duration")),
        "details": description or None,
        "tags": tags,
        "performers": performers,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_performer(text: str, url: str) -> Dict[str, Any]:
    _check_blocked(text, url)
    person = _ld_person(text)
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
    name = (_clean(person.get("name"))
            or _clean(_match(r'<h1[^>]*class="[^"]*username[^"]*"[^>]*>(.*?)</h1>', text))
            or _clean(_meta(text, "og:title")))
    if not name:
        raise ScraperError("Performer page has no name")

    info: Dict[str, str] = {}
    for label, value in INFO_ITEM_RE.findall(text or ""):
        info[_clean(label).casefold()] = _clean(value)

    image = _image_from(person.get("image")) or _meta(text, "og:image")
    if image:
        image = normalise_image_url(_absolute(base, image))

    height = None
    height_value = person.get("height")
    if isinstance(height_value, dict):
        height_value = height_value.get("value")
    if height_value not in (None, ""):
        match = re.search(r"\d+", str(height_value))
        height = int(match.group(0)) if match else None
    if height is None:
        match = re.search(r"(\d+)\s*cm", info.get("height", ""), re.I)
        height = int(match.group(1)) if match else None

    circumcised = None
    dick = info.get("dick", "").casefold()
    if dick in {"cut", "circumcised"}:
        circumcised = True
    elif dick in {"uncut", "uncircumcised"}:
        circumcised = False

    tag_names = [_clean(raw) for raw in TAG_LINK_RE.findall(text or "")]
    tag_names += [_clean(raw) for raw in TAG_ITEM_RE.findall(text or "")]
    tags = _normalise_tag_list(
        name for name in tag_names
        if name and name[0].isalnum() and name.casefold() not in TAG_NOISE)

    details = _meta(text, "og:description") or None
    extras = []
    if info.get("body type"):
        extras.append(f"Body type: {info['body type']}")
    if info.get("penis size"):
        extras.append(f"Penis size: {info['penis size']}")
    if extras:
        details = " ".join(([details] if details else []) + extras)

    fragment: Dict[str, Any] = {
        "name": name,
        "url": url,
        "image": image,
        "height": height,
        "eye_color": info.get("eye color"),
        "hair_color": info.get("hair color") or person.get("hairColor"),
        "ethnicity": (person.get("ethnicity")
                      if str(person.get("ethnicity", "")).casefold() != "unknown"
                      else info.get("ethnicity")),
        "circumcised": circumcised,
        "details": details,
        "tags": tags,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(text: str, base: str = BASE) -> List[Dict[str, Any]]:
    _check_blocked(text, "search results")
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for block in re.split(
            r'(?=<li[^>]*class="[^"]*(?:media-item|mtile-x7)[^"]*")',
            text or ""):
        if "media-item" not in block and "mtile-x7" not in block:
            continue
        href = _match(r'href="([^"]*/videos/\d+/[^"]*)"', block)
        if not href:
            continue
        href = _absolute(base, href)
        if href in seen:
            continue
        seen.add(href)
        title = (_attr(_match(r'(<a[^>]*class="[^"]*media-item__title[^"]*"[^>]*>)',
                              block) or "", "title")
                 or _clean(_match(
                     r'<a[^>]*class="[^"]*media-item__title[^"]*"[^>]*>(.*?)</a>',
                     block))
                 or _attr(_match(
                     r'(<a[^>]*class="[^"]*mtile-x7__title[^"]*"[^>]*>)',
                     block) or "", "title")
                 or _clean(_match(
                     r'<a[^>]*class="[^"]*mtile-x7__title[^"]*"[^>]*>(.*?)</a>',
                     block))
                 or _clean(_match(r'<p[^>]*class="titlevideospot"[^>]*>.*?'
                                  r'<a[^>]*>(.*?)</a>', block)))
        if not title:
            title = _attr(_match(r'(<a[^>]*href="[^"]*/videos/\d+/[^"]*"[^>]*>)',
                                 block) or "", "title")
        image = _attr(_match(r'(<img\b[^>]*>)', block) or "", "src")
        duration = _parse_duration(_clean(_match(
            r'<span[^>]*class="[^"]*(?:media-item|mtile-x7)__info-item-length'
            r'[^"]*"[^>]*>(.*?)</span>', block)))
        scenes.append({key: value for key, value in {
            "title": title,
            "url": href,
            "image": (normalise_image_url(_absolute(base, image))
                      if image else None),
            "duration": duration,
        }.items() if value not in (None, "", [], {})})
    return scenes


def parse_performer_list(text: str, base: str = BASE) -> List[Dict[str, Any]]:
    _check_blocked(text, "performer search results")
    performers: List[Dict[str, Any]] = []
    seen = set()
    for match in MODEL_LINK_RE.finditer(text or ""):
        href, title, body = match.groups()
        name = _clean(title) or _clean(body)
        if not name:
            continue
        url = _absolute(base, href)
        if url in seen:
            continue
        seen.add(url)
        tail = (text or "")[match.end():match.end() + 1200]
        image = _attr(_match(r'(<img\b[^>]*>)', tail) or "", "src")
        performers.append({key: value for key, value in {
            "name": name,
            "url": url,
            "image": (normalise_image_url(_absolute(base, image))
                      if image else None),
        }.items() if value not in (None, "", [], {})})
    return performers


def _match(pattern: str, text: str) -> Optional[str]:
    match = re.search(pattern, text or "", re.S | re.I)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _score(query: str, value: str) -> float:
    wanted = " ".join(str(query or "").casefold().split())
    candidate = " ".join(str(value or "").casefold().split())
    if not wanted or not candidate:
        return 0.0
    score = SequenceMatcher(None, wanted, candidate).ratio()
    if wanted in candidate:
        score = max(score, 0.9)
    return score


def pick_best(query: str, items: List[Dict[str, Any]],
              key: str = "title", minimum: float = 0.55) -> Optional[Dict[str, Any]]:
    if not items:
        return None
    best = max(items, key=lambda item: _score(query, str(item.get(key) or "")))
    return best if _score(query, str(best.get(key) or "")) >= minimum else None


def _search_url(base: str, query: str, content_type: int) -> str:
    return (f"{base.rstrip('/')}/searchgate/?q="
            f"{urllib.parse.quote_plus(query)}&contenttype={content_type}")


def search_scenes(query: str, base: str = BASE) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    return parse_scene_list(http_text(_search_url(base, query, 1)), base)


def search_performers(query: str, base: str = BASE) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    return parse_performer_list(
        http_text(_search_url(base, query, 3)), base)


def scene_for_title(title: str, base: str = BASE) -> Optional[Dict[str, Any]]:
    title = " ".join(str(title or "").split())
    if not title:
        return None
    best = pick_best(title, search_scenes(title, base))
    if not best:
        return None
    try:
        return fetch_scene(str(best["url"]))
    except ScraperError:
        return best


def performer_for_name(name: str, base: str = BASE) -> Optional[Dict[str, Any]]:
    name = " ".join(str(name or "").split())
    if not name:
        return None
    best = pick_best(name, search_performers(name, base), key="name")
    if not best:
        return None
    try:
        return fetch_performer(str(best["url"]))
    except ScraperError:
        return best


def fetch_scene(url: str) -> Dict[str, Any]:
    url = str(url or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    return parse_scene(http_text(url), url)


def fetch_performer(url: str) -> Dict[str, Any]:
    url = str(url or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    return parse_performer(http_text(url), url)


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.search(url):
        return fetch_scene(url)
    title = str(payload.get("title") or payload.get("name") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and PERFORMER_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or payload.get("title") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(str(payload.get("url") or ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(str(payload.get("url") or ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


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


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name)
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
    ok = failed = 0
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
        description="Scrape BoyFriendTV metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: BOYFRIENDTV_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--cookies",
        help=(f"Cookie header from a verified session (default: {COOKIES_ENV})"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    parser.add_argument(
        "--warm",
        nargs="?",
        const=BASE,
        metavar="URL",
        help=("Create or refresh the FlareSolverr session and solve the "
              "Cloudflare challenge for URL (default: the site home page)"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override, _cookies_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy
    _cookies_override = args.cookies
    try:
        if args.warm:
            print(json.dumps(warm_session(args.warm), ensure_ascii=False))
            return 0
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except BlockedError:
                # The age gate/Cloudflare is a site/egress limitation, not a
                # parser failure; return a miss instead of one ERROR per lookup.
                result = [] if search_action else {}
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            print(json.dumps(_stash_result(result if result is not None
                             else ([] if search_action else {})),
                             ensure_ascii=False))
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


if __name__ == "__main__":
    sys.exit(main())
