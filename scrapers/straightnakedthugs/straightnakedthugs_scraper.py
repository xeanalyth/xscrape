#!/usr/bin/env python3
"""Scrape performer metadata from straightnakedthugs.com.

The tour is a Next.js site. Model profile pages at ``/models/<slug>`` embed a
``__NEXT_DATA__`` JSON payload with the model name, slug, image, biography and
a list of profile fields (age, hair, height, race, cut/uncut, and so on).
Search by name resolves the canonical model slug directly.

Two ways to use it:

* Standalone CLI (``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``STRAIGHTNAKEDTHUGS_PROXY`` (or ``--proxy``)
overrides, then the standard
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
from typing import Any, Dict, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url as _get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import normalise_title as _normalise_title

BASE = "https://www.straightnakedthugs.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "STRAIGHTNAKEDTHUGS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

PERFORMER_PATH_RE = re.compile(r"/models/(?P<slug>[^/?#]+)", re.I)
NEXT_DATA_RE = re.compile(
    r'<script\b[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
META_RE = re.compile(r"<meta\b[^>]*>", re.S | re.I)
MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3,
    "mar": 3, "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9,
    "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11,
    "nov": 11, "december": 12, "dec": 12,
}
HAIR_MAP = {
    "black": "Black",
    "brown": "Brunette",
    "brunette": "Brunette",
    "blonde": "Blonde",
    "blond": "Blonde",
    "red": "Red",
    "redhead": "Red",
    "ginger": "Red",
    "auburn": "Auburn",
    "grey": "Gray",
    "gray": "Gray",
    "white": "White",
    "bald": "Bald",
}
MAPPED_FIELD_KEYS = {
    "hair", "hair color", "hair colour",
    "height", "weight",
    "race", "ethnicity",
    "cut / uncut", "cut/uncut", "foreskin",
    "eye color", "eye colour", "eyes",
    "birthdate", "birth date", "birthday", "born",
    "tattoos", "piercings",
    "country", "nationality",
}

_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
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


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,"
                  "application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-sS", "-L", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/xml,"
              "application/json;q=0.9,*/*;q=0.8",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset STRAIGHTNAKEDTHUGS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set "
            "STRAIGHTNAKEDTHUGS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site "
            "is blocked."
        ) from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> Tuple[bytes, str]:
    request_headers = _headers()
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
    text = str(value or "")
    for _ in range(2):
        text = html.unescape(text)
    text = re.sub(r"(?i)<\s*/?\s*(?:br|p|div)\s*/?\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _clean_value(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in {
            "none", "no", "n/a", "unknown", "not specified", "-", "null"}:
        return None
    return text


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
        raise ScraperError(
            f"Could not find a Straight Naked Thugs model slug in {value!r}")
    return slug


def is_performer_url(value: Any) -> bool:
    text = str(value or "")
    if not re.search(r"(?i)(?:^|//)(?:www\.)?straightnakedthugs\.com/", text):
        return False
    return bool(PERFORMER_PATH_RE.search(text))


def performer_url_from(value: Any) -> str:
    return f"{BASE}/models/{_performer_slug_from(value)}"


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


def _next_data(markup: str) -> Dict[str, Any]:
    match = NEXT_DATA_RE.search(markup or "")
    if not match:
        raise ScraperError("Page has no __NEXT_DATA__ payload")
    try:
        data = json.loads(match.group(1))
    except (TypeError, ValueError) as exc:
        raise ScraperError("Could not decode __NEXT_DATA__ payload") from exc
    return data if isinstance(data, dict) else {}


def _canonical(markup: str, url: str) -> str:
    href = re.search(
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
        markup, re.S | re.I)
    if href:
        return _absolute(href.group(1), url) or url
    return _meta(markup, "og:url") or url


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    if not markup or "Page Not Found" in markup[:4000]:
        raise ScraperError(f"Performer not found at {url}", status=404)
    data = _next_data(markup)
    page_props = ((data.get("props") or {}).get("pageProps") or {})
    model = page_props.get("model")
    if not isinstance(model, dict):
        raise ScraperError(f"Performer not found at {url}", status=404)
    name = _clean_text(model.get("name"))
    if not name:
        raise ScraperError("Performer page has no name")

    canonical = _canonical(markup, url)
    slug = _performer_slug_from(
        str(model.get("slug") or canonical or name))

    image = _meta(markup, "og:image") or model.get("thumb")
    image = _absolute(image, canonical)

    bio = _clean_text(model.get("bio"))
    fields: Dict[str, str] = {}
    extras: List[str] = []
    for pair in model.get("fields") or []:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        label = _clean_text(pair[0]).rstrip(":")
        value = _clean_value(pair[1])
        if not label or not value:
            continue
        key = label.casefold()
        fields[key] = value
        if key not in MAPPED_FIELD_KEYS:
            extras.append(f"{label}: {value}")

    details_parts = []
    if bio:
        details_parts.append(bio)
    if extras:
        details_parts.append("\n".join(extras))
    details = "\n\n".join(details_parts).strip() or None

    hair_raw = fields.get("hair") or fields.get("hair color") or \
        fields.get("hair colour")
    hair_color = None
    if hair_raw:
        hair_color = HAIR_MAP.get(hair_raw.casefold(), hair_raw.capitalize())

    height = _parse_height(
        fields.get("height") or fields.get("height (cm)") or "")
    weight = _parse_weight(
        fields.get("weight") or fields.get("weight (kg)") or "")

    circumcised = None
    foreskin = (fields.get("cut / uncut") or fields.get("cut/uncut")
                or fields.get("foreskin") or "").casefold()
    if foreskin in {"cut", "circumcised", "yes"}:
        circumcised = "Cut"
    elif foreskin in {"uncut", "uncircumcised", "no"}:
        circumcised = "Uncut"

    def yes_only(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        return "Yes" if value.strip().casefold() in {
            "yes", "true", "1"} else None

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical,
        "image": image,
        "gender": "Male",
        "details": details,
        "hair_color": hair_color,
        "eye_color": fields.get("eye color") or fields.get("eye colour")
        or fields.get("eyes"),
        "height": height,
        "weight": weight,
        "ethnicity": fields.get("race") or fields.get("ethnicity"),
        "country": fields.get("country") or fields.get("nationality"),
        "circumcised": circumcised,
        "tattoos": yes_only(fields.get("tattoos")),
        "piercings": yes_only(fields.get("piercings")),
        "birthdate": _parse_date(
            fields.get("birthdate") or fields.get("birth date")
            or fields.get("birthday") or fields.get("born")),
    }
    fragment = {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }
    return fragment


def parse_performer_list(markup: str) -> List[Dict[str, Any]]:
    """Parse model cards from the video catalogue (used as a name fallback)."""
    try:
        data = _next_data(markup)
    except ScraperError:
        return []
    page_props = ((data.get("props") or {}).get("pageProps") or {})
    contents = page_props.get("contents") or page_props.get("catalog") or {}
    if isinstance(contents, dict):
        items = contents.get("data") or []
    elif isinstance(contents, list):
        items = contents
    else:
        items = []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        for model in item.get("models_slugs") or []:
            if not isinstance(model, dict):
                continue
            name = _clean_text(model.get("name"))
            slug = str(model.get("slug") or "").strip()
            if not name or not slug or slug in seen:
                continue
            seen.add(slug)
            results.append({
                "name": name,
                "url": performer_url_from(slug),
            })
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


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    slug = _slugify(cleaned)
    if not slug:
        return []
    try:
        profile = _fetch_performer_profile(slug, embed=False)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    if _normalise_title(str(profile.get("name") or "")) == \
            _normalise_title(cleaned):
        return [profile][:limit]
    return []


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    slug = _slugify(cleaned)
    if not slug:
        return None
    try:
        profile = _fetch_performer_profile(slug, embed=True)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return None
        raise
    if _normalise_title(str(profile.get("name") or "")) == \
            _normalise_title(cleaned):
        return profile
    return None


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
        description=(
            "Scrape straightnakedthugs.com performer metadata (Stash fragments)."
        ))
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
