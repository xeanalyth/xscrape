#!/usr/bin/env python3
"""Scrape scene, group and performer metadata from hotmovies.com.

HotMovies is an AdultEmpire storefront.  Clip pages live at
``/adult-clips/<id>/<slug>`` (Stash scenes), movie pages live at
``/<id>/<slug>-porn-video.html`` (Stash groups) and performer profiles live at
``/<id>/<slug>-pornstar.html``.  Pages are server-rendered HTML with schema.org
``VideoObject`` JSON-LD for clips and movies and profile metadata in the page
head for performers.

The site asks anonymous visitors to confirm they are 18+.  Sending the
``ageConfirmed=true`` cookie that the confirmation endpoint sets satisfies the
simple gate on proxy egress; when the site instead redirects to its
third-party AgeVerification flow the scraper reports that clearly.  A full
browser cookie can be supplied in ``HOTMOVIES_COOKIE``.

Full videos and clips are purchase-gated (Pay Per Minute, Unlimited membership
or purchase), so the package is metadata-only and ships no yt-dlp extractor.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``movie``, ``performer``,
  ``performers``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``HOTMOVIES_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as _html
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url as _get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.hotmovies.com"
SITE_HOSTS = ("hotmovies.com", "www.hotmovies.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HOTMOVIES_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
DEFAULT_COOKIE = "ageConfirmed=true"
TIMEOUT = 40

CLIP_PATH_RE = re.compile(
    r"^/adult-clips/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?$", re.I)
MOVIE_PATH_RE = re.compile(
    r"^/(?P<id>\d+)/(?P<slug>[^/?#]+?-porn-videos?\.html)$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/(?P<id>\d+)/(?P<slug>[^/?#]+-pornstar\.html)$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bhotmovies\b(?:\s*\.\s*com)?"
    r"\s*[\)\]\}]*\s*", re.I)
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
    r"4k|uhd)\b)+\s*$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
DURATION_HOUR_RE = re.compile(r"(?i)(\d+)\s*(?:hours?|hrs?|h)\b")
DURATION_MINUTE_RE = re.compile(r"(?i)(\d+)\s*(?:minutes?|mins?|m)\b")
DURATION_SECOND_RE = re.compile(r"(?i)(\d+)\s*(?:seconds?|secs?|s)\b")
ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?"
    r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$", re.I)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_cookie_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy and age-gate cookie aware)
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _cookie_header() -> str:
    if _cookie_override and _cookie_override.strip():
        return _cookie_override.strip()
    for name in ("HOTMOVIES_COOKIE", "HOTMOVIES_COOKIES"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return DEFAULT_COOKIE


def _request_headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or BASE + "/",
        "Cookie": _cookie_header(),
    }


def _age_gate_error(url: str) -> ScraperError:
    return ScraperError(
        f"HotMovies returned its age-verification gate for {url}. Set "
        "HOTMOVIES_COOKIE from a verified browser session or use a proxied "
        "egress where ageConfirmed=true is accepted.")


def _looks_age_gated(markup: str) -> bool:
    lowered = (markup or "").lower()
    return (
        'id="ageconfirmationbutton"' in lowered
        or "age-confirm" in lowered and "confirm you are over 18" in lowered
        or 'class="age-verify"' in lowered
        or "/account/ageverification" in lowered
    )


def _curl_bytes(url: str, proxy: Optional[str],
                referer: Optional[str]) -> tuple[bytes, str]:
    headers = _request_headers(referer)
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-H", f"Cookie: {headers['Cookie']}",
        "-w", "\n__META__%{http_code}|%{content_type}|%{url_effective}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError("curl is required when a proxy is configured") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, separator, meta = stdout.rpartition(b"\n__META__")
    if not separator:
        body, meta = stdout, b"0||"
    meta_text = meta.decode("latin-1", "replace").strip()
    status_text, _, rest = meta_text.partition("|")
    content_type, _, effective_url = rest.partition("|")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    if "/AgeVerification" in effective_url or _looks_age_gated(
            body[:40000].decode("utf-8", "replace")):
        raise _age_gate_error(url)
    return body, content_type.strip()


def _urllib_bytes(url: str, proxy: Optional[str],
                  referer: Optional[str]) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url, headers=_request_headers(referer))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            content_type = response.headers.get_content_type() or ""
            body = response.read()
            final_url = response.geturl() or url
            if "/AgeVerification" in final_url or _looks_age_gated(
                    body[:40000].decode("utf-8", "replace")):
                raise _age_gate_error(url)
            return body, content_type
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set HOTMOVIES_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def _fetch_bytes(url: str, proxy: Optional[str] = None,
                 referer: Optional[str] = None) -> tuple[bytes, str]:
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_bytes(url, active_proxy, referer)
    return _urllib_bytes(url, active_proxy, referer)


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so redirects and proxies work."""
    body, content_type = _fetch_bytes(url, proxy=proxy, referer=referer)
    charset = "utf-8"
    match = re.search(r"charset=([^;\s]+)", content_type or "", re.I)
    if match:
        charset = match.group(1).strip().strip('"')
    try:
        return body.decode(charset, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: int = TIMEOUT) -> tuple[bytes, str]:
    referer = (headers or {}).get("Referer") or BASE + "/"
    proxy = _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    if shutil.which("curl"):
        command = [
            "curl", "-sSL", "--compressed", "--max-time", str(timeout),
            "-A", (headers or {}).get("User-Agent") or USER_AGENT,
            "-H", f"Referer: {referer}",
            "-H", f"Accept: {(headers or {}).get('Accept') or '*/*'}",
            "-H", f"Cookie: {(headers or {}).get('Cookie') or _cookie_header()}",
            "-w", "\n__META__%{http_code}|%{content_type}",
        ]
        if proxy:
            command += ["--proxy", proxy]
        command.append(url)
        process = subprocess.run(command, capture_output=True)
        if process.returncode != 0:
            raise ScraperError(
                "Image request failed for %s: %s" % (
                    url, process.stderr.decode("utf-8", "replace").strip()))
        body, separator, meta = process.stdout.rpartition(b"\n__META__")
        if not separator:
            body, meta = process.stdout, b"0|"
        status_text, _, content_type = meta.decode(
            "latin-1", "replace").strip().partition("|")
        try:
            status = int(status_text or 0)
        except ValueError:
            status = 0
        if status < 200 or status >= 300:
            raise ScraperError(f"HTTP {status} for image {url}", status=status)
        return body, content_type.strip()
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Referer": referer,
                      "Cookie": _cookie_header(),
                      "Accept": "image/*,*/*;q=0.8"})
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.read(), response.headers.get_content_type() or ""
    except (urllib.error.URLError, OSError) as exc:
        raise ScraperError(f"Image request failed for {url}: {exc}") from exc


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None
                    ) -> Optional[str]:
    return _get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        referer=page_url, cache=cache)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(_html.unescape(str(value)).split()).strip()


