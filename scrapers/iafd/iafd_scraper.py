#!/usr/bin/env python3
"""Scrape movie/scene and performer metadata from iafd.com.

IAFD is the Internet Adult Film Database.  Title URLs map naturally to Stash
groups, and the same data can also populate a scene.  Performer pages provide
biographical data.

Examples:

    https://www.iafd.com/title.rme/id=1eda0508-407c-4eaf-bf5b-ca4b5e4941e9
    https://www.iafd.com/person.rme/id=...

Proxy support: ``IAFD_PROXY`` (or ``--proxy``), then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import html as _html
import json
import mimetypes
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

BASE = "https://www.iafd.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "IAFD_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

TITLE_RE = re.compile(r"/title\.rme/(?:id|title)=", re.I)
PERSON_RE = re.compile(r"/person\.rme/(?:id|perfid)=", re.I)
EMPTY_RE = re.compile(r"(?i)^\s*(?:no data|none|unknown|n/a)\s*$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "canada": "CA",
    "united kingdom": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "ireland": "IE",
    "australia": "AU",
    "new zealand": "NZ",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "portugal": "PT",
    "netherlands": "NL",
    "belgium": "BE",
    "sweden": "SE",
    "norway": "NO",
    "denmark": "DK",
    "finland": "FI",
    "poland": "PL",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "romania": "RO",
    "russia": "RU",
    "ukraine": "UA",
    "brazil": "BR",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "chile": "CL",
    "japan": "JP",
    "south korea": "KR",
    "korea": "KR",
    "china": "CN",
    "india": "IN",
    "thailand": "TH",
    "philippines": "PH",
    "vietnam": "VN",
    "lebanon": "LB",
    "israel": "IL",
    "south africa": "ZA",
}

GENDER_MAP = {
    "woman": "Female",
    "female": "Female",
    "man": "Male",
    "male": "Male",
    "trans woman": "Transgender Female",
    "transgender female": "Transgender Female",
    "trans man": "Transgender Male",
    "transgender male": "Transgender Male",
    "non-binary": "Non-Binary",
    "nonbinary": "Non-Binary",
}

HAIR_MAP = {
    "blond": "Blonde",
    "blonde": "Blonde",
    "brown": "Brunette",
    "dark brown": "Brunette",
    "red": "Redhead",
    "grey": "Gray",
    "gray": "Gray",
}


class ScraperError(RuntimeError):
    """Raised when the page cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: str) -> str:
    cmd = ["curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
           "-A", USER_AGENT,
           "-H", "Accept: text/html,application/xhtml+xml",
           "-H", "Accept-Language: en-US,en;q=0.9", url]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set IAFD_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy)


def _curl_bytes(url: str, proxy: str) -> bytes:
    cmd = ["curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
           "-A", USER_AGENT,
           "-H", "Accept: image/*,*/*;q=0.8", url]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout


