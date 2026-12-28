#!/usr/bin/env python3
"""Scrape scene, group and performer metadata from freeones.com.

Freeones is a metadata catalogue: movie pages combine a scene/movie record with
cover art, cast, studio, date and tags; performer pages expose structured
``data-field-key`` values for personal/appearance details plus a biography.
The full media is paid or linked externally, so this package is metadata-only.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``group``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support follows Stash's environment: ``FREEONES_PROXY`` (or ``--proxy``)
overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY``
variables (upper or lower case). Requests use ``curl_cffi`` with the
``safari17_0`` browser fingerprint by default because other fingerprints are
challenged by Cloudflare.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.triggers import run_trigger_words_cli

BASE = "https://www.freeones.com"
HOSTS = (
    "freeones.com", "www.freeones.com",
    "freeones.xxx", "www.freeones.xxx",
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
IMPERSONATE = os.environ.get("FREEONES_IMPERSONATE", "safari17_0")
PROXY_ENV_VARS = (
    "FREEONES_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40
IMAGE_MAX_BYTES = 4 * 1024 * 1024
TRIGGER_WORDS = (
    "Freeones",
    "Free Ones",
)

SCENE_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}/)?(?:movie|vod)/(?P<slug>[^/?#]+)/?", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/(?P<slug>[A-Za-z0-9._-]+)/(?:bio/)?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:free\s*ones|freeones)\b"
    r"\s*(?:[.\-]?\s*(?:com|xxx))?\s*[\)\]\}]*\s*",
    re.I,
)

ETHNICITY_MAP = {
    "asian": "Asian",
    "caucasian": "White",
    "black": "Black",
    "latin": "Hispanic",
    "latina": "Hispanic",
    "mixed": "Mixed",
}
COUNTRY_MAP = {
    "united states": "USA",
    "united states of america": "USA",
    "usa": "USA",
}
BOOBS_MAP = {"natural": "No", "fake": "Yes"}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP / images
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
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


def _headers(include_user_agent: bool = True) -> Dict[str, str]:
    headers = {
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    if include_user_agent:
        headers["User-Agent"] = USER_AGENT
    return headers


def _curl_cffi_text(url: str, proxy: Optional[str]) -> str:
    from curl_cffi import requests as curl_requests

    kwargs: Dict[str, Any] = {
        "impersonate": IMPERSONATE,
        "timeout": TIMEOUT,
        # curl_cffi supplies the matching browser User-Agent for the chosen
        # fingerprint; overriding it with a plain Chrome UA triggers a 403.
        "headers": _headers(include_user_agent=False),
        "allow_redirects": True,
    }
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    try:
        response = curl_requests.get(url, **kwargs)
    except Exception as exc:
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code)
    return response.text


def _curl_text(url: str, proxy: str) -> str:
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset FREEONES_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.decode(
        "utf-8", "replace").rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())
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
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    if _curl_cffi_available():
        return _curl_cffi_text(url, proxy)

    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl_cffi or curl is required for a SOCKS proxy; install one "
                "in the Python Stash uses or unset the proxy variables.")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT):
    if not _curl_cffi_available():
        return b"", ""
    from curl_cffi import requests as curl_requests

    request_headers = _headers(include_user_agent=False)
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
    except Exception:
        return b"", ""
    return response.content, response.headers.get("content-type", "")


def embed_image(url: Optional[str], referer: Optional[str] = None) -> Optional[str]:
    if not url:
        return None
    if url.startswith("data:"):
        return url
    return get_image_data_url(
        url, client=lambda value, headers=None, timeout=TIMEOUT: _image_client(
            value, headers=headers, timeout=timeout),
        timeout=TIMEOUT, max_bytes=IMAGE_MAX_BYTES, referer=referer)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _document(markup: str):
    from lxml import html as lxml_html

    if not markup or not markup.strip():
        raise ScraperError("Empty page")
    return lxml_html.fromstring(markup)


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = _html.unescape(str(value))
    return " ".join(text.split()).strip()


def _node_text(node: Any) -> str:
    if node is None:
        return ""
    return _clean_text(node.text_content() if hasattr(node, "text_content")
                       else node)


def _first_text(doc, xpath: str) -> str:
    for node in doc.xpath(xpath):
        text = _node_text(node)
        if text:
            return text
    return ""


def _meta(doc, prop: str) -> str:
    for node in doc.xpath(
            "//meta[@property=$name or @name=$name]/@content",
            name=prop):
        text = _clean_text(node)
        if text:
            return text
    return ""


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean_text(value)
    if not text or text.startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _canonical(doc, fallback: str) -> str:
    for node in doc.xpath(
            "//link[@rel='alternate' and @hreflang='x-default']/@href"):
        url = _absolute(node, fallback)
        if url:
            return url
    for node in doc.xpath("//link[@rel='canonical']/@href"):
        url = _absolute(node, fallback)
        if url:
            return url
    url = _absolute(_meta(doc, "og:url"), fallback)
    return url or fallback


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"([A-Z][a-z]{2,8}\s+\d{1,2},\s+\d{4})", text)
    if match:
        try:
            return _dt.datetime.strptime(
                match.group(1), "%b %d, %Y").date().isoformat()
        except ValueError:
            pass
    match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if match:
        month, day, year = (int(part) for part in match.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            return None
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    match = re.search(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text, re.I)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(p or 0) for p in match.groups())
        return hours * 3600 + minutes * 60 + seconds or None
    return None


def _clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip(" -|:")


def normalize_title(value: Any) -> str:
    cleaned = _clean_title(value).casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold().rstrip(".")
    return host in HOSTS


def is_scene_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(SCENE_PATH_RE.match(path))


def scene_url_from(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text and "/" not in text:
        return f"{BASE}/movie/{text.strip('/')}/"
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a Freeones URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = SCENE_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a Freeones movie URL: {value!r}")
    return f"{BASE}/movie/{match.group('slug')}/"


def is_performer_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def performer_url_from(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text and "/" not in text:
        slug = text.strip("/")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", slug):
            raise ScraperError(f"Not a Freeones performer URL: {value!r}")
        return f"{BASE}/{slug}/bio/"
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a Freeones performer URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = PERFORMER_PATH_RE.match(path)
    if not match or match.group("slug").casefold() in {
            "movie", "vod", "movies", "videos", "pornstars", "search"}:
        raise ScraperError(f"Not a Freeones performer URL: {value!r}")
    return f"{BASE}/{match.group('slug')}/bio/"


# ---------------------------------------------------------------------------
# Scene / group parsing
# ---------------------------------------------------------------------------


def _movie_metadata(doc) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for dt in doc.xpath(
            '//div[contains(@class,"movie-metadata")]//dt'):
        dd = dt.getnext()
        label = _node_text(dt).rstrip(":").casefold()
        if label and dd is not None:
            values[label] = _node_text(dd)
    return values


def _movie_title(doc) -> str:
    title = _first_text(
        doc, '//h1[contains(@class,"movie-title")]//span')
    if not title:
        title = _first_text(doc, '//h1[contains(@class,"movie-title")]')
    if not title:
        title = _first_text(doc, "//h1")
    if not title:
        title = _clean_title(_meta(doc, "og:title"))
    return title


def _movie_cast(doc) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for span in doc.xpath(
            '//span[contains(@class,"cast-carousel__name")]'):
        name = _node_text(span)
        if not name:
            continue
        hrefs = span.xpath("ancestor::a[1]/@href")
        if not hrefs:
            hrefs = span.xpath(
                'ancestor::*[contains(@class,"cast-carousel__item")][1]'
                '//a/@href')
        url = None
        if hrefs:
            try:
                url = performer_url_from(hrefs[0])
            except ScraperError:
                url = _absolute(hrefs[0], BASE + "/")
        key = (name.casefold(), (url or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        entry = {"name": name}
        if url:
            entry["url"] = url
        performers.append(entry)
    return performers


def _movie_tags(doc, metadata: Dict[str, str]) -> List[Dict[str, str]]:
    names = [
        _node_text(a)
        for a in doc.xpath(
            '//div[contains(@class,"movie-taxonomy")]//a')
        if _node_text(a)
    ]
    genre = metadata.get("genre", "")
    if genre:
        names.extend(part.strip() for part in genre.split(",") if part.strip())
    return _normalise_tag_list(names)


def _movie_images(doc) -> List[str]:
    images: List[str] = []
    for href in doc.xpath(
            '//a[contains(@class,"lightgallery-item")]/@href'):
        url = _absolute(href)
        if url and url not in images:
            images.append(url)
    return images


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    canonical = _canonical(doc, scene_url_from(url))
    title = _movie_title(doc)
    if not title:
        raise ScraperError("Movie has no title")
    metadata = _movie_metadata(doc)
    images = _movie_images(doc)
    image = images[0] if images else _absolute(_meta(doc, "og:image"), canonical)
    release = _first_text(
        doc, '//div[contains(@class,"movie-release")]')
    studio_name = metadata.get("studio", "")

    fragment = {
        "title": title,
        "url": canonical,
        "date": _parse_date(release),
        "duration": _parse_duration(metadata.get("duration")),
        "image": image,
        "studio": {"name": studio_name} if studio_name else None,
        "performers": _movie_cast(doc),
        "tags": _movie_tags(doc, metadata),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_group(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    canonical = _canonical(doc, scene_url_from(url))
    name = _movie_title(doc)
    if not name:
        raise ScraperError("Movie has no name")
    metadata = _movie_metadata(doc)
    images = _movie_images(doc)
    front = images[0] if images else _absolute(_meta(doc, "og:image"), canonical)
    back = images[1] if len(images) > 1 else None
    release = _first_text(doc, '//div[contains(@class,"movie-release")]')
    duration = _parse_duration(metadata.get("duration"))
    studio_name = metadata.get("studio", "")
    director = metadata.get("directed by", "")
    fragment = {
        "name": name,
        "url": canonical,
        "date": _parse_date(release),
        "duration": str(duration) if duration else None,
        "studio": {"name": studio_name} if studio_name else None,
        "director": director or None,
        "front_image": front,
        "back_image": back,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(http_text(url), url)
    if fragment.get("image"):
        embedded = embed_image(fragment["image"], referer=url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def fetch_group(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_group(http_text(url), url)
    for key in ("front_image", "back_image"):
        if fragment.get(key):
            embedded = embed_image(fragment[key], referer=url)
            if embedded:
                fragment[key] = embedded
            else:
                fragment.pop(key, None)
    return fragment


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _performer_fields(doc) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for node in doc.xpath("//div[@data-field-key]"):
        key = _clean_text(node.get("data-field-key"))
        value = _clean_text(node.get("data-field-value"))
        if key and value and value.casefold() not in {"n/a", "none"}:
            fields[key] = value
    return fields


def _performer_urls(doc, canonical: str, fields: Dict[str, str]) -> List[str]:
    urls: List[str] = [canonical]
    for href in doc.xpath(
            '//*[contains(@class,"performer-bio-socials")]//a/@href'):
        url = _absolute(href, canonical)
        if url:
            urls.append(url)
    website = fields.get("website")
    if website:
        url = _absolute(website, canonical)
        if url:
            urls.append(url)
    result: List[str] = []
    seen = set()
    for url in urls:
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(url)
    return result


def _performer_measurements(fields: Dict[str, str]) -> Optional[str]:
    parts: List[str] = []
    for value in (
            fields.get("bra") or fields.get("measurements.bust"),
            fields.get("measurements.waist"),
            fields.get("measurements.hip")):
        text = _clean_text(value)
        if not text:
            continue
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*cm", text, re.I)
        if match:
            parts.append(str(round(float(match.group(1)) / 2.54)))
        else:
            parts.append(text)
    return "-".join(parts) or None


def _performer_gender(doc) -> Optional[str]:
    for classes in doc.xpath(
            '//h1[contains(@class,"performer-title")]'
            '/following-sibling::i[1]/@class'):
        lowered = classes.casefold()
        if "fa-venus" in lowered:
            return "female"
        if "fa-mars" in lowered:
            return "male"
        if "fa-transgender" in lowered:
            return None
    return None


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    canonical = performer_url_from(url)
    canonical = _canonical(doc, canonical)
    if is_performer_url(canonical):
        canonical = performer_url_from(canonical)
    fields = _performer_fields(doc)
    name = fields.get("name") or _first_text(
        doc, '//h1[contains(@class,"performer-title")]') or _first_text(
        doc, "//h1")
    if not name:
        raise ScraperError("Performer has no name")

    ethnicity = fields.get("ethnicity")
    if ethnicity:
        ethnicity = ETHNICITY_MAP.get(
            ethnicity.casefold(), ethnicity)
    country = fields.get("country")
    if country:
        country = COUNTRY_MAP.get(country.casefold(), country)
    boobs = fields.get("boobs")
    fake_tits = BOOBS_MAP.get(boobs.casefold()) if boobs else None

    height = fields.get("height")
    if height:
        height = re.sub(r"\s*cm\b", "", height, flags=re.I).strip()
    weight = fields.get("weight")
    if weight:
        weight = re.sub(r"\s*kg\b", "", weight, flags=re.I).strip()

    career_start = fields.get("careerStart")
    if career_start:
        match = re.search(r"\d{4}", career_start)
        career_start = match.group(0) if match else None
    career_end = None
    if fields.get("careerStatus", "").casefold() != "active":
        match = re.search(r"(\d{4})", fields.get("careerEnd", ""))
        if match:
            career_end = match.group(1)

    tattoos = fields.get("tattooLocations")
    if tattoos and fields.get("tattoos", "").casefold() in {"no", "yes"}:
        if fields["tattoos"].casefold() == "no":
            tattoos = None
    piercings = fields.get("piercingLocations")
    if piercings and fields.get("piercings", "").casefold() in {"no", "yes"}:
        if fields["piercings"].casefold() == "no":
            piercings = None

    image = _absolute(_meta(doc, "og:image"), canonical)
    fragment = {
        "name": name,
        "url": canonical,
        "urls": _performer_urls(doc, canonical, fields),
        "image": image,
        "aliases": fields.get("aliases"),
        "birthdate": _parse_date(fields.get("dateOfBirth")),
        "death_date": _parse_date(fields.get("deceasedDate")),
        "gender": _performer_gender(doc),
        "country": country,
        "ethnicity": ethnicity,
        "eye_color": fields.get("eyeColor"),
        "hair_color": fields.get("hairColor"),
        "height": height,
        "weight": weight,
        "measurements": _performer_measurements(fields),
        "fake_tits": fake_tits,
        "career_start": career_start,
        "career_end": career_end,
        "tattoos": tattoos,
        "piercings": piercings,
        "details": fields.get("biography") or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if fragment.get("image"):
        embedded = embed_image(fragment["image"], referer=url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_scene_list(markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    doc = _document(markup)
    results: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath('//*[@data-type="movie"]'):
        links = card.xpath('.//a[contains(@href,"/movie/")]/@href')
        if not links:
            continue
        try:
            url = scene_url_from(links[0])
        except ScraperError:
            continue
        if url in seen:
            continue
        seen.add(url)
        img = card.xpath(".//img")
        title = ""
        if img:
            title = _clean_text(
                img[0].get("alt") or img[0].get("title") or "")
        if not title:
            title = _clean_text(" ".join(card.xpath("./a/@title")))
        if not title:
            anchor = card.xpath('.//a[contains(@href,"/movie/")]')
            title = _node_text(anchor[0]) if anchor else ""
        if not title:
            continue
        results.append({"title": title, "url": url})
        if limit and len(results) >= limit:
            break
    return results


def parse_performer_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    doc = _document(markup)
    results: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath('//*[@data-type="performer"]'):
        links = card.xpath(
            './/a[contains(@class,"performer-card__portrait")]/@href')
        if not links:
            links = [
                href for href in card.xpath(".//a/@href")
                if "/movie/" not in href and "/bio/" not in href
            ]
        if not links:
            continue
        try:
            url = performer_url_from(links[0])
        except ScraperError:
            continue
        if url in seen:
            continue
        seen.add(url)
        img = card.xpath(".//img")
        name = ""
        if img:
            name = _clean_text(img[0].get("alt") or img[0].get("title") or "")
        if not name:
            name = _clean_text(" ".join(card.xpath(".//a/@title")))
        if not name:
            continue
        results.append({"name": name, "url": url})
        if limit and len(results) >= limit:
            break
    return results


def search_url(title: str) -> str:
    query = urllib.parse.quote_plus(_clean_title(title) or str(title or "").strip())
    return f"{BASE}/?s={query}"


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_title(title) or str(title or "").strip()
    if not cleaned:
        return []
    return parse_scene_list(http_text(search_url(cleaned)), limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        [dict(scene) for scene in scenes],
        _clean_title(title),
        normalise=normalize_title,
        keys=("title",))


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    entries = parse_performer_list(
        http_text(search_url(cleaned)), limit=max(limit * 4, 40))
    matches = []
    wanted = normalize_title(cleaned)
    for entry in entries:
        normalized = normalize_title(entry["name"])
        if wanted == normalized:
            rank = 0
        elif normalized.startswith(wanted) or wanted.startswith(normalized):
            rank = 1
        elif wanted in normalized or normalized in wanted:
            rank = 2
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    if not matches:
        matches = [(3, entry["name"].casefold(), entry) for entry in entries]
    return [entry for _, _, entry in matches[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    results = search_performers(cleaned)
    best = _pick_best_title(
        [dict(item) for item in results], cleaned,
        normalise=normalize_title, keys=("name",))
    if not best and results:
        best = results[0]
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash actions
# ---------------------------------------------------------------------------


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    raw = payload.get("urls")
    if isinstance(raw, str):
        urls.append(raw)
    elif isinstance(raw, list):
        urls.extend(str(item) for item in raw if item)
    url = payload.get("url")
    if isinstance(url, str) and url:
        urls.append(url)
    cleaned: List[str] = []
    for item in urls:
        text = _clean_text(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = _clean_text(payload.get("title"))
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean_text(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = payload.get("name") or payload.get("title") or ""
        return search_scenes(str(name), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    if action == "groupByURL":
        return fetch_group(payload.get("url", ""))
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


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


def _cmd_group(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_group(args.target), indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape freeones.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: FREEONES_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "groupByURL", "performerByURL",
            "performerByName", "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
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
    group = sub.add_parser("group", help="Print a group fragment")
    group.add_argument("target")
    group.set_defaults(func=_cmd_group)
    return parser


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


def _index_entries(_index_url, _timeout, limit, kind):
    """Return current movie cards from the Freeones movies index."""
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = parse_scene_list(http_text(_index_url), limit=limit or 25)
    return [
        {"url": entry["url"], "title": entry["title"]}
        for entry in entries if entry.get("url") and entry.get("title")
    ]


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    _index_result = run_index_cli(
        arguments, __file__, entries_provider=_index_entries)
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