def _document(markup: str):
    if not markup or not markup.strip():
        raise ScraperError("Empty page")
    if _looks_age_gated(markup):
        raise _age_gate_error("requested page")
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse HTML: {exc}") from exc


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _drop_empty(value: Dict[str, Any]) -> Dict[str, Any]:
    return {key: item for key, item in value.items()
            if item not in (None, "", [], {})}


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold()
    return host in SITE_HOSTS or host.endswith(".hotmovies.com")


def _normalise_input_url(value: Any, label: str) -> urllib.parse.SplitResult:
    text = _clean(value)
    if not text:
        raise ScraperError(f"{label} URL is empty")
    if text.startswith("/") and not text.startswith("//"):
        text = urllib.parse.urljoin(BASE + "/", text)
    elif text.startswith("//"):
        text = "https:" + text
    elif "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    if not _host_ok(text):
        raise ScraperError(f"Not a hotmovies.com {label} URL: {value!r}")
    return parts


def _clip_url_from(value: Any) -> str:
    parts = _normalise_input_url(value, "scene")
    match = CLIP_PATH_RE.match(parts.path or "")
    if not match:
        raise ScraperError(f"Not a hotmovies.com clip URL: {value!r}")
    normalized = f"/adult-clips/{match.group('id')}"
    if match.group("slug"):
        normalized += f"/{match.group('slug')}"
    return urllib.parse.urlunsplit(
        ("https", "www.hotmovies.com", normalized, "", ""))