def _urllib_bytes(url: str, proxy: Optional[str]) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "image/*,*/*;q=0.8",
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set IAFD_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_bytes(url: str, proxy: Optional[str] = None) -> bytes:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_bytes(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_bytes(url, proxy)


def _image_mime(body: bytes, url: str) -> str:
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return mimetypes.guess_type(url)[0] or "image/jpeg"


def embed_image(url: str) -> str:
    """Return a data URI so Stash does not refetch the image with a blocked UA."""
    if not url or url.startswith("data:"):
        return url
    try:
        body = http_bytes(url)
    except ScraperError:
        return url
    if not body:
        return url
    mime = _image_mime(body, url)
    return f"data:{mime};base64,{base64.b64encode(body).decode('ascii')}"


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _bio(html_text: str, *headings: str) -> Optional[str]:
    for heading in headings:
        value = _match(
            rf'<p class="bioheading">\s*{re.escape(heading)}\s*</p>\s*'
            r'<p class="biodata">(.*?)</p>', html_text)
        if value is None:
            value = _match(
                rf'<p class="bioheading">\s*{re.escape(heading)}\s*</p>\s*'
                r'<div class="biodata">(.*?)</div>', html_text)
        text = _strip_tags(value or "")
        if text and not EMPTY_RE.match(text):
            return text
    return None


def _date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or EMPTY_RE.match(text):
        return None
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return None


def _duration_from_minutes(value: Any) -> Optional[int]:
    text = _clean_text(value)
    match = re.search(r"\d+", text)
    return int(match.group(0)) * 60 if match else None


def _country(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    mapped = COUNTRY_MAP.get(text.casefold())
    if mapped:
        return mapped
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return text


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def clean_title(value: str) -> str:
    text = re.sub(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm)$", "",
                  _clean_text(value))
    text = re.sub(r"\s*\(\d{4}\)\s*$", "", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return text.strip()


def _title_year(html_text: str) -> Optional[str]:
    title = _strip_tags(_match(r"<h1[^>]*>(.*?)</h1>", html_text) or "")
    match = re.search(r"\((\d{4})\)\s*$", title)
    return match.group(1) if match else None


def parse_title(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    raw_title = _strip_tags(_match(r"<h1[^>]*>(.*?)</h1>", html_text) or "")
    name = re.sub(r"\s*\(\d{4}\)\s*$", "", raw_title).strip()
    if not name:
        raise ScraperError("Title has no name")

    release = _date(_bio(html_text, "Release Date"))
    if not release:
        year = _title_year(html_text)
        release = f"{year}-01-01" if year else None

    performers = []
    for match in re.finditer(
            r'<div class="castbox">\s*<p>\s*<a\b([^>]*)>(.*?)</a>',
            html_text, re.S | re.I):
        attrs, inner = match.groups()
        href = _attr(match.group(0), "href") or ""
        name_value = _strip_tags(inner)
        name_value = _clean_text(name_value.split("(Credited:")[0])
        if name_value:
            entry = {"name": name_value}
            if href:
                entry["url"] = urllib.parse.urljoin(canonical, href)
            performers.append(entry)

    synopsis = _match(
        r'<div[^>]*id="synopsis"[^>]*>.*?<div class="padded-panel">(.*?)</div>',
        html_text)
    synopsis = _strip_tags(synopsis or "") or None

    studio = _bio(html_text, "Studio", "Distributor")
    director = _bio(html_text, "Director", "Directors")

    fragment = {
        "name": name,
        "synopsis": synopsis,
        "url": canonical,
        "date": release,
        "duration": _duration_from_minutes(_bio(html_text, "Minutes")),
        "studio": {"name": studio} if studio else None,
        "director": director,
        "performers": performers,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def group_fragment(title: Dict[str, Any]) -> Dict[str, Any]:
    minutes = title.get("duration")
    fragment = {
        "name": title.get("name"),
        "synopsis": title.get("synopsis"),
        "url": title.get("url"),
        "date": title.get("date"),
        # ScrapedMovie.duration is a string, unlike ScrapedScene.duration.
        "duration": str(minutes) if minutes is not None else None,
        "studio": title.get("studio"),
        "director": title.get("director"),
        "front_image": title.get("image"),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def scene_fragment(title: Dict[str, Any]) -> Dict[str, Any]:
    fragment = {
        "title": title.get("name"),
        "details": title.get("synopsis"),
        "url": title.get("url"),
        "date": title.get("date"),
        "duration": title.get("duration"),
        "studio": title.get("studio"),
        "performers": title.get("performers"),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = _strip_tags(_match(r"<h1[^>]*>(.*?)</h1>", html_text) or "")
    if not name:
        raise ScraperError("Performer has no name")

    gender_raw = _bio(html_text, "Gender")
    gender = GENDER_MAP.get((gender_raw or "").casefold(), gender_raw)
    hair_raw = _bio(html_text, "Hair Color", "Hair Colors")
    hair = HAIR_MAP.get((hair_raw or "").casefold(), hair_raw)

    height = None
    height_raw = _bio(html_text, "Height")
    if height_raw:
        match = re.search(r"\((\d+)\s*cm", height_raw)
        height = int(match.group(1)) if match else None

    weight = None
    weight_raw = _bio(html_text, "Weight")
    if weight_raw:
        match = re.search(r"\((\d+)\s*kg", weight_raw)
        weight = int(match.group(1)) if match else None

    aliases = []
    aka = _bio(html_text, "AKA", "Performer AKA")
    if aka:
        aliases = [
            re.sub(r"\s*\(.*$", "", part).strip()
            for part in re.split(r",", aka)
            if part.strip() and "no known aliases" not in part.casefold()
        ]

    image = _attr(_match(
        r'<div id="headshot">.*?(<img\b[^>]*>)', html_text) or "", "src")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "gender": gender,
        "birthdate": _date(_bio(html_text, "Birthday")),
        "death_date": _date(_bio(html_text, "Date of Death")),
        "ethnicity": _bio(html_text, "Ethnicity"),
        "country": _country(_bio(html_text, "Nationality")),
        "hair_color": hair,
        "eye_color": _bio(html_text, "Eye Color"),
        "height": f"{height} cm" if height else None,
        "weight": f"{weight} kg" if weight else None,
        "measurements": _bio(html_text, "Measurements"),
        "tattoos": _bio(html_text, "Tattoos"),
        "piercings": _bio(html_text, "Piercings"),
        "aliases": ", ".join(_dedupe(aliases)) or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_title(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Title URL is empty")
    if not TITLE_RE.search(text):
        raise ScraperError(f"Not an IAFD title URL: {value!r}")
    return parse_title(http_text(text), text)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not PERSON_RE.search(text):
        raise ScraperError(f"Not an IAFD performer URL: {value!r}")
    fragment = parse_performer(http_text(text), text)
    if fragment.get("image"):
        fragment["image"] = embed_image(fragment["image"])
    return fragment


def search_html(query: str) -> str:
    url = f"{BASE}/results.asp?" + urllib.parse.urlencode({
        "searchtype": "comprehensive",
        "searchstring": query,
    })
    return http_text(url)


TITLE_RESULT_RE = re.compile(
    r'<td><a href="(https://www\.iafd\.com/title\.rme/id=[^"]+)">'
    r'([^<]+)</a></td>\s*<td>(\d{4})?</td>\s*<td>([^<]*)</td>',
    re.I)


def parse_search_titles(html_text: str, limit: int = 50) -> List[Dict[str, Any]]:
    results = []
    for match in TITLE_RESULT_RE.finditer(html_text or ""):
        url, title, year, studio = match.groups()
        title = _clean_text(title)
        if not title:
            continue
        result: Dict[str, Any] = {"title": title, "urls": [url]}
        if year:
            result["date"] = f"{year}-01-01"
        studio = _clean_text(studio)
        if studio:
            result["studio"] = {"name": studio}
        results.append(result)
        if len(results) >= limit:
            break
    return results


def parse_search_performers(
        html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    section = html_text or ""
    start = section.lower().find("<h2>performers")
    if start >= 0:
        end = section.lower().find("<h2>reviews", start)
        section = section[start:end if end >= 0 else None]
    results = []
    seen = set()
    for match in re.finditer(
            r'href="(/person\.rme/id=[^"]+)">([^<]+)</a>', section, re.I):
        path, name = match.groups()
        url = urllib.parse.urljoin(BASE, path)
        if url in seen:
            continue
        name = _clean_text(name)
        if not name:
            continue
        seen.add(url)
        results.append({"name": name, "urls": [url]})
        if len(results) >= limit:
            break
    return results


def search_titles(query: str, limit: int = 50) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    return parse_search_titles(search_html(query), limit=limit)


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    return parse_search_performers(search_html(query), limit=limit)


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and TITLE_RE.search(url):
        return scene_fragment(parse_title(http_text(url), url))
    query = str(payload.get("title") or payload.get("name") or "").strip()
    if not query:
        return {}
    results = search_titles(query, limit=1)
    if not results:
        return {}
    target = results[0]["urls"][0]
    return scene_fragment(parse_title(http_text(target), target))


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "groupByURL":
        return group_fragment(parse_title(
            http_text(payload.get("url", "")), payload.get("url", "")))
    if action == "sceneByURL":
        return scene_fragment(parse_title(
            http_text(payload.get("url", "")), payload.get("url", "")))
    if action == "sceneByName":
        return search_titles(str(payload.get("name") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        url = str(payload.get("url") or "").strip()
        if url and PERSON_RE.search(url):
            return fetch_performer(url)
        name = str(payload.get("name") or "").strip()
        if name:
            results = search_performers(name, limit=1)
            if results:
                return fetch_performer(results[0]["urls"][0])
        return {}
    raise ScraperError(f"Unsupported Stash action: {action}")


def _cmd_title(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_title(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target),
                     indent=2, ensure_ascii=False))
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
                fragment = fetch_title(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print(f"wrote {ok} title(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape IAFD title and performer metadata.")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: IAFD_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["groupByURL", "sceneByURL", "sceneByName",
                 "sceneByFragment", "sceneByQueryFragment",
                 "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    title = sub.add_parser("title", help="Print a group fragment")
    title.add_argument("target")
    title.set_defaults(func=_cmd_title)
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=lambda args: print(json.dumps(
        scene_fragment(fetch_title(args.target)), indent=2,
        ensure_ascii=False)) or 0)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    batch = sub.add_parser("batch", help="Scrape titles into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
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
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = {}
            print(json.dumps(_stash_result(result if result is not None else {}), ensure_ascii=False))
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
