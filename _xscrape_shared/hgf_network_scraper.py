#!/usr/bin/env python3
"""Performer actions for the HotGuysFuck network.

HotGuysFuck, BiGuysFuck and SugarDaddyPorn share ``api.hotguysfuck.com`` and
the same Next.js model pages.  The site is selected with ``--site``; model
page URLs also identify the site directly.

Stash mode:

    hgf_network_scraper.py --site biguysfuck --stash performerByURL
"""

from __future__ import annotations

import argparse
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
from typing import Any, Dict, List, Optional

API = "https://api.hotguysfuck.com"
TIMEOUT = 30
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITES = {
    "hotguysfuck": ("https://www.hotguysfuck.com", "2"),
    "biguysfuck": ("https://www.biguysfuck.com", "1"),
    "sugardaddyporn": ("https://www.sugardaddyporn.com", "4"),
}
MODEL_PATH_RE = re.compile(r"/model/([^/?#]+)", re.I)
PROXY_ENV_VARS = (
    "HOTGUYSFUCK_PROXY", "BIGUYSFUCK_PROXY", "SUGARDADDYPORN_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
COUNTRY_MAP = {
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "GB",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "netherlands": "NL",
    "ireland": "IE",
}
_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    pass


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.lower().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _headers(site: str, accept: str = "application/json") -> Dict[str, str]:
    base, site_id = SITES.get(site, SITES["hotguysfuck"])
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{base}/",
        "SITE": site_id,
    }


def _curl_text(url: str, proxy: str, site: str,
               accept: str) -> str:
    if not shutil.which("curl"):
        raise ScraperError("curl is required when a proxy is configured")
    base, site_id = SITES.get(site, SITES["hotguysfuck"])
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", f"Accept: {accept}",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {base}/",
        "-H", f"SITE: {site_id}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ScraperError("curl is required when a proxy is configured") from exc
    if process.returncode != 0:
        detail = process.stderr.strip() or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = process.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}")
    return body


def _urllib_text(url: str, proxy: Optional[str], site: str,
                 accept: str) -> str:
    request = urllib.request.Request(url, headers=_headers(site, accept))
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
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
    return body.decode(charset, "replace")


def http_text(url: str, site: str, accept: str = "application/json") -> str:
    proxy = _proxy()
    if proxy and shutil.which("curl"):
        return _curl_text(url, proxy, site, accept)
    return _urllib_text(url, proxy, site, accept)


def http_json(url: str, site: str) -> Any:
    body = http_text(url, site, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


def _clean(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _country(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    country = text.rsplit(",", 1)[-1].strip().casefold()
    return COUNTRY_MAP.get(country,
                           country.upper() if len(country) == 2 else None)


def _model_slug(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = MODEL_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        return match.group(1)
    slug = text.rstrip("/").rsplit("/", 1)[-1]
    return slug if slug and " " not in slug else None


def _site_for_url(url: str, fallback: str) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for site, (base, _) in SITES.items():
        if urllib.parse.urlsplit(base).hostname == host:
            return site
    return fallback


def _performer_from_model(data: Dict[str, Any], url: str) -> Dict[str, Any]:
    name = _clean(data.get("profileName"))
    if not name:
        raise ScraperError("Model page has no name")
    physic = data.get("physic") or {}
    height = None
    height_data = physic.get("heightData") or {}
    if height_data:
        feet = int(height_data.get("feet") or 0)
        inches = int(height_data.get("inches") or 0)
        if feet or inches:
            height = round((feet * 12 + inches) * 2.54)
    weight = physic.get("weight")
    try:
        weight = round(int(weight) * 0.453592) if weight else None
    except (TypeError, ValueError):
        weight = None
    performer = {
        "name": name,
        "url": url,
        "image": (str(data.get("squareAvatar") or data.get("avatar") or "")
                  .strip() or None),
        "details": _clean(data.get("aboutMe")) or None,
        "gender": _clean(physic.get("sexString")) or None,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "country": _country(data.get("location")),
    }
    return _without_empty(performer)


def fetch_performer(value: Any, site: str) -> Dict[str, Any]:
    slug = _model_slug(value)
    if not slug:
        raise ScraperError("Not a model URL")
    text = str(value or "").strip()
    site = _site_for_url(text, site) if text.startswith("http") else site
    base = SITES.get(site, SITES["hotguysfuck"])[0]
    url = f"{base}/model/{slug}"
    webpage = http_text(url, site, accept="text/html")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        webpage, re.S)
    if not match:
        raise ScraperError("Model page has no Next.js data")
    try:
        payload = json.loads(match.group(1))
        queries = payload["props"]["pageProps"]["dehydratedState"]["queries"]
        data = queries[0]["state"]["data"]
    except (KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Could not parse model page: {exc}") from exc
    return _performer_from_model(data, url)


def search_performers(query: str, site: str,
                      limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean(query)
    if not query:
        return []
    payload = http_json(
        f"{API}/api/search-all?" + urllib.parse.urlencode({
            "searchType": "models",
            "s": query,
        }), site)
    base = SITES.get(site, SITES["hotguysfuck"])[0]
    results = []
    for model in ((payload.get("videos") or {}).get("data") or []):
        if not isinstance(model, dict):
            continue
        name = _clean(model.get("name"))
        slug = _clean(model.get("slug"))
        if not name or not slug:
            continue
        performer = {
            "name": name,
            "url": f"{base}/model/{slug}",
            "image": str(model.get("avatar") or "").strip() or None,
        }
        results.append(_without_empty(performer))
        if len(results) >= limit:
            break
    return results


def performer_from_fragment(payload: Dict[str, Any], site: str) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        try:
            return fetch_performer(url, site)
        except ScraperError:
            pass
    name = str(payload.get("name") or "").strip()
    if name:
        results = search_performers(name, site, limit=1)
        if results:
            return fetch_performer(results[0]["url"], site)
    return {}


def stash_action(action: str, payload: Dict[str, Any], site: str) -> Any:
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""), site)
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), site)
    if action == "performerByFragment":
        return performer_from_fragment(payload, site)
    raise ScraperError(f"Unsupported Stash action: {action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=sorted(SITES), default="hotguysfuck")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["performerByURL", "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    global _proxy_override
    args = build_parser().parse_args(argv)
    _proxy_override = args.proxy
    if not args.stash:
        print("Use --stash performerByURL|performerByName|performerByFragment",
              file=sys.stderr)
        return 2
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ScraperError("Stash input must be a JSON object")
        search_action = args.stash.endswith("ByName")
        try:
            result = stash_action(args.stash, payload, args.site)
        except Exception as exc:
            print(f"error: {exc}", file=sys.stderr)
            result = [] if search_action else {}
        if result is None:
            result = [] if search_action else {}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