def is_scene_url(value: Any) -> bool:
    try:
        _clip_url_from(value)
        return True
    except ScraperError:
        return False


scene_url_from = _clip_url_from


def _movie_url_from(value: Any) -> str:
    parts = _normalise_input_url(value, "group")
    match = MOVIE_PATH_RE.match(parts.path or "")
    if not match:
        raise ScraperError(f"Not a hotmovies.com movie URL: {value!r}")
    normalized = f"/{match.group('id')}/{match.group('slug')}"
    return urllib.parse.urlunsplit(
        ("https", "www.hotmovies.com", normalized, parts.query, ""))


def is_group_url(value: Any) -> bool:
    try:
        _movie_url_from(value)
        return True
    except ScraperError:
        return False


group_url_from = _movie_url_from


def _performer_url_from(value: Any) -> str:
    parts = _normalise_input_url(value, "performer")
    match = PERFORMER_PATH_RE.match(parts.path or "")
    if not match:
        raise ScraperError(f"Not a hotmovies.com performer URL: {value!r}")
    normalized = f"/{match.group('id')}/{match.group('slug')}"
    return urllib.parse.urlunsplit(
        ("https", "www.hotmovies.com", normalized, "", ""))


def is_performer_url(value: Any) -> bool:
    try:
        _performer_url_from(value)
        return True
    except ScraperError:
        return False


performer_url_from = _performer_url_from


def _canonical(doc, fallback: str) -> str:
    values = doc.xpath('//link[@rel="canonical"]/@href')
    if values:
        candidate = _absolute(values[0])
        if candidate:
            return candidate
    return fallback


def _meta(doc, name: str) -> str:
    for attr in ("property", "name"):
        values = doc.xpath(f'//meta[@{attr}="{name}"]/@content')
        for value in values:
            text = _clean(value)
            if text:
                return text
    return ""


def _meta_values(doc, name: str) -> List[str]:
    values: List[str] = []
    for attr in ("property", "name"):
        for value in doc.xpath(f'//meta[@{attr}="{name}"]/@content'):
            text = _clean(value)
            if text:
                values.append(text)
        if values:
            break
    return values


def _json_ld(doc) -> List[Any]:
    items: List[Any] = []
    for raw in doc.xpath('//script[@type="application/ld+json"]/text()'):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, list):
            items.extend(data)
        elif isinstance(data, dict):
            items.append(data)
    return items


def _ld_of_type(doc, wanted: str) -> Dict[str, Any]:
    wanted = wanted.casefold()
    for item in _json_ld(doc):
        if not isinstance(item, dict):
            continue
        kind = item.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if any(str(k or "").casefold() == wanted for k in kinds):
            return item
    return {}


def _parse_iso_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    match = ISO_DURATION_RE.match(text)
    if not match:
        return None
    total = (
        int(match.group("days") or 0) * 86400
        + int(match.group("hours") or 0) * 3600
        + int(match.group("minutes") or 0) * 60
        + int(match.group("seconds") or 0))
    return total or None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%b %d %Y", "%B %d %Y", "%d %b %Y",
                "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    iso = _parse_iso_duration(text)
    if iso:
        return iso
    hours = sum(int(item) for item in DURATION_HOUR_RE.findall(text))
    minutes = sum(int(item) for item in DURATION_MINUTE_RE.findall(text))
    seconds = sum(int(item) for item in DURATION_SECOND_RE.findall(text))
    total = hours * 3600 + minutes * 60 + seconds
    if total:
        return total
    match = re.fullmatch(r"(\d+)", text)
    if match:
        return int(match.group(1)) * 60
    return None


def clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or "").strip())
    previous = None
    while text != previous:
        previous = text
        text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    previous = None
    while text != previous:
        previous = text
        text = RESOLUTION_RE.sub("", text)
        text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def _normalise_title(value: Any) -> str:
    text = str(value or "").casefold().replace("&", " and ")
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char))
    text = re.sub(r"[^\w\s]+", " ", text)
    return " ".join(text.split())


def _html_to_text(value: Any) -> str:
    text = str(value or "")
    if not text.strip():
        return ""
    try:
        node = lxml_html.fromstring(f"<div>{text}</div>")
        paragraphs = [
            _clean(p.text_content()) for p in node.xpath(".//p") if _clean(p.text_content())]
        if paragraphs:
            return "\n\n".join(paragraphs)
        return _clean(node.text_content())
    except (ValueError, TypeError):
        return _clean(re.sub(r"<[^>]+>", " ", _html.unescape(text)))


def _studio_from_links(links: Iterable[Any], page_url: str
                       ) -> Optional[Dict[str, Any]]:
    for link in links:
        name = _clean(link.text_content())
        url_value = _absolute(link.get("href"), page_url)
        if name and url_value:
            return {"name": name, "url": url_value}
    return None


def _tags_from_meta(doc) -> List[dict]:
    names = _meta_values(doc, "og:video:tag")
    return _normalise_tag_list(names)


# ---------------------------------------------------------------------------
# Scenes (clips)
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    page_url = url
    try:
        page_url = _clip_url_from(url)
    except ScraperError:
        pass

    video = _ld_of_type(doc, "VideoObject")
    canonical = _canonical(doc, page_url)
    if is_scene_url(canonical):
        canonical = scene_url_from(canonical)
    else:
        canonical = page_url

    title = ""
    for node in doc.xpath('//div[contains(@class,"clip__title")]//h1'):
        title = _clean(node.text_content())
        if title:
            break
    if not title:
        title = _clean(video.get("name"))
    if not title:
        title = clean_title(_meta(doc, "og:title"))
    if not title:
        raise ScraperError("Scene has no title")

    code = None
    match = CLIP_PATH_RE.match(urllib.parse.urlsplit(canonical).path or "")
    if match:
        code = match.group("id")
    if not code:
        for node in doc.xpath('//*[@data-tid]'):
            if str(node.get("data-ta") or "") == "view" and \
                    str(node.get("data-tl") or "") == "scene":
                code = _clean(node.get("data-tid")) or None
                if code:
                    break

    date = _parse_date(video.get("uploadDate"))
    if not date:
        match = re.search(
            r"Released:\s*([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4})",
            _clean(doc.text_content()))
        if match:
            date = _parse_date(match.group(1))

    duration = _parse_iso_duration(video.get("duration"))
    if duration is None:
        for node in doc.xpath('//div[contains(@class,"clip__title")]//div'):
            candidate = _clean(node.text_content())
            if re.search(r"\bmin\b|\bhour", candidate, re.I):
                duration = _parse_duration(candidate)
                if duration:
                    break

    image = _meta(doc, "og:image")
    if not image:
        values = doc.xpath('//link[@rel="image_src"]/@href')
        image = _clean(values[0]) if values else ""
    if not image:
        image = _clean(video.get("thumbnailUrl"))
    image = _absolute(image, canonical)

    meta_section = '//section[contains(@class,"clip-meta")]'
    studio = _studio_from_links(
        doc.xpath(meta_section + '//a[contains(@href,"/studios/")]'),
        canonical)
    if studio is None:
        company = video.get("productionCompany")
        if isinstance(company, dict):
            company_name = _clean(company.get("name"))
            company_id = _clean(company.get("@id"))
            if company_name:
                studio = {"name": company_name}
                if company_id:
                    studio["url"] = company_id

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for anchor in doc.xpath(
            meta_section + '//a[contains(@href,"-pornstar.html")]'):
        href = anchor.get("href") or ""
        try:
            performer_url = _performer_url_from(href)
        except ScraperError:
            continue
        name = _clean(anchor.text_content())
        if not name:
            continue
        key = (name.casefold(), performer_url)
        if key in seen_performers:
            continue
        seen_performers.add(key)
        performers.append({"name": name, "url": performer_url})
    if not performers:
        for name in _meta_values(doc, "og:video:actor"):
            key = name.casefold()
            if key not in {item["name"].casefold() for item in performers}:
                performers.append({"name": name})

    tags = _tags_from_meta(doc)
    if not tags:
        tag_names = [
            _clean(anchor.text_content())
            for anchor in doc.xpath(
                '//a[contains(@href,"/adult-clips/list?scene_attribute=")]')
        ]
        tags = _normalise_tag_list(tag_names)

    details = ""
    for node in doc.xpath(
            '//div[contains(@class,"clip__description")]'
            ' | //div[contains(@class,"clip__synopsis")]'):
        details = _clean(node.text_content())
        if details:
            break

    fragment = {
        "title": title,
        "code": code,
        "url": canonical,
        "date": date,
        "duration": duration,
        "details": details or None,
        "image": image,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(
        http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


# ---------------------------------------------------------------------------
# Scene search (clips)
# ---------------------------------------------------------------------------


def parse_scene_list(markup: str, limit: Optional[int] = None
                     ) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    scenes: List[Dict[str, Any]] = []
    seen = set()
    card_xpath = (
        '//div[contains(concat(" ", normalize-space(@class), " "),'
        ' " animated-scene ")]')
    for card in doc.xpath(card_xpath):
        href = ""
        for raw in card.xpath('.//a[@href]/@href'):
            candidate = _absolute(raw) or ""
            if is_scene_url(candidate):
                href = scene_url_from(candidate)
                break
        if not href or href in seen:
            continue
        title = ""
        for raw in card.xpath(
                './/div[contains(@class,"animated-scene-title")]/a[1]'):
            title = _clean(raw.text_content())
            if title:
                break
        if not title:
            continue
        seen.add(href)

        image = None
        for raw in card.xpath(
                './/img[contains(@class,"screenshot")]/@thumb'
                ' | .//img[contains(@class,"screenshot")]/@src'):
            image = _absolute(raw)
            if image:
                break

        duration = None
        for node in card.xpath(
                './/*[contains(@class,"sticker__scene-length")]'):
            duration = _parse_duration(node.text_content())
            if duration:
                break

        match = CLIP_PATH_RE.match(urllib.parse.urlsplit(href).path or "")
        scene = {
            "title": title,
            "code": match.group("id") if match else None,
            "url": href,
            "image": image,
            "duration": duration,
        }
        scenes.append(_drop_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def clip_search_url(query: str) -> str:
    params = {"q": query.strip(), "sort": "score"}
    return f"{BASE}/adult-clips/search?{urllib.parse.urlencode(params)}"


def _search_clips(query: str, limit: Optional[int] = None
                  ) -> List[Dict[str, Any]]:
    if not query or not query.strip():
        return []
    body = http_text(clip_search_url(query), referer=BASE + "/")
    scenes = parse_scene_list(body)
    return scenes[:limit] if limit else scenes


def _query_variants(title: str) -> List[str]:
    cleaned = clean_title(title)
    if not cleaned:
        return []
    variants = [cleaned]
    simplified = " ".join(re.sub(r"[^\w\s-]", " ", cleaned).split())
    if simplified and simplified.casefold() not in {
            item.casefold() for item in variants}:
        variants.append(simplified)
    words = re.findall(r"[\w'-]+", cleaned)
    for count in (8, 6, 4):
        if len(words) > count:
            for phrase in (" ".join(words[:count]), " ".join(words[-count:])):
                if phrase.casefold() not in {
                        item.casefold() for item in variants}:
                    variants.append(phrase)
    return variants


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = clean_title(title) or " ".join(title.split())
    for variant in _query_variants(cleaned):
        try:
            scenes = _search_clips(variant, limit=limit)
        except ScraperError:
            continue
        if scenes:
            return scenes
    return []


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        list(scenes), clean_title(title) or title,
        normalise=_normalise_title, keys=("title",))


def scene_for_title(
        title: str, limit: int = 50) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    tried = set()
    for variant in _query_variants(cleaned):
        key = variant.casefold()
        if key in tried:
            continue
        tried.add(key)
        try:
            results = _search_clips(variant, limit=limit)
        except ScraperError:
            continue
        best = pick_best_scene(results, cleaned)
        if not best:
            continue
        try:
            return fetch_scene(str(best.get("url") or ""))
        except ScraperError:
            return best
    return None


# ---------------------------------------------------------------------------
# Groups (movies)
# ---------------------------------------------------------------------------


def parse_group(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    video = _ld_of_type(doc, "VideoObject")
    canonical = _canonical(doc, url)
    if is_group_url(canonical):
        canonical = group_url_from(canonical)

    name = _clean(video.get("name"))
    if not name:
        for node in doc.xpath('//div[contains(@class,"movie-page")]//h1'):
            name = _clean(node.xpath('string(./text()[1])'))
            if not name:
                name = _clean(node.text_content())
            if name:
                break
    if not name:
        name = clean_title(_meta(doc, "og:title"))
    if not name:
        raise ScraperError("Group has no name")

    code = None
    match = MOVIE_PATH_RE.match(urllib.parse.urlsplit(canonical).path or "")
    if match:
        code = match.group("id")

    date = _parse_date(video.get("uploadDate"))
    if not date:
        page_text = _clean(doc.text_content())
        released = re.search(
            r"Released:\s*([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4})", page_text)
        if released:
            date = _parse_date(released.group(1))

    duration = _parse_iso_duration(video.get("duration"))
    if duration is None:
        page_text = _clean(doc.text_content())
        runtime = re.search(
            r"Run Time:\s*([^|]+?)(?:Release Year|Released:|$)", page_text)
        if runtime:
            duration = _parse_duration(runtime.group(1))

    synopsis = ""
    for node in doc.xpath(
            '//div[contains(@class,"movie__synopsis")]//article'):
        paragraphs = [
            _clean(p.text_content()) for p in node.xpath(".//p")
            if _clean(p.text_content())]
        synopsis = "\n\n".join(paragraphs) or _clean(node.text_content())
        if synopsis:
            break
    if not synopsis:
        synopsis = _html_to_text(video.get("description"))
    if not synopsis:
        synopsis = _meta(doc, "og:description")

    front_image = _meta(doc, "og:image")
    if not front_image:
        values = doc.xpath('//link[@rel="image_src"]/@href')
        front_image = _clean(values[0]) if values else ""
    if not front_image:
        front_image = _clean(video.get("thumbnailUrl"))
    front_image = _absolute(front_image, canonical)

    studio = _studio_from_links(
        doc.xpath(
            '//div[contains(@class,"movie__meta")]'
            '//a[contains(@href,"/studios/")]'),
        canonical)
    if studio is None:
        company = video.get("productionCompany")
        if isinstance(company, dict):
            company_name = _clean(company.get("name"))
            company_id = _clean(company.get("@id"))
            if company_name:
                studio = {"name": company_name}
                if company_id:
                    studio["url"] = company_id

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for anchor in doc.xpath(
            '//div[contains(@class,"movie__content-meta__stars")]'
            '//a[contains(@href,"-pornstar.html")]'):
        try:
            performer_url = _performer_url_from(anchor.get("href") or "")
        except ScraperError:
            continue
        performer_name = _clean(anchor.text_content())
        if not performer_name:
            continue
        key = (performer_name.casefold(), performer_url)
        if key in seen_performers:
            continue
        seen_performers.add(key)
        performers.append({"name": performer_name, "url": performer_url})
    if not performers:
        for anchor_name in _meta_values(doc, "og:video:actor"):
            key = anchor_name.casefold()
            if key not in {item["name"].casefold() for item in performers}:
                performers.append({"name": anchor_name})

    tags = _normalise_tag_list([
        _clean(anchor.text_content())
        for anchor in doc.xpath(
            '//div[contains(@class,"movie__content-meta__cats")]//a')
    ])
    if not tags:
        tags = _tags_from_meta(doc)

    fragment = {
        "name": name,
        "code": code,
        "synopsis": synopsis,
        "url": canonical,
        "date": date,
        "duration": duration,
        "front_image": front_image,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _drop_empty(fragment)


def fetch_group(value: Any) -> Dict[str, Any]:
    url = group_url_from(value)
    fragment = parse_group(
        http_text(url, referer=BASE + "/"), url)
    for key in ("front_image", "back_image"):
        if fragment.get(key):
            embedded = _image_data_url(fragment[key], url)
            if embedded:
                fragment[key] = embedded
            else:
                fragment.pop(key, None)
    return fragment


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def parse_performer_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    cards = doc.xpath(
        '//div[@id="performerlist"]'
        '//div[contains(@class,"performer-grid-list__performer")]')
    if not cards:
        cards = doc.xpath(
            '//div[contains(@class,"performer-grid-list__performer")]')
    for card in cards:
        hrefs = card.xpath('.//a[@href]/@href')
        url = None
        for raw in hrefs:
            try:
                url = performer_url_from(raw)
                break
            except ScraperError:
                continue
        if not url:
            continue
        name = ""
        for node in card.xpath(
                './/div[contains(@class,"performer-grid-list__performer__name")]'
                '//span'):
            name = _clean(node.text_content())
            if name:
                break
        if not name:
            for node in card.xpath('.//a[contains(@class,"performer")]'):
                name = _clean(node.get("label") or node.text_content())
                if name:
                    break
        if not name:
            continue
        key = (name.casefold(), url)
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": url})
        if limit and len(results) >= limit:
            break
    return results


def performer_search_url(query: str) -> str:
    return f"{BASE}/porn-star/search?{urllib.parse.urlencode({'q': query.strip()})}"


def search_performers(query: str, limit: int = 20
                      ) -> List[Dict[str, Any]]:
    cleaned = _clean(query)
    if not cleaned:
        return []
    try:
        markup = http_text(performer_search_url(cleaned), referer=BASE + "/")
    except ScraperError:
        return []
    return parse_performer_list(markup, limit=limit)


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    page_url = url
    try:
        page_url = performer_url_from(url)
    except ScraperError:
        pass
    canonical = _meta(doc, "og:url") or page_url
    if is_performer_url(canonical):
        canonical = performer_url_from(canonical)
    else:
        canonical = page_url

    name = ""
    for node in doc.xpath('//section[contains(@class,"star__profile")]//h1'):
        candidate = _clean(node.text_content())
        if candidate:
            name = candidate
            break
    if not name:
        name = _clean(_meta(doc, "og:title"))
        name = re.sub(r"(?i)^pornstar\s+", "", name)
    if not name:
        raise ScraperError("Performer has no name")

    image = _meta(doc, "og:image")
    if not image:
        for raw in doc.xpath(
                '//div[contains(@class,"star__profile__banner")]//img/@src'
                ' | //a[contains(@class,"star__profile__headshot")]//img/@src'):
            image = _absolute(raw, canonical)
            if image:
                break
    image = _absolute(image, canonical)

    stats: Dict[str, str] = {}
    for item in doc.xpath(
            '//ul[contains(@class,"star__profile__stats")]/li'):
        label = _clean(item.xpath('string(./small)')).rstrip(":").strip()
        full = _clean(item.text_content())
        if label and full:
            value = full[len(label):] if full.lower().startswith(
                label.lower()) else full
            stats[label.casefold()] = value.lstrip(": ").strip()

    details = ""
    for article in doc.xpath(
            '//div[contains(@class,"star__profile__bio")]//article'):
        parts: List[str] = []
        for node in article.xpath(".//h3 | .//p"):
            text = _clean(node.text_content())
            if not text:
                continue
            if node.tag == "h3":
                parts.append(text + ":")
            else:
                parts.append(text)
        if parts:
            details = "\n\n".join(parts)
            break
    if not details:
        details = _clean(' '.join(doc.xpath(
            '//div[contains(@class,"star__profile__bio")]//p//text()')))

    title_text = _clean(doc.xpath('string(//title)'))
    aliases: List[str] = []
    match = re.search(r"\bAKA:\s*(.+?)\s+Born:", title_text, re.I | re.S)
    if not match:
        match = re.search(r"\bAKA:\s*(.+?)(?:\.\s|$)", title_text, re.I | re.S)
    if match:
        raw_aliases = match.group(1)
        parts = [part.strip() for part in raw_aliases.split(",")]
        if parts and re.search(r"\.\.+$", parts[-1]):
            parts = parts[:-1]
        aliases = [part for part in parts if part]

    birthdate = None
    born = re.search(
        r"\bBorn:\s*([A-Za-z]+\s+\d{1,2}\s+\d{4})", title_text, re.I)
    if born:
        birthdate = _parse_date(born.group(1))

    hair_color = None
    hair = re.search(r"\b([A-Za-z]+)\s+hair\.", title_text, re.I)
    if hair:
        hair_color = hair.group(1).title()

    eye_color = None
    eyes = re.search(r"\b([A-Za-z]+)\s+eyes\.", title_text, re.I)
    if eyes:
        eye_color = eyes.group(1).title()
    if not eye_color:
        stat_eyes = stats.get("eyes") or ""
        stat_eyes = re.sub(r"(?i)\s*eyes?\s*$", "", stat_eyes).strip()
        if stat_eyes:
            eye_color = stat_eyes.title()

    height = None
    inches = re.search(r"(\d+)\s*inches?\s+tall", title_text, re.I)
    if inches:
        height = round(int(inches.group(1)) * 2.54)
    elif stats.get("height"):
        feet = re.search(r"(\d+)\s*ft\.?", stats["height"], re.I)
        inch = re.search(r"(\d+)\s*in\.?", stats["height"], re.I)
        total_inches = (
            int(feet.group(1)) * 12 if feet else 0) + (
            int(inch.group(1)) if inch else 0)
        if total_inches:
            height = round(total_inches * 2.54)

    weight = None
    pounds = re.search(r"(\d+)\s*pounds?", title_text, re.I)
    if pounds:
        weight = round(int(pounds.group(1)) * 0.45359237)

    measurements = None
    raw_stats = stats.get("stats") or stats.get("measurements")
    if raw_stats:
        parts = [part.strip() for part in re.split(r"\s*-\s*", raw_stats)
                 if part.strip()]
        parts = [re.sub(r'["\u201d\u2033\s]+', "", part) for part in parts]
        if parts:
            measurements = "-".join(parts)

    gender = None
    meta_gender = _meta(doc, "og:profile:gender").casefold()
    if meta_gender == "female":
        gender = "Female"
    elif meta_gender == "male":
        gender = "Male"
    elif meta_gender:
        gender = meta_gender.title()

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "gender": gender,
        "birthdate": birthdate,
        "eye_color": eye_color,
        "hair_color": hair_color,
        "height": height,
        "weight": weight,
        "measurements": measurements,
        "aliases": aliases,
        "details": details or None,
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(
        http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def performer_for_name(name: str, limit: int = 20
                       ) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=limit)
    best = _pick_best_title(
        results, clean_title(cleaned) or cleaned,
        normalise=_normalise_title, keys=("name",))
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("urls", "url"):
        raw = payload.get(key)
        if isinstance(raw, str) and raw:
            urls.append(raw)
        elif isinstance(raw, list):
            urls.extend(str(item) for item in raw if item)
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if not is_scene_url(url):
            continue
        try:
            return fetch_scene(url)
        except ScraperError:
            continue
    title = _clean(payload.get("title"))
    if not title:
        name = _clean(payload.get("name"))
        if name:
            title = name
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            raw_path = os.path.basename(str(files[0].get("path") or ""))
            title = EXTENSION_RE.sub("", raw_path)
            title = re.sub(r"[._]+", " ", title)
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if not is_performer_url(url):
            continue
        try:
            return fetch_performer(url)
        except ScraperError:
            continue
    name = _clean(payload.get("name") or payload.get("title"))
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
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""),
            limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    if action == "groupByURL":
        return fetch_group(payload.get("url", ""))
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
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_movie(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_group(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
        description="Scrape HotMovies metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (overrides HOTMOVIES_PROXY and standard variables)")
    parser.add_argument(
        "--cookies",
        help="Browser cookie header (overrides HOTMOVIES_COOKIE)")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment", "groupByURL",
        ],
        help="Run as a Stash script scraper")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene (clip) fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search clips by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    movie = sub.add_parser("movie", help="Print a group (movie) fragment")
    movie.add_argument("target")
    movie.set_defaults(func=_cmd_movie)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser(
        "performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _stash_result(value: Any) -> Any:
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        movie = "name" in value and "title" not in value
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _coerce_stash_field(
                key, _stash_result(item), movie=movie)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override, _cookie_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy
    _cookie_override = args.cookies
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


if __name__ == "__main__":
    raise SystemExit(main())
